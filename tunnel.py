# ============================================================
#  R.S. - Red Shirt AI Assistant
#  tunnel.py — Internet tunnel for mobile access
#  This gives RS a public URL so your phone can reach it
# ============================================================

from pyngrok import ngrok, conf
import requests
import threading
import time
import os
import json
from dotenv import load_dotenv

load_dotenv()

# ── Settings ─────────────────────────────────────────────────
SERVER_URL   = "http://localhost:5000"
TUNNEL_FILE  = "memory_store/tunnel_url.txt"
NGROK_TOKEN  = os.getenv("NGROK_TOKEN", "")  # Put your token in .env

# ── Global tunnel ────────────────────────────────────────────
active_tunnel = None


# ============================================================
#  SET NGROK AUTH TOKEN
# ============================================================

def set_auth_token(token):
    """
    Sets your ngrok auth token.
    You get this free from ngrok.com after signing up.
    Without this, tunnel only works for 2 hours.
    With this, it works forever.
    """
    try:
        ngrok.set_auth_token(token)
        print(f"✅ ngrok token set successfully")
        return True
    except Exception as e:
        print(f"❌ Token error: {e}")
        return False


# ============================================================
#  START TUNNEL
# ============================================================

def start_tunnel():
    """
    Opens a public internet tunnel to RS Flask server.
    Returns the public URL your phone can use.
    """
    global active_tunnel

    try:
        print("🌐 Opening internet tunnel...")

        # Set token if available
        if NGROK_TOKEN:
            ngrok.set_auth_token(NGROK_TOKEN)

        # Kill any existing tunnels first
        ngrok.kill()
        time.sleep(1)

        # Open new tunnel on port 5000 (Flask server port)
        active_tunnel = ngrok.connect(5000, "http")
        public_url    = active_tunnel.public_url

        # Save URL to file so other parts of RS can read it
        os.makedirs("memory_store", exist_ok=True)
        with open(TUNNEL_FILE, "w") as f:
            f.write(public_url)

        print(f"✅ Tunnel opened!")
        print(f"   Public URL : {public_url}")
        print(f"   Mobile URL : {public_url}/mobile")
        print(f"   Open this on your phone to control RS!")
        print(f"   URL saved  : {TUNNEL_FILE}")

        return public_url

    except Exception as e:
        print(f"❌ Tunnel error: {e}")
        print("   Make sure RS Flask server is running first!")
        return None


# ============================================================
#  STOP TUNNEL
# ============================================================

def stop_tunnel():
    """Closes the internet tunnel"""
    global active_tunnel
    try:
        ngrok.kill()
        active_tunnel = None

        # Clear saved URL
        if os.path.exists(TUNNEL_FILE):
            os.remove(TUNNEL_FILE)

        print("✅ Tunnel closed")
    except Exception as e:
        print(f"❌ Error closing tunnel: {e}")


# ============================================================
#  GET CURRENT TUNNEL URL
# ============================================================

def get_tunnel_url():
    """
    Returns current tunnel URL.
    Returns None if tunnel is not running.
    """
    try:
        if os.path.exists(TUNNEL_FILE):
            with open(TUNNEL_FILE, "r") as f:
                url = f.read().strip()
            if url:
                return url
        return None
    except:
        return None


# ============================================================
#  CHECK IF TUNNEL IS ALIVE
# ============================================================

def is_tunnel_alive():
    """Checks if the tunnel is still active"""
    try:
        url = get_tunnel_url()
        if not url:
            return False
        r = requests.get(f"{url}/ping", timeout=5)
        return r.status_code == 200
    except:
        return False


# ============================================================
#  AUTO RESTART TUNNEL (keeps tunnel alive forever)
# ============================================================

def keep_tunnel_alive():
    """
    Runs in background — checks tunnel every 60 seconds.
    If tunnel dies, it restarts it automatically.
    This means your mobile URL never goes offline.
    """
    print("🔄 Tunnel watchdog started — will auto-restart if needed")

    while True:
        time.sleep(60)  # Check every 60 seconds

        if not is_tunnel_alive():
            print("⚠️  Tunnel died — restarting...")
            start_tunnel()
        else:
            pass  # Tunnel is fine, do nothing


def start_tunnel_with_watchdog():
    """
    Starts tunnel AND keeps it alive automatically.
    This is the main function to call.
    """
    # Start the tunnel
    url = start_tunnel()

    if url:
        # Start watchdog in background thread
        watchdog = threading.Thread(target=keep_tunnel_alive, daemon=True)
        watchdog.start()
        print("✅ Tunnel watchdog running — auto-restarts if disconnected")

    return url


# ============================================================
#  PRINT QR CODE FOR PHONE (easy scanning)
# ============================================================

def print_mobile_info():
    """Prints mobile access info clearly"""
    url = get_tunnel_url()
    if not url:
        print("❌ No tunnel running. Start tunnel first.")
        return

    mobile_url = f"{url}/mobile"

    print()
    print("=" * 55)
    print("  📱 RS MOBILE ACCESS")
    print("=" * 55)
    print(f"  Open this URL on your phone:")
    print(f"  {mobile_url}")
    print()
    print(f"  Works from ANYWHERE in the world!")
    print(f"  WiFi, mobile data — doesn't matter")
    print("=" * 55)
    print()


# ============================================================
#  MAIN — Run directly to test tunnel
# ============================================================

if __name__ == "__main__":
    print("=" * 50)
    print("  RS - Red Shirt  |  Tunnel Manager")
    print("=" * 50)
    print()
    print("What do you want to do?")
    print("  1 → Start tunnel (get mobile URL)")
    print("  2 → Stop tunnel")
    print("  3 → Check tunnel status")
    print("  4 → Show mobile access info")
    print()

    choice = input("Enter choice (1/2/3/4): ").strip()

    if choice == "1":
        url = start_tunnel_with_watchdog()
        if url:
            print_mobile_info()
            print("Press CTRL+C to stop tunnel...")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                stop_tunnel()

    elif choice == "2":
        stop_tunnel()

    elif choice == "3":
        if is_tunnel_alive():
            print(f"✅ Tunnel is alive: {get_tunnel_url()}")
        else:
            print("❌ Tunnel is not running")

    elif choice == "4":
        print_mobile_info()