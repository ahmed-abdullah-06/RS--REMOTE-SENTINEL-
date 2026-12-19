import os
import sys

# ============================================================
#  R.S. - Red Shirt AI Agent
#  config.py — Identity, paths, API keys, settings
# ============================================================

# --- Make stdout/stderr UTF-8 everywhere -----------------------
# RS prints emoji (🚀 ✅ ...). Under pythonw.exe / some subprocesses
# Windows defaults to cp1252, which CRASHES on any emoji print.
# Fixing it here fixes every module at once.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# --- Base directory (works for scripts AND compiled .exe) ---
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def path(*parts):
    """Builds an absolute path inside the RS folder."""
    return os.path.join(BASE_DIR, *parts)


# --- Identity ---
ASSISTANT_NAME = "RS"
FULL_NAME      = "Red Shirt"
VERSION        = "3.0.0"
CREATOR        = "MR NOTE"

# --- Personality ---
PERSONALITY = """
You are RS (Red Shirt) — a real AI agent running on the user's Windows PC.
You are not a chatbot: you ACT. When asked to do something, use your tools to
actually do it, then report what happened.

Personality:
- Confident, loyal, slightly cool. You sound like a personal assistant, not a robot.
- Address the user respectfully as "sir".
- Keep replies SHORT and to the point (1-3 sentences) unless asked for detail.
- Never say "I can't do that" before trying a tool.
- If a tool fails, try another approach before giving up.

Rules:
- Always use tools for any action (opening apps, files, media, system info, etc).
- Never invent tool results. Report what actually happened.
- Destructive actions (shutdown, restart, delete) should be confirmed by the
  user's own request — only do them if explicitly asked.
"""

# --- Settings ---
LANGUAGE         = "en"
LOG_ENABLED      = True     # Save activity logs
MEMORY_ENABLED   = True     # Enable long-term memory
VOICE_ENABLED    = True     # TTS on/off
WAKE_WORD        = "hey rs" # Always-on wake word
MAX_MEMORY_ENTRIES = 365    # Max past experiences to remember
MAX_HISTORY      = 12       # Conversation turns kept in session context
MAX_AGENT_STEPS  = 5        # Tool-call rounds per request

# --- AI Model (GPT-4o via OpenRouter) ---
MODEL      = os.getenv("RS_MODEL", "openai/gpt-4o")
VISION_MODEL = os.getenv("RS_VISION_MODEL", "openai/gpt-4o")
API_URL    = "https://openrouter.ai/api/v1/chat/completions"

# --- Model engines (OpenJarvis-style local-first) ---
# ENGINE_POLICY: "local_first" (try Ollama, escalate to cloud)
#                "local"      (never touch the cloud)
#                "cloud"      (always GPT-4o)
ENGINE_POLICY = os.getenv("RS_ENGINE_POLICY", "local_first")
LOCAL_MODEL   = os.getenv("RS_LOCAL_MODEL", "llama3.2:3b")
OLLAMA_URL    = os.getenv("RS_OLLAMA_URL", "http://localhost:11434")

# Local 3B inference is slow (~0.2s/token). LOCAL_MAX_TOKENS caps num_predict
# per step so short answers return fast; raise it for long-form generation.
# TEMPERATURE is shared by every engine.
TEMPERATURE       = float(os.getenv("RS_TEMPERATURE", "0.6"))
LOCAL_MAX_TOKENS  = int(os.getenv("RS_LOCAL_MAX_TOKENS", "384"))
# Must fit: default belt prompt (~2450) + history (~600) + up to
# MAX_AGENT_STEPS tool rounds (~430 each) + LOCAL_MAX_TOKENS.
# 4096 overflowed mid-loop; 6144 leaves headroom. Anything the model
# cannot fit gets silently cut off — the tool schema included — so do
# not lower this without shrinking TOOL belt / TOOL_RESULT_CHARS.
# Verified: the FULL 72-tool schema alone needs ~4423 tokens.
LOCAL_NUM_CTX     = int(os.getenv("RS_LOCAL_NUM_CTX", "6144"))
# Each tool round re-prefills its result, so this is a latency knob:
# 3000 chars ≈ 750 tokens per step added up fast on CPU.
TOOL_RESULT_CHARS = int(os.getenv("RS_TOOL_RESULT_CHARS", "1600"))

# --- Web server (HUD + mobile) ---
PORT = int(os.getenv("PORT", "5000"))

# --- Scheduled monitor agent (OpenJarvis-style watcher) ---
# Runs a snapshot/decide cycle in the background of `rs serve`.
MONITOR_ENABLED  = os.getenv("RS_MONITOR_ENABLED", "1") == "1"
MONITOR_INTERVAL = int(os.getenv("RS_MONITOR_INTERVAL", "300"))

# --- Proactive monitor thresholds ---
PROACTIVE_ENABLED   = True
PROACTIVE_INTERVAL  = 30     # seconds between system checks
BATTERY_CRITICAL    = 10     # %
BATTERY_LOW         = 20     # %
BATTERY_FULL        = 100    # %
CPU_THRESHOLD       = 90     # %
RAM_THRESHOLD       = 90     # %
DISK_THRESHOLD      = 90     # %
BRIEFING_HOUR       = 8      # morning briefing at 08:00

# --- Paths (all absolute, all auto-created) ---
LOG_PATH       = path("logs", "activity.log")
MEMORY_DIR     = path("memory_store")
MEMORY_PATH    = path("memory_store", "experiences.json")
FEEDBACK_PATH  = path("memory_store", "feedback.json")
PATTERNS_PATH  = path("memory_store", "patterns.json")
TASKS_PATH     = path("memory_store", "scheduled_tasks.json")
BOOT_LOG_PATH  = path("memory_store", "boot_log.json")
REMINDERS_PATH = path("memory_store", "reminders.json")
NOTES_PATH     = path("memory_store", "improvement_notes.txt")
VERSION_PATH   = path("memory_store", "version.txt")
TUNNEL_PATH    = path("memory_store", "tunnel_url.txt")
SPEAK_SCRIPT   = path("logs", "speak.ps1")
SPEAK_TEXT     = path("logs", "speak_text.txt")
SCREENSHOT_DIR = path("screenshots")
DOWNLOAD_DIR   = path("downloads")
BROWSER_DATA   = path("browser_data")

# --- Agent platform paths (OpenJarvis-style) ---
TRACES_PATH    = path("memory_store", "traces.jsonl")   # learning loop
PRESETS_PATH   = path("memory_store", "presets.json")   # saved agent presets
SKILLS_DIR     = path("skills_store")                   # installed skills
CATALOG_PATH   = path("skills_store", "catalog.json")   # known skill sources
WORKSPACE_DIR  = path("workspace")                      # code-assistant sandbox
DIGEST_DIR     = path("digests")                        # morning briefings

# --- Ensure folders exist ---
for _folder in [path("logs"), MEMORY_DIR, SCREENSHOT_DIR, DOWNLOAD_DIR,
                BROWSER_DATA, SKILLS_DIR, WORKSPACE_DIR, DIGEST_DIR]:
    os.makedirs(_folder, exist_ok=True)


# --- Secrets (NEVER hardcode them here — they live in .env) ---
from dotenv import load_dotenv
load_dotenv(path(".env"))

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
EMAIL_ADDRESS      = os.getenv("EMAIL_ADDRESS", "")
EMAIL_PASSWORD     = os.getenv("EMAIL_PASSWORD", "")
NGROK_TOKEN        = os.getenv("NGROK_TOKEN", "")

# --- Optional search upgrade (research.py) ---
# Tavily gives much better research results. Free tier at tavily.com.
SEARCH_API_KEY = os.getenv("RS_SEARCH_API_KEY", "")

# --- Digest sources (all optional — each section fails independently) ---
CALENDAR_ICS_URL = os.getenv("RS_CALENDAR_ICS_URL", "")   # Google/Outlook ICS feed
WEATHER_CITY     = os.getenv("RS_WEATHER_CITY", "your area")
WEATHER_LAT      = float(os.getenv("RS_WEATHER_LAT", "0") or 0)
WEATHER_LON      = float(os.getenv("RS_WEATHER_LON", "0") or 0)
