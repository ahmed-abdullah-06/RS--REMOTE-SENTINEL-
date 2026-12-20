# ============================================================
#  R.S. - Red Shirt AI Agent
#  proactive.py — Background monitor & proactive alerts
#
#  Watches battery / CPU / RAM / disk / internet every few seconds
#  and fires alerts (voice + GUI bubble) WITHOUT being asked.
#  Also powers the reminder system (remind_in_minutes / at_time).
# ============================================================

import os
import json
import time
import datetime
import threading
from collections import deque

import psutil

import config
import memory


# ============================================================
#  ALERT BUS
#  Every alert gets an incrementing id so the GUI / server
#  can poll "give me everything after id N".
# ============================================================

ALERTS = deque(maxlen=200)   # dicts: {id, time, text, kind, speak}
_alert_counter = 0
_alert_lock = threading.Lock()
_alert_callbacks = []
_monitor_thread = None


def _next_id():
    global _alert_counter
    with _alert_lock:
        _alert_counter += 1
        return _alert_counter


def fire_alert(text, kind="system", speak=True):
    """Publishes an alert to every listener (GUI, server, voice)."""
    alert = {
        "id":   _next_id(),
        "time": datetime.datetime.now().strftime("%H:%M:%S"),
        "text": text,
        "kind": kind,
        "speak": speak,
    }
    ALERTS.append(alert)
    memory.log_system(f"ALERT: {text}")

    # Speak it (background thread so the monitor never blocks)
    if speak and config.VOICE_ENABLED:
        try:
            import voice
            threading.Thread(target=voice.speak, args=(text,),
                             daemon=True).start()
        except Exception:
            pass

    # Notify any registered callbacks
    for cb in list(_alert_callbacks):
        try:
            cb(alert)
        except Exception:
            pass

    return alert


def get_alerts(since_id=0):
    """Returns alerts newer than since_id."""
    return [a for a in ALERTS if a["id"] > since_id]


def on_alert(callback):
    """Registers a callback(alert_dict) for every new alert."""
    if callback not in _alert_callbacks:
        _alert_callbacks.append(callback)


# ============================================================
#  REMINDERS
# ============================================================

def _load_reminders():
    try:
        if os.path.exists(config.REMINDERS_PATH):
            with open(config.REMINDERS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return []


def _save_reminders(reminders):
    try:
        os.makedirs(config.MEMORY_DIR, exist_ok=True)
        with open(config.REMINDERS_PATH, "w", encoding="utf-8") as f:
            json.dump(reminders, f, indent=2, ensure_ascii=False)
    except Exception as e:
        memory.log_error(f"Reminder save error: {e}")


def add_reminder(message, minutes=None, at_time=None):
    """
    Schedules a reminder.
      minutes : fire in N minutes (e.g. 30)
      at_time : fire at "HH:MM" (24h) today, or tomorrow if already past
    Returns a human confirmation string.
    """
    now = datetime.datetime.now()

    if at_time:
        try:
            hh, mm = [int(x) for x in str(at_time).strip().split(":")[:2]]
            fire_at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if fire_at <= now:
                fire_at += datetime.timedelta(days=1)
        except Exception:
            return f"Could not understand time '{at_time}'. Use HH:MM (24h)."
    elif minutes is not None:
        fire_at = now + datetime.timedelta(minutes=float(minutes))
    else:
        return "No reminder time given."

    reminders = _load_reminders()
    entry = {
        "id":      int(time.time() * 1000),
        "message": str(message),
        "fire_at": fire_at.strftime("%Y-%m-%d %H:%M:%S"),
        "created": now.strftime("%Y-%m-%d %H:%M:%S"),
    }
    reminders.append(entry)
    _save_reminders(reminders)

    if at_time:
        return f"I'll remind you at {fire_at.strftime('%I:%M %p')}, sir: {message}"
    return (f"I'll remind you in {int(float(minutes))} minute(s), "
            f"sir: {message}")


def list_reminders():
    """Returns pending reminders as readable text."""
    reminders = _load_reminders()
    if not reminders:
        return "No pending reminders."
    lines = [f"- {r['message']} at {r['fire_at']}" for r in reminders[-10:]]
    return "Pending reminders:\n" + "\n".join(lines)


def _check_reminders():
    """Fires any reminders whose time has come."""
    reminders = _load_reminders()
    if not reminders:
        return

    now = datetime.datetime.now()
    due, keep = [], []

    for r in reminders:
        try:
            fire_at = datetime.datetime.strptime(r["fire_at"],
                                                 "%Y-%m-%d %H:%M:%S")
            if fire_at <= now:
                due.append(r)
            else:
                keep.append(r)
        except Exception:
            keep.append(r)

    if due:
        _save_reminders(keep)
        for r in due:
            fire_alert(f"Reminder, sir: {r['message']}", kind="reminder")


# ============================================================
#  SYSTEM MONITOR
# ============================================================

_last_state = {
    "battery_percent": None,
    "plugged":         None,
    "internet":        None,
    "briefing_day":    None,
}


def check_system(force=False):
    """
    Runs one monitoring pass. Returns a list of fired alert texts.
    (Deduplicates: won't repeat the same alert until conditions recover.)
    """
    fired = []

    # ── Battery ──
    try:
        bat = psutil.sensors_battery()
        if bat:
            pct      = bat.percent
            plugged  = bat.power_plugged
            last_pct = _last_state["battery_percent"]

            # Fires on crossing a threshold, not every 30 seconds
            if pct <= config.BATTERY_CRITICAL and (
                    last_pct is None or last_pct > config.BATTERY_CRITICAL):
                fired.append(f"Sir, battery is critically low at {pct:.0f}%.")
            elif pct <= config.BATTERY_LOW and (
                    last_pct is None or last_pct > config.BATTERY_LOW):
                fired.append(f"Sir, battery is at {pct:.0f}%. You may want to charge.")
            elif (pct >= config.BATTERY_FULL and plugged and
                  last_pct != config.BATTERY_FULL):
                fired.append("Battery fully charged, sir.")

            # Coming off battery after a low warning
            if plugged and _last_state["plugged"] is False and \
               (last_pct or 100) <= config.BATTERY_LOW:
                fired.append("Charging detected, sir. Battery is plugged in.")

            _last_state["battery_percent"] = pct
            _last_state["plugged"]         = plugged
    except Exception:
        pass

    # ── CPU ──
    try:
        cpu = psutil.cpu_percent(interval=0.5)
        if cpu > config.CPU_THRESHOLD and _last_state.get("cpu_high") is not True:
            fired.append(f"Sir, CPU usage is very high at {cpu:.0f}%.")
            _last_state["cpu_high"] = True
        elif cpu < config.CPU_THRESHOLD - 10:
            _last_state["cpu_high"] = False
    except Exception:
        pass

    # ── RAM ──
    try:
        ram = psutil.virtual_memory()
        if ram.percent > config.RAM_THRESHOLD and \
                _last_state.get("ram_high") is not True:
            fired.append(f"Sir, RAM is at {ram.percent:.0f}%. "
                         "Close some applications.")
            _last_state["ram_high"] = True
        elif ram.percent < config.RAM_THRESHOLD - 10:
            _last_state["ram_high"] = False
    except Exception:
        pass

    # ── Disk C: ──
    try:
        disk = psutil.disk_usage("C:\\")
        if disk.percent > config.DISK_THRESHOLD and \
                _last_state.get("disk_high") is not True:
            fired.append(f"Sir, C: drive is {disk.percent:.0f}% full.")
            _last_state["disk_high"] = True
        elif disk.percent < config.DISK_THRESHOLD - 10:
            _last_state["disk_high"] = False
    except Exception:
        pass

    # ── Internet ──
    try:
        import requests
        requests.get("https://www.google.com", timeout=4)
        online = True
    except Exception:
        online = False

    was_online = _last_state["internet"]
    if was_online is False and online:
        fired.append("Internet connection is back, sir.")
    elif was_online is True and not online:
        fired.append("Sir, internet connection appears to be down.")
    _last_state["internet"] = online

    # ── Morning briefing (once per day) ──
    now = datetime.datetime.now()
    if now.hour >= config.BRIEFING_HOUR and \
            _last_state["briefing_day"] != now.date().isoformat():
        _last_state["briefing_day"] = now.date().isoformat()
        if force or now.hour == config.BRIEFING_HOUR:
            try:
                ram = psutil.virtual_memory()
                briefing = (
                    f"Good morning sir. It is {now.strftime('%A, %B %d')}, "
                    f"{now.strftime('%I:%M %p')}. RAM is at {ram.percent:.0f}%, "
                    f"CPU at {psutil.cpu_percent(interval=0.3):.0f}%. "
                    f"You have {memory.get_memory_count()} memories stored.")
            except Exception:
                briefing = (f"Good morning sir. It is "
                            f"{now.strftime('%A, %B %d')}.")
            fired.append(briefing)

    # ── Publish everything ──
    for text in fired:
        fire_alert(text)

    return fired


def get_monitor_status():
    """One-shot status report (also used by the brain's get_monitor_status tool)."""
    lines = []
    try:
        bat = psutil.sensors_battery()
        if bat:
            state = "charging" if bat.power_plugged else "on battery"
            lines.append(f"Battery : {bat.percent:.0f}% ({state})")
        else:
            lines.append("Battery : no battery (desktop)")
    except Exception:
        lines.append("Battery : unavailable")

    try:
        lines.append(f"CPU     : {psutil.cpu_percent(interval=0.5):.0f}%")
    except Exception:
        lines.append("CPU     : unavailable")

    try:
        ram = psutil.virtual_memory()
        lines.append(f"RAM     : {ram.percent:.0f}% "
                     f"({ram.used / 1024**3:.1f}GB of {ram.total / 1024**3:.1f}GB)")
    except Exception:
        lines.append("RAM     : unavailable")

    try:
        disk = psutil.disk_usage("C:\\")
        lines.append(f"Disk C: : {disk.percent:.0f}% full")
    except Exception:
        lines.append("Disk C: : unavailable")

    lines.append(f"Internet: {'Online' if _last_state['internet'] else 'Offline'}")
    lines.append(f"Reminders pending: {len(_load_reminders())}")

    return "PC status:\n" + "\n".join(lines)


# ============================================================
#  MONITOR LOOP
# ============================================================

def _monitor_loop():
    memory.log_system("Proactive monitor started")
    # First pass runs silently (records baseline, no alert storm)
    check_system()

    while True:
        try:
            time.sleep(config.PROACTIVE_INTERVAL)
            if not config.PROACTIVE_ENABLED:
                continue
            check_system()
            _check_reminders()
        except Exception as e:
            memory.log_error(f"Proactive monitor error: {e}")


def start_monitor():
    """Starts the background monitor thread (idempotent)."""
    global _monitor_thread
    if _monitor_thread and _monitor_thread.is_alive():
        return _monitor_thread

    _monitor_thread = threading.Thread(target=_monitor_loop, daemon=True)
    _monitor_thread.start()
    return _monitor_thread


def stop_monitor():
    """Stops the monitor (the thread dies with the process otherwise)."""
    global _monitor_thread
    _monitor_thread = None


# ============================================================
#  MAIN — Test monitor directly
# ============================================================

if __name__ == "__main__":
    print("=" * 50)
    print("  RS Proactive Monitor — Test Mode")
    print("=" * 50)
    print()
    print(get_monitor_status())
    print()
    print("Firing a test alert in 3 seconds...")
    time.sleep(3)
    fire_alert("This is a test alert from RS.")
    print(f"Alerts so far: {json.dumps(get_alerts(0), indent=2)}")
