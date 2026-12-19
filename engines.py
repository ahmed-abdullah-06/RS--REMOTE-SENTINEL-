# ============================================================
#  R.S. - Red Shirt AI Agent
#  engines.py — model engines (local-first, cloud fallback)
#
#  OpenJarvis idea: personal AI runs ON the device by default and
#  only reaches for the cloud when it must. RS does the same:
#
#     OllamaEngine (local, private, free, offline)
#              │  unavailable / failed
#              ▼
#     OpenRouterEngine (GPT-4o via OpenRouter)
#
#  Every engine normalizes its reply into ONE shape so brain.py,
#  agents.py and rs.py never care which model answered:
#     {"content": str|None,
#      "tool_calls": [{"id","name","args"}],
#      "usage": {"prompt_tokens","completion_tokens"},
#      "latency_ms": int, "engine": str, "model": str}
# ============================================================

import time
import json
import os
import shutil
import subprocess
import threading

import requests

import config


# ============================================================
#  PART 1 — ENGINE BASE
# ============================================================

class EngineError(Exception):
    """Raised when an engine cannot produce a reply."""


class BaseEngine:
    """Common interface every model backend implements."""

    name   = "base"
    model  = ""
    is_local = False

    def available(self):
        """(bool ready, str reason) — is this engine usable right now?"""
        return False, "not implemented"

    def chat(self, messages, tools=None, max_tokens=1500):
        """Returns the normalized response dict. Raises EngineError."""
        raise EngineError("not implemented")

    # -- helpers ------------------------------------------------------
    def _normalize_tool_calls(self, raw_calls):
        """Turns engine-specific tool calls into [{"id","name","args"}]."""
        out = []
        for i, call in enumerate(raw_calls or []):
            fn = call.get("function", call)
            name = fn.get("name", "")
            args = fn.get("arguments", fn.get("args", {}))

            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:
                    # Model emitted invalid JSON — keep the raw text so the
                    # tool still receives something usable.
                    args = {"_raw": args}
            if not isinstance(args, dict):
                args = {}

            out.append({
                "id": call.get("id") or f"call_{int(time.time()*1000)}_{i}",
                "name": name,
                "args": args,
            })
        return out

    def _usage(self, data):
        """Extracts token usage if the backend reports it."""
        u = data.get("usage") or {}
        return {
            "prompt_tokens":     u.get("prompt_tokens", u.get("prompt_eval_count", 0)),
            "completion_tokens": u.get("completion_tokens", u.get("eval_count", 0)),
        }


# ============================================================
#  PART 2 — LOCAL ENGINE (Ollama)
# ============================================================

class OllamaEngine(BaseEngine):
    """
    Runs a local model through Ollama's HTTP API.
    Private, offline, free — RS's preferred brain.
    """

    name     = "ollama"
    is_local = True

    def __init__(self, model=None, url=None):
        self.url   = (url or config.OLLAMA_URL).rstrip("/")
        self.model = model or config.LOCAL_MODEL
        self._tags_cache = None
        self._tags_time  = 0.0

    # -- self-healing: revive the daemon when it dies ------------
    _last_start_attempt = 0.0

    def _start_server(self, wait=15.0):
        """
        Launches `ollama serve` if the API is down, then waits for it.

        Ollama dies quietly — idle shutdown, laptop sleep, an update —
        and without it `local_first` silently degrades to the paid cloud
        fallback (which this machine has no credits for anyway). Better
        to spend 15s reviving the local brain than to fail expensively.
        Rate-limited so a dead install cannot spawn a herd of daemons.
        """
        now = time.time()
        if now - OllamaEngine._last_start_attempt < 60:
            return False
        OllamaEngine._last_start_attempt = now

        exe = shutil.which("ollama") or os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Programs", "Ollama", "ollama.exe")
        if not exe or not os.path.exists(exe):
            return False

        try:
            kwargs = {}
            if os.name == "nt":
                # no console window, detached from this process
                kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x08)
                                           | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
            subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                             **kwargs)
        except Exception:
            return False

        deadline = time.time() + wait
        while time.time() < deadline:
            try:
                requests.get(f"{self.url}/api/tags", timeout=2).raise_for_status()
                self._tags_cache = None      # stale "down" verdict must go
                self._tags_time  = 0.0
                return True
            except Exception:
                time.sleep(0.5)
        return False

    # -- availability -------------------------------------------------
    def _tags(self, refresh=False):
        """GET /api/tags — installed models (cached 30s)."""
        now = time.time()
        if not refresh and self._tags_cache is not None and now - self._tags_time < 30:
            return self._tags_cache

        r = requests.get(f"{self.url}/api/tags", timeout=4)
        r.raise_for_status()
        data = r.json()
        self._tags_cache = [m.get("name", "") for m in data.get("models", [])]
        self._tags_time  = now
        return self._tags_cache

    def installed_models(self, refresh=False):
        try:
            return self._tags(refresh)
        except Exception:
            return []

    def available(self):
        try:
            models = self._tags()
        except Exception:
            # Server looks dead — try to bring it back before giving up.
            if self._start_server():
                try:
                    models = self._tags(refresh=True)
                except Exception as e:
                    return False, f"Ollama restarted but still unreachable ({type(e).__name__})"
            else:
                return False, (f"Ollama is not running. Start it with: ollama serve "
                               f"or launch the Ollama app")

        if not models:
            return False, "Ollama is running but no models are installed. Run: ollama pull llama3.2:3b"

        if self.model not in models:
            # Tolerate the "name:tag" vs "name" mismatch, else pick anything.
            bare = self.model.split(":")[0]
            match = next((m for m in models if m.split(":")[0] == bare), None)
            if match:
                self.model = match
            else:
                return False, (f"Model '{self.model}' is not installed. "
                               f"Installed: {', '.join(models[:6])}")

        return True, f"{self.model} ready"

    # -- chat ---------------------------------------------------------
    def chat(self, messages, tools=None, max_tokens=1500):
        # Local 3B model generates ~0.2s/token — a 1500-token ceiling adds
        # ~30s of dead air after the answer is already done. num_predict is
        # a CAP, not a target: the model stops early at its stop token, so a
        # generous-but-bounded default keeps quality without the tail.
        num_predict = min(int(max_tokens), config.LOCAL_MAX_TOKENS) \
            if self.is_local else int(max_tokens)
        payload = {
            "model":  self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "num_predict": num_predict,
                "temperature": config.TEMPERATURE,
                # Ollama defaults num_ctx to 2048, which silently TRUNCATES
                # the tool schema — Ollama cuts whatever does not fit and
                # the model then hallucinates tools. 6144 fits the default
                # belt (~2450) + history + a full agent round (the full
                # 72-tool schema alone needs ~4423; see config.py).
                "num_ctx": config.LOCAL_NUM_CTX,
                # top_k/top_p cut low-probability tail tokens → fewer wasted
                # generations on the small local model.
                "top_k": 40,
                "top_p": 0.9,
            },
        }
        if tools:
            # Ollama accepts OpenAI-style tool definitions.
            payload["tools"] = tools

        t0 = time.time()
        data = None
        for attempt in (1, 2):
            try:
                r = requests.post(f"{self.url}/api/chat", json=payload, timeout=180)
                r.raise_for_status()
                data = r.json()
                break
            except requests.exceptions.ConnectionError:
                # Daemon died between calls (idle shutdown / sleep). One
                # revive-and-retry, then give up — never fail over to the
                # paid cloud just because the local server went to sleep.
                if attempt == 1 and self._start_server():
                    continue
                raise EngineError("Ollama connection refused")
            except EngineError:
                raise
            except Exception as e:
                raise EngineError(f"Ollama error: {e}")

        msg = data.get("message", {})
        return {
            "content":    (msg.get("content") or "").strip() or None,
            "tool_calls": self._normalize_tool_calls(msg.get("tool_calls")),
            "usage":      self._usage(data),
            "latency_ms": int((time.time() - t0) * 1000),
            "engine":     self.name,
            "model":      self.model,
        }


# ============================================================
#  PART 3 — CLOUD ENGINE (OpenRouter / GPT-4o)
# ============================================================

class OpenRouterEngine(BaseEngine):
    """
    Cloud model through OpenRouter (GPT-4o by default).
    The escalation target when the local model can't cope.
    """

    name     = "openrouter"
    is_local = False

    def __init__(self, model=None):
        self.model = model or config.MODEL

    def available(self):
        if not config.OPENROUTER_API_KEY:
            return False, "No OPENROUTER_API_KEY in .env"
        return True, f"{self.model} ready"

    def chat(self, messages, tools=None, max_tokens=1500):
        payload = {"model": self.model, "messages": messages,
                   "max_tokens": max_tokens}
        if tools:
            payload["tools"]     = tools
            payload["tool_choice"] = "auto"

        t0 = time.time()
        data = self._post(payload)

        # Low-credit guard: OpenRouter 402s when the requested max_tokens
        # exceeds what the balance can cover — but tells us exactly what it
        # CAN afford. Retry once at that number instead of failing the run.
        if "error" in data and data["error"].get("code") in (402, 402.0):
            affordable = self._affordable(data["error"].get("message", ""))
            if affordable and 50 < affordable < max_tokens:
                payload["max_tokens"] = affordable
                data = self._post(payload)
            else:
                # out of credits entirely — make it a clear, fixable error
                raise EngineError(
                    "OpenRouter credits exhausted. Add credits at "
                    "openrouter.ai/settings/credits, or install Ollama "
                    "(winget install Ollama.Ollama) to run locally for free.")

        if "error" in data:
            err = data["error"]
            raise EngineError(f"API {err.get('code', '?')}: {err.get('message', 'unknown')}")

        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError):
            raise EngineError("Unexpected API response shape")

        return {
            "content":    (msg.get("content") or "").strip() or None,
            "tool_calls": self._normalize_tool_calls(msg.get("tool_calls")),
            "usage":      self._usage(data),
            "latency_ms": int((time.time() - t0) * 1000),
            "engine":     self.name,
            "model":      self.model,
        }

    def _post(self, payload):
        try:
            r = requests.post(
                config.API_URL,
                headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                         "Content-Type": "application/json"},
                json=payload, timeout=90)
            return r.json()
        except EngineError:
            raise
        except Exception as e:
            raise EngineError(f"OpenRouter error: {e}")

    @staticmethod
    def _affordable(message):
        """Parses 'you ... can only afford 836' out of a 402 message."""
        import re
        m = re.search(r"only afford\s+(\d+)", message or "", re.I)
        if m:
            return int(m.group(1))
        m = re.search(r"(\d+)\s+tokens", message or "", re.I)
        return int(m.group(1)) if m else None


# ============================================================
#  PART 4 — ENGINE POLICY (local-first routing)
# ============================================================

_local   = OllamaEngine()
_cloud   = OpenRouterEngine()
_lock    = threading.Lock()


def local_engine():
    return _local


def cloud_engine():
    return _cloud


def get_engine(policy=None):
    """
    policy: "local_first" (default) | "local" | "cloud"
    Returns the engine RS should TRY FIRST. The fallback logic lives
    in chat_with_fallback().
    """
    policy = (policy or config.ENGINE_POLICY).lower()

    if policy == "cloud":
        return _cloud

    ready, _ = _local.available()
    if policy == "local" or ready:
        return _local

    return _cloud


def chat_with_fallback(messages, tools=None, policy=None, max_tokens=1500):
    """
    Local-first chat. If the chosen engine is unavailable or fails,
    RS escalates to the other one automatically — exactly once —
    and reports which engine actually answered.
    """
    primary = get_engine(policy)
    fallback = _cloud if primary is _local else _local

    with _lock:
        try:
            return primary.chat(messages, tools, max_tokens)
        except EngineError as first_err:
            ready, _ = fallback.available()
            if not ready:
                raise
            try:
                reply = fallback.chat(messages, tools, max_tokens)
                reply["escalated_from"] = f"{primary.name}: {first_err}"
                return reply
            except EngineError:
                raise first_err      # report the original failure


# ============================================================
#  PART 5 — DOCTOR (rs doctor + /doctor)
# ============================================================

def doctor():
    """
    Health report across every engine and capability RS depends on.
    Returns a dict; rs.py and server.py just render it.
    """
    report = {"engines": [], "checks": [], "healthy": True}

    # ── Engines ──
    for engine in (_local, _cloud):
        ready, reason = engine.available()
        report["engines"].append({
            "name":    engine.name,
            "model":   engine.model,
            "local":   engine.is_local,
            "ready":   ready,
            "reason":  reason,
            "primary": get_engine() is engine,
        })
        if not ready and engine is _local:
            report["checks"].append({
                "level": "warn",
                "text":  f"Local model unavailable — {reason}",
                "fix":   "winget install Ollama.Ollama  then  ollama pull llama3.2:3b",
            })

    if not config.OPENROUTER_API_KEY:
        report["checks"].append({
            "level": "warn",
            "text":  "No cloud fallback configured (OPENROUTER_API_KEY missing from .env)",
            "fix":   "Add OPENROUTER_API_KEY=... to .env",
        })

    # ── Internet ──
    try:
        requests.get("https://www.google.com", timeout=3)
        online = True
    except Exception:
        online = False
    report["checks"].append({
        "level": "ok" if online else "warn",
        "text":  "Internet online" if online else "Internet offline (local model still works)",
    })

    # ── Disk / RAM ──
    try:
        import psutil
        disk = psutil.disk_usage("C:\\").percent
        ram  = psutil.virtual_memory().percent
        report["checks"].append({"level": "ok" if disk < 90 else "warn",
                                 "text": f"Disk {disk}%  ·  RAM {ram}%"})
    except Exception:
        pass

    # ── Installed extras ──
    import shutil as _shutil
    ffmpeg = _shutil.which("ffmpeg")
    report["checks"].append({
        "level": "ok" if ffmpeg else "warn",
        "text":  "ffmpeg on PATH" if ffmpeg else
                 "ffmpeg missing — YouTube MP3 conversion will fail",
        "fix":   None if ffmpeg else "winget install Gyan.FFmpeg",
    })

    # ── Desktop shell ──
    try:
        import webview  # noqa: F401
        report["checks"].append({"level": "ok", "text": "pywebview installed (desktop HUD)"})
    except Exception:
        report["checks"].append({"level": "warn", "text": "pywebview missing (HUD will open in browser only)",
                                 "fix": "pip install pywebview"})

    report["healthy"] = not any(c["level"] == "warn" for c in report["checks"])
    report["model"]   = get_engine().model
    report["policy"]  = config.ENGINE_POLICY
    return report


def format_doctor(report=None):
    """Human-readable doctor output for the CLI."""
    report = report or doctor()
    lines = []
    lines.append("=" * 52)
    lines.append(f"  RS DOCTOR — policy: {report['policy']}  ·  active model: {report['model']}")
    lines.append("=" * 52)

    lines.append("\n  ENGINES")
    for e in report["engines"]:
        mark  = "●" if e["ready"] else "○"
        role  = " (primary)" if e["primary"] else ""
        kind  = "local " if e["local"] else "cloud"
        lines.append(f"   {mark} [{kind}] {e['name']:11s} {e['model']:22s}{role}")
        if not e["ready"]:
            lines.append(f"     └─ {e['reason']}")

    lines.append("\n  CHECKS")
    icon = {"ok": "✓", "warn": "⚠", "error": "✗"}
    for c in report["checks"]:
        lines.append(f"   {icon.get(c['level'], '·')} {c['text']}")
        if c.get("fix"):
            lines.append(f"     └─ fix: {c['fix']}")

    lines.append("")
    lines.append("  RESULT: " + ("all systems nominal, sir." if report["healthy"]
                                 else "some items need attention (see ⚠ above)."))
    lines.append("=" * 52)
    return "\n".join(lines)
