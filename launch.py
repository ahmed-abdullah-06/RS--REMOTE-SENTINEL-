# ============================================================
#  R.S. - Red Shirt AI Agent
#  launch.py — Silent master launcher (no terminal window)
#
#  Starts:
#    1. Flask server (server.py) in the background
#    2. System tray icon (tray.py) in the background
#    3. JARVIS HUD (gui2.py) as the main window
#
#  Run with:  pythonw launch.py   (no console)
#  Or just double-click RS.vbs
# ============================================================

import os
import sys
import subprocess
import time
import webbrowser


def _project_dir():
    """Returns the RS project folder (works for script and .exe)."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _python_exec():
    """Returns pythonw.exe if available (no console), else python.exe."""
    exe = sys.executable
    pythonw = exe.replace("python.exe", "pythonw.exe")
    if os.path.exists(pythonw):
        return pythonw
    return exe


def _spawn(script, wait=0):
    """Starts a Python script in the background (no console window)."""
    project = _project_dir()
    cmd     = [_python_exec(), os.path.join(project, script)]
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=project,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=(subprocess.CREATE_NO_WINDOW
                           if os.name == "nt" else 0),
        )
        if wait:
            time.sleep(wait)
        return proc
    except Exception as e:
        print(f"Failed to start {script}: {e}")
        return None


def _server_online():
    """Checks if the Flask server is responding."""
    try:
        import requests
        r = requests.get("http://localhost:5000/ping", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def launch():
    """Master launcher — starts the whole RS stack silently."""
    project = _project_dir()
    os.chdir(project)          # so all relative paths work
    sys.path.insert(0, project)

    print("=" * 50)
    print("  RS LAUNCHER — starting services...")
    print("=" * 50)

    # ── 1. Flask server (skip if already running) ──
    if _server_online():
        print("  ✓ Server already running")
    else:
        print("  • Starting server...")
        _spawn("server.py")

        # Wait up to 20 seconds for it to come online
        for _ in range(20):
            time.sleep(1)
            if _server_online():
                print("  ✓ Server online")
                break
        else:
            print("  ! Server did not respond — continuing anyway")

    # ── 2. System tray icon ──
    print("  • Starting tray icon...")
    _spawn("tray.py")
    print("  ✓ Tray icon requested")

    # ── 3. JARVIS HUD (main window) ──
    print("  • Starting JARVIS HUD...")
    try:
        # Run the HUD in THIS process so closing it exits cleanly
        import gui2
        app = gui2.RS3App()
        app.mainloop()
    except Exception as e:
        print(f"  ! HUD failed to start: {e}")
        print("  Falling back to opening the HUD in your browser...")
        webbrowser.open("http://localhost:5000/hud")


if __name__ == "__main__":
    launch()
