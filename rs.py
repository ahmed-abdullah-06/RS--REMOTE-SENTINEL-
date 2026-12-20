# ============================================================
#  R.S. - Red Shirt AI Agent
#  rs.py — the `rs` command-line interface
#
#  OpenJarvis's core UX is the `jarvis` CLI. RS mirrors it:
#
#     rs                         interactive chat (REPL)
#     rs ask "question"          one-shot question
#        --preset <name>         run under a preset agent
#     rs gui                     open the JARVIS HUD desktop window
#     rs serve                   start the web server only
#     rs doctor                  health check: engines, search, deps
#     rs agents                  list preset agents
#     rs init --preset <name>    save a preset so it can be tuned
#     rs research "question"     deep research with citations
#     rs digest [--fresh]        build the morning briefing
#     rs traces [--learn]        trace stats / run the learning loop
#     rs skill list|install|uninstall|sync|add
#     rs monitor start|stop|status
#
#  Launchers: RS.vbs (double-click) → python gui2.py, or rs.bat.
# ============================================================

import os
import sys
import argparse

import config          # sets UTF-8 stdout, creates folders


# ============================================================
#  PART 1 — SHARED HELPERS
# ============================================================

BANNER = r"""
  ____   ____
 |  _ \ / ___|
 | |_) \___ \
 |  _ < ___) |
 |_| \_\____/    Red Shirt · local-first AI agent
"""


def _rule(title=""):
    line = "─" * 56
    if title:
        return f"\n{line}\n  {title}\n{line}"
    return f"\n{line}"


def _fail(message):
    print(f"\n  ✗ {message}")
    return 1


def _step_printer(event):
    """Renders a live agent step, the same events the HUD consumes."""
    kind = event.get("type")

    if kind == "tool":
        args = event.get("args") or {}
        brief = ", ".join(f"{k}={str(v)[:40]}" for k, v in list(args.items())[:3])
        print(f"  ⚙ {event.get('name')}({brief})")

    elif kind == "result":
        text = str(event.get("result", "")).replace("\n", " ")
        if len(text) > 140:
            text = text[:140] + "…"
        print(f"    ↳ {text}")

    elif kind in ("plan", "search", "fetch", "final"):
        text = event.get("text") or event.get("query") or event.get("url") or ""
        label = {"plan": "📋", "search": "🔎", "fetch": "📄", "final": ""}[kind]
        if text:
            print(f"  {label} {str(text)[:120]}")


def _run_preset(name, user_input, speak=False):
    """Runs one request under a preset and prints the result."""
    import agents
    result = agents.run(name, user_input, on_step=_step_printer, speak=speak)
    print()
    print(result["response"])
    if result.get("sources"):
        print()
        for source in result["sources"]:
            print(f"  [{source['n']}] {source['title'][:64]}")
            print(f"      {source['url']}")
    return 0


# ============================================================
#  PART 2 — COMMANDS
# ============================================================

def cmd_ask(args):
    """One-shot question, with optional preset."""
    preset = args.preset or "chat"
    return _run_preset(preset, args.question, speak=args.speak)


def cmd_chat(args):
    """Interactive REPL — the default when you just type `rs`."""
    import agents

    preset_name = args.preset or "chat"
    print(BANNER)
    print(f"  engine policy : {config.ENGINE_POLICY}")
    print(f"  active preset : {preset_name}")
    print(f"  type 'help' for commands, 'exit' to quit")

    try:
        import engines
        ready, reason = engines.get_engine().available()
        print(f"  primary brain : {engines.get_engine().model} "
              f"({'ready' if ready else reason})")
    except Exception:
        pass

    print(_rule(f"RS · {preset_name} mode"))
    print("  (Ctrl+C aborts a reply, Ctrl+D or 'exit' quits)\n")

    while True:
        try:
            user_input = input("  you ▸ ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n  Goodbye, sir.")
            break

        if not user_input:
            continue

        # ── local commands (never reach the model) ──
        lowered = user_input.lower()
        if lowered in ("exit", "quit", "q"):
            print("  Goodbye, sir.")
            break
        if lowered in ("help", "?"):
            _print_chat_help()
            continue
        if lowered == "clear":
            import brain
            brain.clear_history()
            print("  🧹 conversation memory cleared\n")
            continue
        if lowered.startswith("preset "):
            wanted = user_input.split(None, 1)[1].strip()
            import agents as _agents
            names = [p["name"] for p in _agents.all_presets()]
            if wanted in names:
                preset_name = wanted
                print(f"  → switched to preset '{preset_name}'\n")
            else:
                print(f"  ✗ unknown preset. Available: {', '.join(names)}\n")
            continue
        if lowered in ("presets", "agents"):
            import agents as _agents
            print(_agents.preset_status() + "\n")
            continue
        if lowered == "doctor":
            import engines
            print(engines.format_doctor() + "\n")
            continue

        try:
            print()
            _run_preset(preset_name, user_input)
        except KeyboardInterrupt:
            print("\n  ⚠ interrupted\n")
        except Exception as e:
            print(f"\n  ✗ {type(e).__name__}: {e}\n")

        print()

    return 0


def _print_chat_help():
    print("""
  ── local commands ─────────────────────────────
    exit / quit         leave
    clear               wipe conversation memory
    presets             list agent presets
    preset <name>       switch preset (chat, simple, code_assistant,
                        deep_research, morning_digest, monitor)
    doctor              engine + dependency health check
    help                this list
  ── anything else ──────────────────────────────
    sent to the active preset as a normal message
""")


def cmd_doctor(args):
    """Health check across engines, search backends and dependencies."""
    import engines

    print(engines.format_doctor())

    # ── search backends ──
    print(_rule("SEARCH BACKENDS (deep research)"))
    try:
        import research
        for backend in research.search_backends():
            mark = "●" if backend["ready"] else "○"
            print(f"   {mark} {backend['name']:12s} {backend['note']}")
    except Exception as e:
        print(f"   ✗ research module error: {e}")

    # ── agents ──
    print(_rule("PRESET AGENTS"))
    try:
        import agents
        print(agents.preset_status())
    except Exception as e:
        print(f"   ✗ {e}")

    # ── skills ──
    print(_rule("SKILLS"))
    try:
        import skills_catalog
        skills_catalog.seed_builtins()
        print(f"   {skills_catalog.status()}")
    except Exception as e:
        print(f"   ✗ {e}")

    # ── monitor agent ──
    print(_rule("MONITOR AGENT"))
    try:
        import monitor
        state = monitor.status()
        print(f"   {'● running' if state['running'] else '○ stopped'}  ·  "
              f"{state['cycles']} cycle(s)  ·  {state['memory']} remembered  ·  "
              f"every {state['interval']}s")
    except Exception as e:
        print(f"   ✗ {e}")

    # ── traces / learning loop ──
    print(_rule("LEARNING LOOP (traces)"))
    try:
        import traces
        print(f"   {traces.summary_line()}")
    except Exception as e:
        print(f"   ✗ {e}")

    print()
    return 0


def cmd_agents(args):
    """Lists every preset agent."""
    import agents
    print(_rule("PRESET AGENTS"))
    print(agents.preset_status())
    print()
    return 0


def cmd_init(args):
    """Saves a preset to presets.json so it can be tuned."""
    import agents
    ok, message = agents.init_preset(args.preset, force=args.force)
    print(("  ✓ " if ok else "  ✗ ") + message)
    return 0 if ok else 1


def cmd_research(args):
    """Deep research with citations."""
    return _run_preset("deep_research", args.question, speak=args.speak)


def cmd_digest(args):
    """Builds and speaks the daily briefing."""
    import digest

    print(_rule("MORNING DIGEST"))
    if args.fresh:
        print("  (ignoring the cached briefing — rebuilding)\n")

    result = digest.build_digest(speak=not args.quiet)
    print(result["spoken"])
    if result.get("saved"):
        print(f"\n  saved → {result['saved']}")
    return 0


def cmd_traces(args):
    """Trace statistics, optionally running the learning loop."""
    import traces

    stats = traces.stats()
    if not stats.get("runs"):
        print("  No traces yet — run a few commands first.")
        return 0

    print(_rule(f"TRACES · last {stats['runs']} runs"))
    print(f"   success      {stats['success_pct']}%")
    print(f"   local runs   {stats['local_pct']}%")
    print(f"   latency      {stats['avg_latency_ms']}ms avg · "
          f"{stats['p95_latency_ms']}ms p95")
    print(f"   tokens       {stats['total_tokens']:,} total "
          f"(~{stats['avg_tokens']:,}/run)")
    print(f"   est. cost    ${stats['total_cost_usd']:.4f}")

    print("\n   BY ENGINE")
    for engine, data in stats["by_engine"].items():
        print(f"     {engine:12s} {data['runs']:4d} runs · {data['ok']} ok · "
              f"{data['escalated']} escalated")

    print("\n   BY PRESET")
    for preset, count in sorted(stats["by_preset"].items(),
                                key=lambda kv: kv[1], reverse=True):
        print(f"     {preset:16s} {count}")

    if args.top:
        print("\n   TOP TOOLS")
        for name, data in list(stats["tools"].items())[:args.top]:
            pct = data.get("success_pct")
            pct_s = f"{pct}%" if pct is not None else "  ?"
            print(f"     {name:26s} {data['calls']:4d} calls · {pct_s} ok")

    if args.learn:
        print(_rule("IMPROVEMENT NOTES"))
        for note in traces.optimize_skills():
            print(f"   • {note}")
    print()
    return 0


def cmd_skill(args):
    """Skills marketplace: list / install / uninstall / sync / add."""
    import skills_catalog
    skills_catalog.seed_builtins()
    action = args.action

    if action == "list":
        print(_rule("INSTALLED SKILLS"))
        print(skills_catalog.install_report())
        print(_rule("CATALOG (known sources)"))
        for entry in skills_catalog.load_catalog():
            mark = "●" if any(s["name"] == entry["name"]
                              for s in skills_catalog.list_installed()) else "○"
            print(f"   {mark} {entry['name']:20s} {entry['description'][:50]}")
            if entry.get("source") not in (None, "builtin"):
                print(f"       {entry['source']}")
        print()
        return 0

    if action == "install":
        if not args.source:
            return _fail("usage: rs skill install github:owner/repo | <path> | <zip url>")
        ok, message = skills_catalog.install(args.source, name=args.name)
        if ok:
            import brain
            changed = brain._load_skill_tools()
            print(f"  ✓ {message}\n  brain tools: {changed} · "
                  f"{len(brain.TOOLS)} total")
        return 0 if ok else _fail(message)

    if action == "uninstall":
        if not args.source:
            return _fail("usage: rs skill uninstall <name>")
        ok, message = skills_catalog.uninstall(args.source)
        if ok:
            import brain
            changed = brain._load_skill_tools()
            print(f"  ✓ {message}\n  brain tools: {changed} · "
                  f"{len(brain.TOOLS)} total")
        return 0 if ok else _fail(message)

    if action == "sync":
        ok, message = skills_catalog.sync()
        print(("  ✓ " if ok else "  ✗ ") + message)
        return 0 if ok else 1

    if action == "add":
        # catalogue a source without installing it yet
        if not args.source:
            return _fail("usage: rs skill add <name> <source-url>")
        ok, message = skills_catalog.catalog_add(args.name or args.source,
                                                 args.source)
        print(("  ✓ " if ok else "  ✗ ") + message)
        return 0 if ok else 1

    return _fail(f"unknown skill action '{action}'")


def cmd_monitor(args):
    """Start/stop/status the continuous monitoring agent."""
    import monitor

    if args.action == "start":
        print("  " + monitor.start(interval=args.interval))
        state = monitor.status()
        print(f"  cycles so far: {state['cycles']} · "
              f"remembered: {state['memory']}")
        print("  (it lives in this process — use `rs serve` for a "
              "long-running one)")
        try:
            input("\n  Press Enter to stop the monitor and exit… ")
        except (EOFError, KeyboardInterrupt):
            pass
        print("  " + monitor.stop())
        return 0

    if args.action == "stop":
        print("  " + monitor.stop())
        return 0

    state = monitor.status()
    print(_rule("MONITOR AGENT"))
    print(f"   running : {state['running']}")
    print(f"   cycles  : {state['cycles']}")
    print(f"   interval: {state['interval']}s")
    print(f"   last    : {state['last_cycle'] or 'never'}")
    print(f"   alert   : {state['last_alert'] or 'none'}")
    print(f"   memory  : {state['memory']} entries")
    print()
    return 0


def cmd_gui(args):
    """Opens the JARVIS HUD in the desktop window (pywebview)."""
    print("  Launching the JARVIS HUD…")
    try:
        import gui2
    except ImportError:
        return _fail("gui2.py not found — run `rs serve` for browser-only mode.")
    return gui2.main() if hasattr(gui2, "main") else 0


def cmd_serve(args):
    """Starts the Flask server (HUD at http://localhost:5000/hud)."""
    import server
    print(f"  RS server → http://localhost:{config.PORT}/hud")
    print("  Ctrl+C to stop.")
    return server.main() if hasattr(server, "main") else 0


# ============================================================
#  PART 3 — PARSER
# ============================================================

def build_parser():
    parser = argparse.ArgumentParser(
        prog="rs",
        description="RS — Red Shirt, a local-first AI agent.",
        epilog="Run `rs` with no arguments for interactive chat.",
    )
    parser.add_argument("--version", action="version",
                        version=f"RS {config.VERSION}")

    sub = parser.add_subparsers(dest="command")

    # chat (default) ────────────────────────────────────────────
    p_chat = sub.add_parser("chat", help="interactive chat (default)")
    p_chat.add_argument("--preset", "-p")
    p_chat.add_argument("--speak", action="store_true")
    p_chat.set_defaults(func=cmd_chat)

    # ask ───────────────────────────────────────────────────────
    p_ask = sub.add_parser("ask", help="one-shot question")
    p_ask.add_argument("question")
    p_ask.add_argument("--preset", "-p")
    p_ask.add_argument("--speak", action="store_true")
    p_ask.set_defaults(func=cmd_ask)

    # research ──────────────────────────────────────────────────
    p_res = sub.add_parser("research", help="deep research with citations")
    p_res.add_argument("question")
    p_res.add_argument("--speak", action="store_true")
    p_res.set_defaults(func=cmd_research)

    # doctor / agents / gui / serve ─────────────────────────────
    sub.add_parser("doctor", help="health check").set_defaults(func=cmd_doctor)
    sub.add_parser("agents", help="list preset agents").set_defaults(func=cmd_agents)
    sub.add_parser("gui", help="open the JARVIS HUD desktop window").set_defaults(func=cmd_gui)
    sub.add_parser("serve", help="start the web server").set_defaults(func=cmd_serve)

    # init ──────────────────────────────────────────────────────
    p_init = sub.add_parser("init", help="save a preset for tuning")
    p_init.add_argument("--preset", "-p", required=True)
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    # digest ────────────────────────────────────────────────────
    p_digest = sub.add_parser("digest", help="build the morning briefing")
    p_digest.add_argument("--fresh", action="store_true",
                          help="rebuild even if one exists for today")
    p_digest.add_argument("--quiet", "-q", action="store_true",
                          help="print it, don't speak it")
    p_digest.set_defaults(func=cmd_digest)

    # traces ────────────────────────────────────────────────────
    p_traces = sub.add_parser("traces", help="trace stats / learning loop")
    p_traces.add_argument("--learn", action="store_true",
                          help="also write improvement notes")
    p_traces.add_argument("--top", type=int, default=8,
                          help="how many tools to list (default 8)")
    p_traces.set_defaults(func=cmd_traces)

    # skill ─────────────────────────────────────────────────────
    p_skill = sub.add_parser("skill", help="skills marketplace")
    p_skill.add_argument("action",
                         choices=["list", "install", "uninstall", "sync", "add"])
    p_skill.add_argument("source", nargs="?",
                         help="source (github:owner/repo, URL, path) or name")
    p_skill.add_argument("--name", "-n", help="skill name override")
    p_skill.set_defaults(func=cmd_skill)

    # monitor ───────────────────────────────────────────────────
    p_mon = sub.add_parser("monitor", help="monitoring agent")
    p_mon.add_argument("action", choices=["start", "stop", "status"],
                       nargs="?", default="status")
    p_mon.add_argument("--interval", type=int, default=300,
                       help="seconds between cycles (default 300)")
    p_mon.set_defaults(func=cmd_monitor)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    # No subcommand → interactive chat (that's just typing `rs`).
    if not getattr(args, "command", None):
        args = parser.parse_args(["chat"])

    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n  ⚠ interrupted")
        return 130
    except Exception as e:
        import traceback
        if os.getenv("RS_DEBUG"):
            traceback.print_exc()
        return _fail(f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
