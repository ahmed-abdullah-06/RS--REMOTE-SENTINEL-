# ============================================================
#  R.S. - Red Shirt AI Agent
#  traces.py — trace log + learning loop
#
#  OpenJarvis treats energy, tokens, latency and dollar cost as
#  first-class constraints and learns from local trace data.
#  RS does the same, smaller:
#
#    every agent run  →  one JSON line in memory_store/traces.jsonl
#    traces           →  stats (tool success rate, cost, latency)
#    stats            →  improvement notes RS can act on
#
#  Traces never leave the machine. That is the whole point.
# ============================================================

import os
import json
import time
import datetime

import config


MAX_TRACES       = 2000      # bounded ring of stored traces
COST_PER_M_TOKEN = {         # USD per 1M tokens (prompt, completion)
    "openai/gpt-4o": (2.50, 10.00),
    "openai/gpt-4o-mini": (0.15, 0.60),
    "default":       (2.50, 10.00),
}

# Words that mean "this tool call did not work".
_FAIL_MARKERS = ("failed", "could not", "cannot", "error", "unknown tool",
                 "was not running", "not found", "denied", "refused",
                 "not installed", "traceback", "no api key")


# ============================================================
#  PART 1 — RECORD
# ============================================================

def _estimate_cost(model, usage):
    """Rough USD cost of one call."""
    pin, pout = COST_PER_M_TOKEN.get(model, COST_PER_M_TOKEN["default"])
    return round((usage.get("prompt_tokens", 0)     * pin
                  + usage.get("completion_tokens", 0) * pout) / 1_000_000, 6)


def tool_ok(result):
    """Was a tool result a success? (heuristic, good enough for stats)."""
    text = str(result).strip().lower()
    if not text:
        return False
    return not any(m in text for m in _FAIL_MARKERS)


def record(preset, engine, model, user_input, steps=None, final="",
           usage=None, latency_ms=0, ok=True, escalated=None,
           extra=None):
    """
    Appends one trace. Called by brain.think / agents.run.
    Returns the trace dict (also written to disk).
    """
    steps = steps or []
    usage = usage or {}

    tools_used = [s["name"] for s in steps if s.get("type") == "tool"]

    trace = {
        "id":        int(time.time() * 1000),
        "time":      datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "preset":    preset,
        "engine":    engine,
        "model":     model,
        "local":     engine == "ollama",
        "input":     str(user_input)[:500],
        "final":     str(final)[:800],
        "tools":     tools_used,
        "tool_count": len(tools_used),
        "usage":     usage,
        "tokens":    usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0),
        "cost_usd":  _estimate_cost(model, usage),
        "latency_ms": int(latency_ms),
        "ok":        bool(ok),
        "escalated": escalated,
    }
    if extra:
        trace.update(extra)

    try:
        with open(config.TRACES_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(trace, ensure_ascii=False) + "\n")
        _trim()
    except Exception as e:
        print(f"Trace error: {e}")

    return trace


def _trim():
    """Keeps the trace file bounded."""
    try:
        if not os.path.exists(config.TRACES_PATH):
            return
        if os.path.getsize(config.TRACES_PATH) < 4_000_000:   # ~4MB
            return

        with open(config.TRACES_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
        keep = lines[-MAX_TRACES:]
        with open(config.TRACES_PATH, "w", encoding="utf-8") as f:
            f.writelines(keep)
    except Exception:
        pass


# ============================================================
#  PART 2 — READ
# ============================================================

def get_recent(limit=50):
    """Newest traces first."""
    traces = load_all()
    traces.sort(key=lambda t: t.get("id", 0), reverse=True)
    return traces[:limit]


def load_all():
    traces = []
    try:
        with open(config.TRACES_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    traces.append(json.loads(line))
                except Exception:
                    continue
    except FileNotFoundError:
        pass
    return traces


def clear():
    """Wipe the trace log (fresh start)."""
    try:
        os.remove(config.TRACES_PATH)
        return True
    except Exception:
        return False


# ============================================================
#  PART 3 — STATS
# ============================================================

def stats(limit=500):
    """
    Aggregates the recent traces into something RS can learn from:
    which tools work, which engine is carrying the load, what it costs.
    """
    traces = get_recent(limit)
    if not traces:
        return {"runs": 0, "note": "no traces yet"}

    tool_stats = {}
    for t in traces:
        for name in set(t.get("tools", [])):
            s = tool_stats.setdefault(name, {"calls": 0, "runs": 0})
            s["calls"] += 1
        # count runs per tool (a tool appearing in a failed run is a signal)
        for name in set(t.get("tools", [])):
            tool_stats[name]["runs"] += 1

    # per-tool success comes from stored step results when available
    for t in traces:
        for s in t.get("steps", []) or []:
            if s.get("type") == "tool":
                st = tool_stats.setdefault(s["name"], {"calls": 0, "runs": 0})
                st.setdefault("results", []).append(tool_ok(s.get("result", "")))

    for name, s in tool_stats.items():
        results = s.pop("results", [])
        s["success_pct"] = (round(100 * sum(results) / len(results))
                            if results else None)

    latencies = [t.get("latency_ms", 0) for t in traces if t.get("latency_ms")]
    tokens    = [t.get("tokens", 0)    for t in traces]
    costs     = [t.get("cost_usd", 0)  for t in traces]

    by_engine = {}
    for t in traces:
        e = by_engine.setdefault(t.get("engine", "?"),
                                 {"runs": 0, "ok": 0, "escalated": 0})
        e["runs"] += 1
        if t.get("ok"):
            e["ok"] += 1
        if t.get("escalated"):
            e["escalated"] += 1

    by_preset = {}
    for t in traces:
        p = by_preset.setdefault(t.get("preset", "chat"), 0)
        by_preset[t.get("preset", "chat")] = p + 1

    local_runs = sum(1 for t in traces if t.get("local"))

    return {
        "runs":          len(traces),
        "success_pct":   round(100 * sum(1 for t in traces if t.get("ok")) / len(traces)),
        "local_pct":     round(100 * local_runs / len(traces)),
        "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
        "p95_latency_ms": sorted(latencies)[int(len(latencies) * 0.95)] if latencies else 0,
        "avg_tokens":    round(sum(tokens) / len(tokens)),
        "total_tokens":  sum(tokens),
        "total_cost_usd": round(sum(costs), 6),
        "by_engine":     by_engine,
        "by_preset":     by_preset,
        "tools":         dict(sorted(tool_stats.items(),
                                     key=lambda kv: kv[1]["calls"],
                                     reverse=True)),
        "window":        traces[-1].get("time", "?") if traces else "?",
    }


# ============================================================
#  PART 4 — LEARNING LOOP (optimize)
# ============================================================

def optimize_skills():
    """
    Turns stats into concrete improvement notes RS writes to
    memory_store/improvement_notes.txt (memory.py already reads that file
    and feeds it back into the system prompt).
    """
    s = stats()
    if not s.get("runs"):
        return ["Not enough traces to learn from yet."]

    notes = []
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    # 1) Tools that keep failing
    for name, st in s["tools"].items():
        pct = st.get("success_pct")
        if pct is not None and pct < 60 and st["calls"] >= 3:
            notes.append(f"[{stamp}] Tool '{name}' succeeds only {pct}% of the time "
                         f"over {st['calls']} calls — review its error handling.")

    # 2) Tools never used (candidates to drop from the prompt)
    unused = [n for n, st in s["tools"].items() if st["calls"] <= 1]
    if len(unused) > 6:
        notes.append(f"[{stamp}] Tools barely used: {', '.join(unused[:8])} — "
                     f"consider hiding them from the tool list to shrink prompts.")

    # 3) Engine policy tuning
    if s["local_pct"] >= 80 and s["success_pct"] >= 85:
        notes.append(f"[{stamp}] Local model handled {s['local_pct']}% of runs at "
                     f"{s['success_pct']}% success — consider RS_ENGINE_POLICY=local "
                     f"to stay fully offline.")
    elif s["local_pct"] < 25:
        notes.append(f"[{stamp}] Only {s['local_pct']}% of runs ran locally — "
                     f"the local model may be too small. Try a bigger one: "
                     f"ollama pull qwen2.5:7b")

    # 4) Latency
    if s["avg_latency_ms"] > 20000:
        notes.append(f"[{stamp}] Average reply latency is {s['avg_latency_ms']}ms — "
                     f"consider a smaller local model or fewer agent steps.")

    # 5) Cost
    if s["total_cost_usd"] > 1.0:
        notes.append(f"[{stamp}] Cloud spend reached ${s['total_cost_usd']:.2f} over "
                     f"{s['runs']} runs — local-first would cut this.")

    if not notes:
        notes.append(f"[{stamp}] Everything looks healthy: {s['runs']} runs, "
                     f"{s['success_pct']}% success, {s['local_pct']}% local.")

    # Persist so memory.py picks them up
    try:
        with open(config.NOTES_PATH, "a", encoding="utf-8") as f:
            for n in notes:
                f.write(n + "\n")
    except Exception:
        pass

    return notes


def summary_line():
    """One line for the HUD / CLI status bar."""
    s = stats(100)
    if not s.get("runs"):
        return "no traces yet"
    return (f"{s['runs']} runs · {s['success_pct']}% ok · "
            f"{s['local_pct']}% local · {s['avg_latency_ms']}ms avg · "
            f"${s['total_cost_usd']:.4f}")
