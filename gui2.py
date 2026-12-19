# ============================================================
#  R.S. - Red Shirt AI Agent
#  gui2.py — Desktop shell for the JARVIS HUD
#
#  Opens a frameless native window that renders the holographic
#  web interface (app/hud.html) served by the Flask server.
#
#  Run:  python gui2.py        (or double-click RS.vbs)
# ============================================================

import os
import sys
import time
import socket
import subprocess
import webbrowser

import config


# ── Settings ────────────────────────────────────────────────
HOST       = "127.0.0.1"
PORT       = int(os.environ.get("PORT", 5000))
HUD_URL    = f"http://{HOST}:{PORT}/hud"
WINDOW_TITLE = "RS — Red Shirt AI Agent"
WIN_W, WIN_H = 1440, 900


def _project_dir():
    return config.BASE_DIR


def _server_online():
    """True if the Flask server answers /ping."""
    try:
        import requests
        r = requests.get(f"http://{HOST}:{PORT}/ping", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def _port_open():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((HOST, PORT)) == 0


def ensure_server(start_if_missing=True, timeout=30):
    """
    Makes sure the Flask backend is running.
    RS works standalone: if the server is down we spawn it ourselves.
    """
    if _server_online():
        return True
    if not start_if_missing:
        return False

    print("🖥  Starting RS server for the HUD...")

    python = sys.executable
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        creationflags = 0

    subprocess.Popen(
        [python, os.path.join(_project_dir(), "server.py")],
        cwd=_project_dir(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    # Wait for it to come online (boot sequence takes a few seconds)
    for _ in range(timeout):
        time.sleep(1)
        if _server_online():
            print("✅  RS server online")
            return True

    print("⚠  Server did not respond — opening the HUD anyway")
    return _port_open()


# ── JS bridge (the HUD's ✕ button calls these) ─────────────
class _Api:
    def __init__(self, window=None):
        self.window = window

    def close(self):
        try:
            if self.window:
                self.window.destroy()
        finally:
            # Give the window a moment, then make sure we exit
            import threading
            threading.Timer(0.6, lambda: os._exit(0)).start()

    def minimize(self):
        try:
            if self.window:
                self.window.minimize()
        except Exception:
            pass

    def hello(self):
        return "rs"


class RS3App:
    """
    Desktop shell. Keeps the same interface the old GUI had:
        app = RS3App(); app.mainloop()
    """

    def __init__(self, url=HUD_URL):
        self.url = url
        self.window = None

    def mainloop(self):
        # 1) backend up?
        ensure_server()

        # 2) pywebview available? (real frameless desktop window)
        try:
            import webview
        except Exception as e:
            print(f"⚠  pywebview unavailable ({e}) — opening the browser instead.")
            webbrowser.open(self.url)
            return

        api = _Api()
        try:
            self.window = webview.create_window(
                WINDOW_TITLE,
                self.url,
                js_api=api,
                width=WIN_W,
                height=WIN_H,
                frameless=True,
                easy_drag=True,
                min_size=(980, 620),
                background_color="#04070c",
            )
            api.window = self.window
            print("🖥  JARVIS HUD window opened")
            webview.start(debug=False)
        except Exception as e:
            print(f"⚠  Desktop window failed ({e}) — falling back to the browser.")
            webbrowser.open(self.url)

        print("🖥  HUD closed")


# ============================================================
#  MAIN — run the HUD directly
# ============================================================
if __name__ == "__main__":
    print("=" * 50)
    print(f"  {config.FULL_NAME} — JARVIS HUD")
    print(f"  HUD : {HUD_URL}")
    print("=" * 50)
    RS3App().mainloop()
