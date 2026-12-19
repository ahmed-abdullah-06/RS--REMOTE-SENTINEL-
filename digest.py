# ============================================================
#  R.S. - Red Shirt AI Agent
#  digest.py — morning digest (spoken daily briefing)
#
#  OpenJarvis's flagship preset: a spoken briefing assembled from
#  email, calendar, system health and news. RS builds the same,
#  from sources that need no API keys:
#
#     weather  → Open-Meteo + IP geolocation
#     email    → Gmail over IMAP (.env credentials)
#     calendar → optional ICS feed (RS_CALENDAR_ICS_URL)
#     news     → BBC + Google News RSS
#     system   → CPU / RAM / disk / battery
#     pending  → RS's own reminders
#
#  The digest is spoken with voice.speak and saved to digests/.
# ============================================================

import os
import re
import datetime
import xml.etree.ElementTree as ET

import requests

import config
import engines
import voice
import traces


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")

NEWS_FEEDS = [
    ("Top stories", "https://feeds.bbci.co.uk/news/rss.xml"),
    ("World",       "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Technology",  "https://feeds.bbci.co.uk/news/technology/rss.xml"),
]


# ============================================================
#  PART 1 — SOURCES
# ============================================================

def _geolocate():
    """(city, lat, lon) from public IP — best effort, offline-safe."""
    for url in ("http://ip-api.com/json/",
                "https://ipapi.co/json/"):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=6)
            d = r.json()
            lat, lon = d.get("lat"), d.get("lon")
            city = d.get("city") or d.get("city_name") or "your area"
            if lat and lon:
                return city, float(lat), float(lon)
        except Exception:
            continue
    return None, None, None


def weather():
    """Today's forecast from Open-Meteo (no API key)."""
    city, lat, lon = _geolocate()
    if lat is None:
        lat, lon = config.WEATHER_LAT, config.WEATHER_LON
        city = config.WEATHER_CITY

    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lon,
                    "current": "temperature_2m,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "forecast_days": 1, "timezone": "auto"},
            headers={"User-Agent": UA}, timeout=10)
        d = r.json()

        cur  = d.get("current", {})
        day  = d.get("daily", {})
        temp = cur.get("temperature_2m")
        code = cur.get("weather_code", -1)
        hi   = (day.get("temperature_2m_max") or [None])[0]
        lo   = (day.get("temperature_2m_min") or [None])[0]
        rain = (day.get("precipitation_probability_max") or [None])[0]

        desc = _wmo(code)
        parts = [f"Weather in {city}: {desc}"]
        if temp is not None:
            parts.append(f"{round(temp)}°C now")
        if hi is not None and lo is not None:
            parts.append(f"high {round(hi)}°, low {round(lo)}°")
        if rain is not None:
            parts.append(f"{round(rain)}% chance of rain")
        return ", ".join(parts) + "."
    except Exception as e:
        return f"Weather unavailable right now ({type(e).__name__})."


def _wmo(code):
    """WMO weather code → words."""
    table = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy",
             3: "overcast", 45: "fog", 48: "freezing fog",
             51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
             61: "light rain", 63: "rain", 65: "heavy rain",
             66: "freezing rain", 67: "freezing rain",
             71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
             80: "rain showers", 81: "rain showers", 82: "violent rain showers",
             85: "snow showers", 86: "snow showers",
             95: "thunderstorm", 96: "thunderstorm with hail",
             99: "severe thunderstorm with hail"}
    return table.get(code, "mixed conditions")


def system_health():
    """Brief machine status for the briefing."""
    try:
        import psutil
        lines = []
        if psutil.sensors_battery():
            b = psutil.sensors_battery()
            state = "charging" if b.power_plugged else "on battery"
            lines.append(f"Battery {round(b.percent)}% {state}")
        lines.append(f"CPU {psutil.cpu_percent(interval=0.4)}%")
        lines.append(f"RAM {psutil.virtual_memory().percent}% used")
        lines.append(f"Disk C: {psutil.disk_usage('C:\\').percent}% used")
        return ", ".join(lines) + "."
    except Exception as e:
        return f"System check failed ({type(e).__name__})."


def email_digest(limit=3):
    """Unread count + newest senders, over IMAP (Gmail app password)."""
    if not config.EMAIL_ADDRESS or not config.EMAIL_PASSWORD:
        return None      # not configured → silently skip this section

    import imaplib
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com", 993)
        mail.login(config.EMAIL_ADDRESS, config.EMAIL_PASSWORD)
        mail.select("INBOX")

        typ, data = mail.search(None, "UNSEEN")
        unseen = len(data[0].split()) if typ == "OK" else 0

        newest = []
        if unseen:
            typ, data = mail.search(None, "UNSEEN")
            ids = data[0].split()[-limit:]
            for msg_id in reversed(ids):
                typ, msg_data = mail.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                header = msg_data[0][1].decode("utf-8", errors="replace")
                sender = _header(header, "From")
                subject = _header(header, "Subject")
                newest.append(f"{sender}: {subject}")

        mail.logout()

        if not unseen:
            return "Inbox is clear — no unread email."
        out = [f"{unseen} unread email{'s' if unseen != 1 else ''}."]
        out += [f"  · {line}" for line in newest]
        return "\n".join(out)

    except Exception as e:
        return f"Email unavailable ({type(e).__name__}). Check the Gmail app password."


def _header(text, name):
    m = re.search(rf"{name}:\s*(.+)", text, re.IGNORECASE)
    return m.group(1).strip() if m else "?"


def calendar_digest():
    """Today's events from an ICS feed (RS_CALENDAR_ICS_URL)."""
    if not config.CALENDAR_ICS_URL:
        return None

    try:
        r = requests.get(config.CALENDAR_ICS_URL, headers={"User-Agent": UA},
                         timeout=10)
        r.raise_for_status()
    except Exception as e:
        return f"Calendar unavailable ({type(e).__name__})."

    today = datetime.date.today()
    events = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", r.text, re.S):
        summary = _ics_field(block, "SUMMARY") or "Event"
        start   = _ics_field(block, "DTSTART") or ""
        when    = _ics_when(start)
        if when and when.date() == today:
            events.append(f"{when.strftime('%H:%M')} {summary}")
        elif when is None and start[:8] == today.strftime("%Y%m%d"):
            events.append(f"{summary} (all day)")

    if not events:
        return "Nothing on the calendar today."
    return "Calendar today:\n" + "\n".join(f"  · {e}" for e in sorted(events)[:8])


def _ics_field(block, name):
    m = re.search(rf"{name}[^:]*:\s*(.+)", block)
    return m.group(1).strip() if m else None


def _ics_when(raw):
    raw = raw.strip()
    try:
        if raw.endswith("Z"):
            return datetime.datetime.strptime(raw, "%Y%m%dT%H%M%SZ")
        if "T" in raw:
            return datetime.datetime.strptime(raw[:15], "%Y%m%dT%H%M%S")
        return None
    except Exception:
        return None


def news(limit=4):
    """Top headlines from RSS (stdlib XML parser — no extra deps)."""
    headlines = []
    for label, url in NEWS_FEEDS:
        if len(headlines) >= limit + 2:
            break
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=8)
            root = ET.fromstring(r.content)
            items = root.findall(".//item")[:limit]
            for item in items:
                title = (item.findtext("title") or "").strip()
                if title:
                    headlines.append((label, title))
        except Exception:
            continue

    if not headlines:
        return "News feed unavailable right now."

    out = ["Top headlines:"]
    for label, title in headlines[:limit + 2]:
        out.append(f"  · [{label}] {title}")
    return "\n".join(out)


def reminders():
    """RS's own pending reminders."""
    try:
        import proactive
        items = proactive.list_reminders()
    except Exception:
        return None
    if not items:
        return None

    # list_reminders() returns readable TEXT ("Pending reminders:\n…"),
    # but older/other callers may hand back the raw dict list — accept
    # both, or the digest route 500s with 'str' has no attribute 'get'.
    if isinstance(items, str):
        return items if items.lower() != "no pending reminders." else None

    lines = ["Pending reminders:"]
    for r in items[:5]:
        text = r.get("message", r) if isinstance(r, dict) else r
        when = r.get("fire_at", "") if isinstance(r, dict) else ""
        lines.append(f"  · {text}" + (f" @ {when}" if when else ""))
    return "\n".join(lines)


# ============================================================
#  PART 2 — ASSEMBLE
# ============================================================

def build_digest(speak=True, polish=True, on_step=None):
    """
    Builds the full briefing.
    Returns {"text", "spoken", "time", "engine", "latency_ms"}.
    """
    def emit(event):
        if on_step:
            try:
                on_step(event)
            except Exception:
                pass

    t0 = datetime.datetime.now()
    now = t0.strftime("%A, %d %B %Y, %H:%M")
    emit({"type": "tool", "name": "build_digest", "args": {}})

    # ── Gather sections (each one fails independently) ──
    sections = [f"Good day, sir. It is {now}."]

    emit({"type": "tool", "name": "weather", "args": {}})
    sections.append(weather())

    emit({"type": "tool", "name": "system_health", "args": {}})
    sections.append(system_health())

    emit({"type": "tool", "name": "email", "args": {}})
    mail = email_digest()
    if mail:
        sections.append(mail)

    emit({"type": "tool", "name": "calendar", "args": {}})
    cal = calendar_digest()
    if cal:
        sections.append(cal)

    emit({"type": "tool", "name": "reminders", "args": {}})
    rem = reminders()
    if rem:
        sections.append(rem)

    emit({"type": "tool", "name": "news", "args": {}})
    sections.append(news())

    raw_text = "\n\n".join(sections)

    # ── Optional: let the model tighten it up (local model preferred) ──
    spoken = raw_text
    engine_used = None
    usage = {}
    if polish:
        emit({"type": "tool", "name": "polish", "args": {}})
        try:
            reply = engines.chat_with_fallback(
                [{"role": "user", "content":
                    "Tighten this daily briefing into a natural spoken script. "
                    "Keep every fact, keep it under 180 words, no markdown, "
                    "address the user as 'sir'.\n\n" + raw_text}],
                policy="local", max_tokens=400)
            polished = (reply.get("content") or "").strip()
            if polished and len(polished) > 60:
                spoken = polished
                engine_used = reply.get("engine")
                usage = reply.get("usage", {})
        except engines.EngineError:
            pass        # unpolished briefing is still a good briefing

    # ── Speak + persist ──
    if speak:
        emit({"type": "tool", "name": "speak", "args": {}})
        voice.speak(spoken, block=False)

    stamp = t0.strftime("%Y-%m-%d_%H%M")
    path = os.path.join(config.DIGEST_DIR, f"digest_{stamp}.txt")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw_text)
    except Exception:
        path = None

    latency = int((datetime.datetime.now() - t0).total_seconds() * 1000)
    emit({"type": "final", "text": spoken})

    traces.record(preset="morning_digest", engine=engine_used or "none",
                  model=config.MODEL, user_input="daily digest",
                  steps=[{"type": "tool", "name": "build_digest",
                          "result": f"{len(sections)} sections"}],
                  final=spoken[:400], usage=usage, latency_ms=latency, ok=True,
                  extra={"sections": len(sections)})

    return {"text": raw_text, "spoken": spoken, "time": now,
            "engine": engine_used, "latency_ms": latency, "saved": path}


def digest_onetime(speak=True):
    """CLI convenience — returns the spoken text."""
    d = build_digest(speak=speak)
    return d["spoken"]
