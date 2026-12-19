# ============================================================
#  R.S. - Red Shirt AI Agent
#  monitor.py — long-horizon monitoring agent
#
#  OpenJarvis's monitor_operative: a CONTINUOUS agent that keeps
#  state, compresses its own history and can retrieve from it.
#  RS's version runs a cycle every few minutes:
#
#     snapshot  →  what the machine, RS and the agent are doing
#     decide    →  local model judges "is this worth saying out loud?"
#     remember  →  every cycle is stored, old ones compressed
#     retrieve  →  keyword search over its own past
#
#  It sits ABOVE proactive.py: proactive watches thresholds
#  (battery, CPU, disk). The monitor agent notices TRENDS.
# ============================================================

import os
import json
import time
import datetime
import threading

import config
import engines
import traces


LOG_PATH   = config.path("memory_store", "monitor_log.json")
MAX_ENTRIES = 400          # cycles kept before compression
COMPRESS_TO = 250

_state = {
    "running":    False,
    "thread":     None,
    "cycles":     0,
    "last_cycle": None,
    "last_alert": None,
    "interval":   300,
}


# ============================================================
#  PART 1 — PERSISTENT MEMORY (with compression)
# ============================================================

def _load():
    try:
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def _save(entries):
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=1)
        return True
    except Exception as e:
        print(f"Monitor memory error: {e}")
        return False


def _compress(entries):
    """
    Keeps the log bounded. Dropped cycles are folded into a one-line
    summary so long-horizon memory survives compression.
    """
    if len(entries) <= MAX_ENTRIES:
        return entries

    keep, dropped = entries[-COMPRESS_TO:], entries[:-COMPRESS_TO]

    # Summarise what we are about to forget
    span = f"{dropped[0].get('time', '?')} → {dropped[-1].get('time', '?')}"
    alerts = sum(1 for e in dropped if e.get("alert"))
    summary = {
        "time":      datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "kind":      "compression",
        "text":      (f"Compressed {len(dropped)} older cycles ({span}) "
                      f"containing {alerts} alerts."),
        "span":      span,
        "cycles":    len(dropped),
        "alerts":    alerts,
        "alert":     False,
    }
    return [summary] + keep


def remember(entry):
    """Stores one cycle, compressing when the log grows too big."""
    entries = _load()
    entries.append(entry)
    entries = _compress(entries)
    _save(entries)


def retrieval(query, limit=5):
    """Keyword retrieval over the monitor's own history."""
    words = [w for w in str(query).lower().split() if len(w) > 2]
    scored = []
    for e in _load():
        blob = json.dumps(e, ensure_ascii=False).lower()
        score = sum(blob.count(w) for w in words)
        if score:
            scored.append((score, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored[:limit]]


# ============================================================
#  PART 2 — SNAPSHOT + DECIDE
# ============================================================

def snapshot():
    """Everything the monitor agent can see right now."""
    import psutil

    snap = {"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

    try:
        snap["cpu"] = psutil.cpu_percent(interval=0.2)
        snap["ram"] = psutil.virtual_memory().percent
        snap["disk"] = psutil.disk_usage("C:\\").percent
        bat = psutil.sensors_battery()
        snap["battery"] = (round(bat.percent) if bat else None)
        snap["charging"] = (bat.power_plugged if bat else None)
    except Exception as e:
        snap["error"] = str(e)

    # RS's own state
    try:
        import proactive
        snap["internet"]  = bool(proactive._last_state.get("internet"))
        snap["reminders"] = len(proactive._load_reminders())
        snap["alerts"]    = len(proactive.get_alerts(0))
    except Exception:
        pass

    # Downloads folder weight (disk-growth watch)
    total = 0
    try:
        for name in os.listdir(config.DOWNLOAD_DIR):
            full = os.path.join(config.DOWNLOAD_DIR, name)
            if os.path.isfile(full):
                total += os.path.getsize(full)
    except Exception:
        pass
    snap["downloads_mb"] = round(total / 1_048_576, 1)

    # Agent health from the trace log
    s = traces.stats(40)
    snap["agent"] = {k: s.get(k) for k in
                     ("runs", "success_pct", "local_pct", "avg_latency_ms")} \
                    if s.get("runs") else None

    snap["monitor_cycles"] = _state["cycles"]
    return snap


def decide(snap):
    """
    Decides whether the snapshot deserves a spoken alert.
    Uses the local model when it can, heuristics when it can't.
    """
    # ── Heuristics first (always run, cheap, predictable) ──
    findings = []
    if snap.get("disk") is not None and snap["disk"] >= 92:
        findings.append(f"Disk C: is at {snap['disk']}% — it is nearly full, sir.")
    if snap.get("battery") is not None and snap["battery"] <= 10 and not snap.get("charging"):
        findings.append(f"Battery is at {snap['battery']}% and falling — plug in soon.")
    if snap.get("downloads_mb", 0) >= 1500:
        findings.append(f"The downloads folder has grown to {snap['downloads_mb']} MB — "
                        f"worth a cleanup.")
    agent = snap.get("agent")
    if agent and agent.get("runs", 0) >= 10 and (agent.get("success_pct") or 100) < 60:
        findings.append(f"Only {agent['success_pct']}% of my last {agent['runs']} "
                        f"runs succeeded — something is misbehaving.")

    if findings:
        return {"speak": True, "message": " ".join(findings), "source": "heuristic"}

    # ── Model judgement for anything subtler ──
    try:
        reply = engines.chat_with_fallback(
            [{"role": "user", "content":
                "You are a monitoring agent on a Windows PC. This is a routine "
                "snapshot. Reply with JSON only: {\"speak\": true/false, "
                "\"message\": \"one short sentence addressed to 'sir'\"}. "
                "Only say something if it is genuinely worth interrupting for.\n\n"
                + json.dumps(snap, ensure_ascii=False)[:1800]}],
            policy="local", max_tokens=200)
        raw = reply.get("content") or ""
        if "```" in raw:
            raw = raw.split("```")[1].replace("json", "", 1)
        import re as _re
        m = _re.search(r"\{.*\}", raw, _re.S)
        data = json.loads(m.group(0)) if m else {}
        if data.get("speak") and data.get("message"):
            return {"speak": True, "message": str(data["message"])[:300],
                    "source": "model"}
    except Exception:
        pass

    return {"speak": False, "message": "", "source": "quiet"}


# ============================================================
#  PART 3 — CYCLE
# ============================================================

def cycle(force=False):
    """Runs one monitoring cycle. Returns the stored entry."""
    snap = snapshot()
    verdict = decide(snap)

    entry = {
        "time":    snap.get("time"),
        "kind":    "cycle",
        "alert":   bool(verdict["speak"]),
        "message": verdict.get("message", ""),
        "source":  verdict.get("source"),
        "cpu":     snap.get("cpu"),
        "ram":     snap.get("ram"),
        "disk":    snap.get("disk"),
        "battery": snap.get("battery"),
        "downloads_mb": snap.get("downloads_mb"),
        "cycles":  _state["cycles"] + 1,
    }

    remember(entry)
    _state["cycles"] += 1
    _state["last_cycle"] = entry["time"]

    if verdict["speak"] and (force or _cooldown_ok()):
        _state["last_alert"] = time.time()
        _state["last_alert_text"] = verdict["message"]
        try:
            import proactive
            proactive.fire_alert(verdict["message"], kind="monitor")
        except Exception:
            pass

    return entry


def _cooldown_ok(min_gap=1800):
    """At most one spoken monitor alert every 30 minutes."""
    last = _state.get("last_alert")
    return not last or (time.time() - last) > min_gap


# ============================================================
#  PART 4 — CONTINUOUS LOOP
# ============================================================

def _loop(interval):
    while _state["running"]:
        try:
            cycle()
        except Exception as e:
            print(f"Monitor cycle error: {e}")
        for _ in range(max(30, interval) // 10):
            if not _state["running"]:
                break
            time.sleep(10)


def start(interval=300):
    """Starts the continuous monitor agent."""
    if _state["running"]:
        return f"Monitor agent already running (cycle #{_state['cycles']})."

    _state["running"] = True
    _state["interval"] = interval
    t = threading.Thread(target=_loop, args=(interval,), daemon=True)
    _state["thread"] = t
    t.start()
    return f"Monitor agent started — checking every {interval}s."


def stop():
    """Stops the continuous monitor agent."""
    if not _state["running"]:
        return "Monitor agent was not running."
    _state["running"] = False
    return f"Monitor agent stopped after {_state['cycles']} cycles."


def status():
    return {
        "running":    _state["running"],
        "cycles":     _state["cycles"],
        "interval":   _state["interval"],
        "last_cycle": _state["last_cycle"],
        "last_alert": _state.get("last_alert_text"),
        "memory":     len(_load()),
    }
