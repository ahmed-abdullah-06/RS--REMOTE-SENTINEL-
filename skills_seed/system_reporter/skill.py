# ============================================================
#  skill: system_reporter — deep machine report
#  Installed by rs skill install (bundled seed skill)
# ============================================================

import os
import platform
import datetime

SKILL = {
    "name": "system_reporter",
    "description": "Deep machine report: hardware, OS, processes, network, uptime.",
    "tools": [
        {"name": "system_report",
         "description": "Report on the machine: all, hardware, os, processes, network or uptime.",
         "properties": {
             "section": {"type": "string",
                         "description": "all | hardware | os | processes | network | uptime",
                         "enum": ["all", "hardware", "os", "processes", "network", "uptime"]},
             "top": {"type": "integer", "default": 5,
                     "description": "How many processes to list"},
         },
         "required": []},
        {"name": "top_processes",
         "description": "Busiest processes by cpu, ram or name.",
         "properties": {
             "count": {"type": "integer", "default": 8},
             "sort_by": {"type": "string", "enum": ["cpu", "ram", "name"],
                         "default": "cpu"},
         },
         "required": []},
    ],
}

_SYSTEM_CACHE = {}


def _psutil():
    import psutil
    return psutil


def _hardware():
    p = _psutil()
    lines = []
    try:
        freq = p.cpu_freq()
        if freq:
            lines.append(f"CPU: {platform.processor() or platform.machine()} "
                         f"({p.cpu_count(logical=False) or p.cpu_count()} cores, "
                         f"now {round(freq.current)} MHz)")
        else:
            lines.append(f"CPU: {platform.processor() or platform.machine()} "
                         f"({p.cpu_count()} logical cores)")
        lines.append(f"CPU load: {p.cpu_percent(interval=0.3)}%")
    except Exception as e:
        lines.append(f"CPU: unavailable ({e})")

    try:
        vm = p.virtual_memory()
        lines.append(f"RAM: {round(vm.total / 1_073_741_824, 1)} GB total, "
                     f"{vm.percent}% used")
    except Exception as e:
        lines.append(f"RAM: unavailable ({e})")

    for label, path in (("C:", "C:\\"),):
        try:
            d = p.disk_usage(path)
            lines.append(f"Disk {label} {round(d.total / 1_073_741_824)} GB, "
                         f"{d.percent}% used, {round(d.free / 1_073_741_824)} GB free")
        except Exception:
            pass

    try:
        b = p.sensors_battery()
        if b:
            state = "charging" if b.power_plugged else "on battery"
            lines.append(f"Battery: {round(b.percent)}% {state}")
    except Exception:
        pass
    return lines


def _os_info():
    lines = [f"OS: {platform.system()} {platform.release()} ({platform.version()})",
             f"Machine: {platform.machine()}  Node: {platform.node()}",
             f"Python: {platform.python_version()}  {platform.python_implementation()}"]
    try:
        boot = _psutil().boot_time()
        up = datetime.datetime.now() - datetime.datetime.fromtimestamp(boot)
        hours = up.total_seconds() / 3600
        lines.append(f"Uptime: {int(hours)}h {int((hours % 1) * 60)}m")
    except Exception:
        pass
    try:
        lines.append(f"User: {os.environ.get('USERNAME', '?')}")
    except Exception:
        pass
    return lines


def _processes(top=5):
    p = _psutil()
    rows = []
    try:
        for proc in p.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                info = proc.info
                rows.append((info.get("cpu_percent") or 0,
                             info.get("memory_percent") or 0,
                             info.get("pid"), info.get("name") or "?"))
            except Exception:
                continue
    except Exception as e:
        return [f"process list unavailable: {e}"]

    rows.sort(reverse=True)
    lines = [f"Top by CPU ({min(top, len(rows))} of {len(rows)} processes):"]
    for cpu, ram, pid, name in rows[:top]:
        lines.append(f"  {name[:28]:28s} pid {pid:<7} cpu {cpu:5.1f}%  ram {ram:4.1f}%")
    return lines


def _network():
    p = _psutil()
    lines = []
    try:
        addrs = p.net_if_addrs()
        stats = p.net_if_stats()
        for iface, values in addrs.items():
            if not stats.get(iface) or not stats[iface].isup:
                continue
            for v in values:
                if v.family.name == "AF_INET" and not v.address.startswith("127."):
                    lines.append(f"  {iface}: {v.address}")
        if not lines:
            lines.append("  no active IPv4 interfaces")
    except Exception as e:
        lines.append(f"  unavailable: {e}")

    try:
        import requests
        r = requests.get("https://api.ipify.org?format=json", timeout=5)
        lines.append(f"  public IP: {r.json().get('ip', '?')}")
    except Exception:
        lines.append("  public IP: unreachable (offline?)")
    return lines


def _uptime():
    p = _psutil()
    lines = []
    try:
        boot = datetime.datetime.fromtimestamp(p.boot_time())
        now = datetime.datetime.now()
        delta = now - boot
        lines.append(f"Booted: {boot.strftime('%Y-%m-%d %H:%M')}")
        lines.append(f"Up: {delta.days}d {delta.seconds // 3600}h "
                     f"{(delta.seconds % 3600) // 60}m")
    except Exception as e:
        lines.append(f"unavailable: {e}")
    lines.append(f"Processes: {len(p.pids())}")
    return lines


_SECTIONS = {"hardware": _hardware, "os": _os_info, "uptime": _uptime,
             "processes": lambda: _processes(6), "network": _network}


def run(tool, args):
    if tool == "system_report":
        section = str(args.get("section", "all")).lower()
        top = int(args.get("top", 5) or 5)

        if section == "all":
            out = (["== HARDWARE =="] + _hardware() +
                   ["", "== OS =="] + _os_info() +
                   ["", "== NETWORK =="] + _network() +
                   ["", "== UPTIME =="] + _uptime() +
                   ["", "== PROCESSES =="] + _processes(top))
            return "\n".join(out)

        fn = _SECTIONS.get(section)
        if not fn:
            return (f"Unknown section '{section}'. Use all, hardware, os, "
                    f"processes, network or uptime.")
        if section == "processes":
            fn = lambda: _processes(top)
        return "\n".join(fn())

    if tool == "top_processes":
        count = max(1, min(int(args.get("count", 8) or 8), 30))
        sort_by = str(args.get("sort_by", "cpu")).lower()

        p = _psutil()
        rows = []
        for proc in p.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                i = proc.info
                rows.append((i.get("name") or "?", i.get("pid"),
                             i.get("cpu_percent") or 0,
                             i.get("memory_percent") or 0))
            except Exception:
                continue

        if sort_by == "name":
            rows.sort(key=lambda r: r[0].lower())
        elif sort_by == "ram":
            rows.sort(key=lambda r: r[3], reverse=True)
        else:
            rows.sort(key=lambda r: r[2], reverse=True)

        lines = [f"Top {min(count, len(rows))} by {sort_by}:"]
        for name, pid, cpu, ram in rows[:count]:
            lines.append(f"  {name[:30]:30s} pid {pid:<7} cpu {cpu:5.1f}%  ram {ram:4.1f}%")
        return "\n".join(lines)

    return f"system_reporter has no tool '{tool}'."
