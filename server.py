#!/usr/bin/env python3
"""Family Feudin' - local game server (Python 3 standard library only).

  /        Game board   (TV at the party)
  /host    Host controls (phone)
  /editor  Answer-key editor

Usage:
  python3 server.py            resume the saved game
  python3 server.py --reset    clear all team results (answer key is kept)
"""
import copy
import hmac
import html
import ipaddress
import json
import os
import pathlib
import random
import socket
import socketserver
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import engine as E

PORT = int(os.environ.get("FEUD_PORT", "8765"))
FROZEN = getattr(sys, "frozen", False)  # running as a packaged .exe (PyInstaller)
ROOT = pathlib.Path(__file__).resolve().parent
BUNDLE = pathlib.Path(getattr(sys, "_MEIPASS", ROOT))  # read-only files shipped inside the .exe
PUBLIC = BUNDLE / "public"


def data_dir(frozen=FROZEN, platform=sys.platform, executable=sys.executable, root=ROOT, home=None):
    """Where saved games, the PIN and the answer key live.

    Source checkout: ./data. Windows .exe: a data folder next to the .exe.
    Mac .app: ~/Library/Application Support/Family Feudin, because the inside of an .app
    must not be written to (it breaks the app's signature and can be read-only).
    """
    if not frozen:
        return pathlib.Path(root) / "data"
    if platform == "darwin":
        return pathlib.Path(home or pathlib.Path.home()) / "Library" / "Application Support" / "Family Feudin"
    return pathlib.Path(executable).resolve().parent / "data"


DATA = data_dir()
KEY_FILE = DATA / "answer_key.json"
EDITIONS = BUNDLE / "data" / "editions"  # ready-made answer keys, offered in the editor


def _exit(code):
    if FROZEN:  # double-clicked console window would vanish before the message could be read
        try:
            input("Press Enter to close this window...")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(code)


if FROZEN and not KEY_FILE.exists() and (BUNDLE / "data" / "answer_key.json").exists():
    DATA.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_bytes((BUNDLE / "data" / "answer_key.json").read_bytes())
STATE_FILE = DATA / "game_state.json"
PIN_FILE = DATA / "host_pin.txt"
BUZZ_FILE = DATA / "buzzers.json"
UNDO_LIMIT = 60
LONG_POLL_SECONDS = 6
LEARN_SECONDS = 30
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")

PAGES = {"/": "board.html", "/board": "board.html", "/host": "host.html", "/editor": "editor.html"}
LOCAL_ONLY_PAGES = {"/setup": "setup.html"}  # shows the PIN, so only the Mac itself may open it
STATIC = {"theme.css": "text/css; charset=utf-8", "skins.css": "text/css; charset=utf-8", "client.js": "application/javascript; charset=utf-8",
          "qrcode.js": "application/javascript; charset=utf-8", "theme.js": "application/javascript; charset=utf-8",
          "icon.png": "image/png"}
STATIC.update({f"sounds/{clip.name}": "audio/wav" for clip in (PUBLIC / "sounds").glob("*.wav")})

COND = threading.Condition()
BOOT_ID = "%x" % random.getrandbits(48)


PIN_DIGITS = 6
PIN_LOCK = threading.Lock()  # guards the counters below (requests run on many threads)
PIN_FAILS = {}  # ip -> [wrong count, locked-until time]
PIN_MAX_FAILS = 8
PIN_LOCK_SECONDS = 60
# One limit for the whole network, so guessing from many devices doesn't help: after
# GLOBAL_MAX_FAILS wrong PINs inside GLOBAL_WINDOW seconds, only devices that already
# entered the right PIN (the host phone) get in until the window clears.
GLOBAL_FAILS = []  # times of recent wrong PINs from any device
GLOBAL_MAX_FAILS = 30
GLOBAL_WINDOW = 600
TRUSTED_IPS = set()  # devices that have given the right PIN since the game started


def host_allowed(host_header):
    """Block DNS rebinding: only answer requests addressed to this Mac by IP, localhost or its .local name.
    A website can't point its own domain at us and read the replies, because its Host header won't match."""
    host = (host_header or "").strip().lower()
    if not host:
        return False
    if host.startswith("["):  # [::1]:8765
        name = host[1:host.find("]")] if "]" in host else ""
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if name in ("localhost",) or name.endswith(".local"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def now_ms():
    return int(time.time() * 1000)


# ------------------------------------------------------------- persistence
def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(path))


def load_key():
    try:
        return E.normalize_key(json.loads(KEY_FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        print("!! data/answer_key.json is missing.")
    except (ValueError, E.GameError) as e:
        print("!! data/answer_key.json has a problem: %s" % e)
    print("!! Restore it from the ZIP (or a JSON export from the editor) and restart.")
    _exit(1)


def _pause_after_restart(st, saved_at):
    """A clock that was running when the server stopped comes back paused with the time it had left
    at the last save (wall-clock downtime must not count)."""
    try:
        q = st.get("run") and st["run"].get("q")
        if q and q.get("phase") == "live" and q.get("deadline") is not None:
            if isinstance(saved_at, (int, float)):
                q["remaining"] = max(0, q["deadline"] - saved_at)
            # (no savedAt in an old file: keep the time the clock started with)
            q["phase"], q["deadline"] = "paused", None
    except (AttributeError, TypeError, KeyError):
        pass


def load_game(reset):
    if not reset and STATE_FILE.exists():
        try:
            saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            st = saved["state"]
            assert isinstance(st["results"], dict) and "phase" in st
            _pause_after_restart(st, saved.get("savedAt"))
            return st, saved.get("undo", [])[-UNDO_LIMIT:], int(saved.get("version", 0)), True
        except (ValueError, KeyError, AssertionError, TypeError) as e:
            print("Saved game couldn't be read (%s) - starting fresh." % e)
    return E.new_state(), [], 0, False


def load_pin():
    try:
        pin = PIN_FILE.read_text(encoding="utf-8").strip()
        if pin.isdigit() and len(pin) == PIN_DIGITS:
            return pin
    except OSError:
        pass
    pin = "%0*d" % (PIN_DIGITS, random.SystemRandom().randint(0, 10 ** PIN_DIGITS - 1))
    PIN_FILE.parent.mkdir(parents=True, exist_ok=True)
    PIN_FILE.write_text(pin + "\n", encoding="utf-8")
    return pin


def load_buzzers():
    cfg = {"enabled": False, "left": None, "right": None}
    try:
        saved = json.loads(BUZZ_FILE.read_text(encoding="utf-8"))
        for side in ("left", "right"):
            b = saved.get(side)
            if isinstance(b, dict) and isinstance(b.get("id"), str):
                cfg[side] = {"id": b["id"][:80], "label": str(b.get("label", b["id"]))[:80]}
        cfg["enabled"] = bool(saved.get("enabled", False))
    except (OSError, ValueError, AttributeError):
        pass
    return cfg


KEY = load_key()
STATE, UNDO, VERSION, RESUMED = load_game("--reset" in sys.argv)
HOST_PIN = load_pin()
BUZZ = load_buzzers()
LEARN = {"side": None, "until": 0}
HOST_SEEN = {"at": 0.0}  # last time a phone (host page) checked in - shown on the setup page
PING = {"id": 0, "side": None, "team": None, "result": None}


def save_game():
    write_json(STATE_FILE, {"version": VERSION, "savedAt": now_ms(), "state": STATE, "undo": UNDO})


def bump():
    """Caller holds COND: record a change, save it, wake every screen."""
    global VERSION
    VERSION += 1
    try:
        save_game()
    except OSError as e:
        print("Warning: could not save game:", e)
    COND.notify_all()


if "--reset" in sys.argv:
    save_game()


def edition_name(key):
    return key["edition"]["title"] + " Family Feud"


def render_page(name):
    """A page with the live edition's name and skin filled in, so it paints right the first time."""
    page = (PUBLIC / name).read_text(encoding="utf-8")
    for token, value in KEY["edition"].items():
        page = page.replace("{{%s}}" % token, html.escape(value))
    return page.encode("utf-8")


def saved_editions():
    """Every ready-made answer key in data/editions (a broken file is skipped, not fatal)."""
    out = []
    for f in sorted(EDITIONS.glob("*.json")):
        try:
            key = E.normalize_key(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError, E.GameError) as e:
            print("Skipping edition %s: %s" % (f.name, e))
            continue
        out.append({"id": f.stem, "name": edition_name(key), "key": key})
    return out


def view(role):
    n = now_ms()
    v = E.host_view(STATE, KEY, n) if role == "host" else E.board_view(STATE, KEY, n)
    v["boot"], v["version"], v["role"] = BOOT_ID, VERSION, role
    if role == "host":
        v["canUndo"] = bool(UNDO)
        learning = LEARN["side"] if time.time() < LEARN["until"] else None
        v["buzzers"] = {"enabled": BUZZ["enabled"], "left": BUZZ["left"], "right": BUZZ["right"],
                        "learning": learning,
                        "learnLeft": max(0, int(LEARN["until"] - time.time())) if learning else 0, "ping": PING}
    else:
        v["buzzers"] = {"enabled": BUZZ["enabled"], "left": BUZZ["left"], "right": BUZZ["right"],
                        "learning": LEARN["side"] if time.time() < LEARN["until"] else None,
                        "learnLeft": max(0, int(LEARN["until"] - time.time())), "ping": PING}
    return v


def ticker(stop_event=None):
    """Ends a question the moment its clock hits zero, even if nobody taps anything."""
    last_save = 0.0
    while True:
        if stop_event is None:
            time.sleep(0.15)
        elif stop_event.wait(0.15):
            break
        with COND:
            if E.tick(STATE, now_ms()):
                bump()
            else:
                run = STATE.get("run")
                if run and run["q"]["phase"] == "live" and time.time() - last_save >= 2:
                    # keep the saved clock fresh so a crash/restart loses at most ~2 s
                    try:
                        save_game()
                    except OSError:
                        pass
                    last_save = time.time()


def set_ping(side, result):
    PING.update({"id": PING["id"] + 1, "side": side, "team": None, "result": result})


def handle_buzz(inp):
    """A physical buzzer was pressed. In station mode presses are only used for setup/testing."""
    if not isinstance(inp, dict) or not isinstance(inp.get("id"), str):
        return "bad"
    bid, label = inp["id"][:80], str(inp.get("label") or inp["id"])[:80]
    if LEARN["side"] and time.time() < LEARN["until"]:
        side = LEARN["side"]
        other = BUZZ["right" if side == "left" else "left"]
        if other and other["id"] == bid:
            set_ping(side, "duplicate")
        else:
            BUZZ[side] = {"id": bid, "label": label}
            write_json(BUZZ_FILE, BUZZ)
            LEARN.update({"side": None, "until": 0})
            set_ping(side, "learned")
        bump()
        return PING["result"]
    side = "left" if BUZZ["left"] and BUZZ["left"]["id"] == bid else \
           "right" if BUZZ["right"] and BUZZ["right"]["id"] == bid else None
    if not side or not BUZZ["enabled"]:
        return "ignored"
    set_ping(side, "test")
    bump()
    return "test"


# ------------------------------------------------------------------ server
class Handler(BaseHTTPRequestHandler):
    server_version = "SashasFeud/3.0"

    def pin_ok(self, given):
        """Check a PIN. Sends the 403/429 reply itself and returns False when it isn't accepted.
        Eight wrong PINs from one address lock that address out for a minute, and too many wrong
        PINs across the whole network lock out every device that hasn't unlocked yet (this Mac is exempt)."""
        ip = self.client_address[0]
        right = hmac.compare_digest(str(given or "").strip().encode(), HOST_PIN.encode())
        if ip in LOOPBACK:
            if right:
                return True
            self.send_json(403, {"error": "bad_pin"})
            return False
        t = time.time()
        with PIN_LOCK:
            fails = PIN_FAILS.setdefault(ip, [0, 0.0])
            GLOBAL_FAILS[:] = [x for x in GLOBAL_FAILS if x > t - GLOBAL_WINDOW]
            wait = 0
            if fails[1] > t:
                wait = fails[1] - t
            elif len(GLOBAL_FAILS) >= GLOBAL_MAX_FAILS and ip not in TRUSTED_IPS:
                wait = GLOBAL_FAILS[0] + GLOBAL_WINDOW - t
            if not wait and right:
                PIN_FAILS.pop(ip, None)
                TRUSTED_IPS.add(ip)
                return True
            if not wait:
                if fails[1]:  # lock expired: start counting again
                    fails[0], fails[1] = 0, 0.0
                fails[0] += 1
                GLOBAL_FAILS.append(t)
                if fails[0] >= PIN_MAX_FAILS:
                    fails[1] = t + PIN_LOCK_SECONDS
                    fails[0] = 0
        if wait:
            self.send_json(429, {"error": "locked", "message": "Too many wrong PINs. Wait %d seconds and try again."
                                                              % (int(wait) + 1)})
        else:
            self.send_json(403, {"error": "bad_pin"})
        return False

    def request_allowed(self, post=False):
        """Refuse requests aimed at us through someone else's domain, and POSTs sent by other websites."""
        if not host_allowed(self.headers.get("Host")):
            self.send_body(421, b"Unknown host. Open the game by the Mac's address.", "text/plain")
            return False
        if post:
            # Our own pages send Origin equal to the address they were opened at. Anything else is another site.
            origin = self.headers.get("Origin")
            if origin is not None and urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower():
                self.send_json(403, {"error": "bad_origin"})
                return False
        return True

    def log_message(self, *a):
        pass

    def send_body(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_body(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def read_json(self):
        n = int(self.headers.get("Content-Length", "0"))
        if n < 0 or n > 512 * 1024:
            raise ValueError("too large")
        msg = json.loads(self.rfile.read(n).decode("utf-8"))
        if not isinstance(msg, dict):
            raise ValueError("bad body")
        return msg

    def do_GET(self):
        if not self.request_allowed():
            return
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/state":
            role = "host" if qs.get("role") == "host" else "board"
            if role == "host" and not self.pin_ok(qs.get("pin")):
                return
            if role == "host" and self.client_address[0] not in LOOPBACK:
                HOST_SEEN["at"] = time.time()
            try:
                since = int(qs.get("v", "-1"))
            except ValueError:
                since = -1
            deadline = time.time() + LONG_POLL_SECONDS
            with COND:
                while qs.get("boot") == BOOT_ID and VERSION == since:
                    left = deadline - time.time()
                    if left <= 0:
                        break
                    COND.wait(left)
                v = view(role)
            return self.send_json(200, v)
        if u.path == "/api/key":
            if not self.pin_ok(qs.get("pin")):
                return
            with COND:
                return self.send_json(200, {"key": KEY, "played": list(STATE["results"].keys()),
                                            "maxAnswers": E.MAX_ANSWERS, "maxQuestions": E.MAX_QUESTIONS})
        if u.path == "/api/editions":
            if not self.pin_ok(qs.get("pin")):
                return
            return self.send_json(200, {"editions": saved_editions()})
        if u.path == "/api/connect":
            if self.client_address[0] not in LOOPBACK:
                return self.send_json(403, {"error": "Open this on the Mac running the game"})
            return self.send_json(200, connect_info())
        if u.path in LOCAL_ONLY_PAGES:
            if self.client_address[0] not in LOOPBACK:
                return self.send_body(403, b"The setup page only opens on the Mac running the game.", "text/plain")
            return self.send_body(200, render_page(LOCAL_ONLY_PAGES[u.path]), "text/html; charset=utf-8")
        if u.path.startswith("/static/"):
            name = u.path[len("/static/"):]
            if name in STATIC:
                return self.send_body(200, (PUBLIC / name).read_bytes(), STATIC[name])
        name = PAGES.get(u.path)
        if not name:
            return self.send_body(404, b"Not found", "text/plain")
        self.send_body(200, render_page(name), "text/html; charset=utf-8")

    def do_POST(self):
        global KEY, STATE
        if not self.request_allowed(post=True):
            return
        path = urlparse(self.path).path
        try:
            msg = self.read_json()
        except (ValueError, UnicodeDecodeError):
            return self.send_json(400, {"error": "Bad request"})

        if path == "/api/buzz":
            if self.client_address[0] not in LOOPBACK and not self.pin_ok(msg.get("pin")):
                return
            with COND:
                return self.send_json(200, {"result": handle_buzz(msg.get("input"))})

        if not self.pin_ok(msg.get("pin")):
            return

        if path == "/api/buzzers":
            with COND:
                side = msg.get("learn")
                if side in ("left", "right"):
                    LEARN.update({"side": side, "until": time.time() + LEARN_SECONDS})
                elif "learn" in msg:
                    LEARN.update({"side": None, "until": 0})
                if msg.get("clear") in ("left", "right"):
                    BUZZ[msg["clear"]] = None
                if "enabled" in msg:
                    BUZZ["enabled"] = bool(msg["enabled"])
                write_json(BUZZ_FILE, BUZZ)
                bump()
                return self.send_json(200, {"ok": True})

        if path == "/api/key":
            try:
                new_key = E.normalize_key(msg.get("key"))
            except E.GameError as e:
                return self.send_json(400, {"error": str(e)})
            with COND:
                write_json(KEY_FILE, new_key)
                KEY = new_key
                bump()
            return self.send_json(200, {"ok": True, "key": KEY})

        if path != "/api/action":
            return self.send_json(404, {"error": "Not found"})
        action = msg.get("action")
        with COND:
            # Each action names the version the host was looking at, so a double
            # tap (or a second phone on an old screen) is refused, not applied twice.
            if msg.get("v") != VERSION:
                return self.send_json(409, {"error": "Screen was out of date - refreshed. Tap again if needed.",
                                            "state": view("host")})
            if action == "undo":
                if not UNDO:
                    return self.send_json(409, {"error": "Nothing to undo", "state": view("host")})
                fid = STATE["flash"]["id"]
                restored = UNDO.pop()
                q = restored.get("run") and restored["run"].get("q")
                if q and q.get("phase") == "live" and q.get("deadline") is not None:
                    # Undoing into a running clock: give back the time that was left then, paused.
                    q["remaining"] = max(0, q.get("remainingAtSave", q["remaining"]))
                    q["phase"], q["deadline"] = "paused", None
                STATE = restored
                STATE["flash"] = {"id": fid + 1, "kind": "undo", "n": 0}
            else:
                n = now_ms()
                trial = copy.deepcopy(STATE)
                try:
                    E.apply(trial, KEY, action, msg.get("payload"), n)
                except E.GameError as e:
                    if E.tick(STATE, n):  # the clock ran out while the host was tapping
                        bump()
                    return self.send_json(409, {"error": str(e), "state": view("host")})
                before = copy.deepcopy(STATE)
                bq = before.get("run") and before["run"].get("q")
                if bq and bq.get("phase") == "live":
                    bq["remainingAtSave"] = max(0, bq["deadline"] - n)
                UNDO.append(before)
                del UNDO[:-UNDO_LIMIT]
                STATE = trial
                if action in ("finish_team", "new_game", "reset_team"):
                    del UNDO[:]  # these can't be stepped back
            bump()
            return self.send_json(200, {"ok": True, "state": view("host")})


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 80))  # picks the LAN interface; sends nothing
        addr = s.getsockname()[0]
        s.close()
        if not addr.startswith("127."):
            return addr
    except OSError:
        pass
    if sys.platform != "darwin":
        return None
    for iface in ("en0", "en1", "en2"):
        try:
            out = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True,
                                 text=True, timeout=2).stdout.strip()
            if out:
                return out
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def bonjour_name():
    """The Mac's stable network name (e.g. sashas-mac.local), which iPhones can open by name."""
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=2).stdout.strip()
        if out:
            return out + ".local"
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def connect_info():
    ip, name = local_ip(), bonjour_name()
    links = []
    if ip:
        links.append({"kind": "ip", "label": "Wi-Fi address", "url": "http://%s:%d/host?pin=%s" % (ip, PORT, HOST_PIN)})
    if name:
        links.append({"kind": "name", "label": "Mac name (stays the same if the Wi-Fi address changes)",
                      "url": "http://%s:%d/host?pin=%s" % (name, PORT, HOST_PIN)})
    return {"pin": HOST_PIN, "links": links, "port": PORT,
            "teams": len(KEY["teams"]), "played": len(STATE["results"]),
            "phoneSecondsAgo": int(time.time() - HOST_SEEN["at"]) if HOST_SEEN["at"] else None}


class QuietServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer.server_bind looks up the machine's full DNS name, which can stall for
        # several seconds on a Mac. Nothing here uses that name, so skip the lookup.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = host, port

    def handle_error(self, request, client_address):
        # A browser dropping a long-poll is normal: stay quiet. Anything else still prints.
        if isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            return
        super().handle_error(request, client_address)


def run_server(stop_event=None, on_ready=None, port=None):
    stop_event = stop_event or threading.Event()
    server = QuietServer(("0.0.0.0", PORT if port is None else port), Handler)
    server.daemon_threads = True
    server.timeout = 0.25
    threading.Thread(target=ticker, args=(stop_event,), daemon=True).start()
    try:
        if on_ready:
            on_ready(server)
        while not stop_event.is_set():
            server.handle_request()
    finally:
        stop_event.set()
        with COND:
            COND.notify_all()
        server.server_close()


def main():
    ip = local_ip() or "YOUR-MAC-IP"
    bar = "=" * 66
    done = len(STATE["results"])
    print("\n" + bar)
    print("   %s  -  Party Station" % edition_name(KEY).upper())
    print(bar)
    print("\n   GAME BOARD (TV):        http://localhost:%d" % PORT)
    print("   CONNECT YOUR PHONE:     http://localhost:%d/setup   (scan the QR code)" % PORT)
    print("   HOST CONTROLS (phone):  http://%s:%d/host?pin=%s" % (ip, PORT, HOST_PIN))
    if bonjour_name():
        print("                    or:   http://%s:%d/host?pin=%s" % (bonjour_name(), PORT, HOST_PIN))
    print("   ANSWER-KEY EDITOR:      http://localhost:%d/editor?pin=%s" % (PORT, HOST_PIN))
    print("\n   HOST PIN: %s   (keep it private)" % HOST_PIN)
    print("   Teams: %d  |  Survey size: %d  |  %ds per question  |  %d strikes" % (
        len(KEY["teams"]), KEY["surveySize"], KEY["seconds"], KEY["strikes"]))
    print("   %s" % ("Resumed: %d team(s) already played" % done if RESUMED else "New game: no teams have played yet"))
    print("   Results are saved after every tap and survive a restart.")
    if FROZEN:
        print("   Saved in: %s" % DATA)
    print("\n   Leave this window open. Control+C to stop.\n" + bar + "\n", flush=True)
    if FROZEN and "--no-browser" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, ["http://localhost:%d/setup" % PORT]).start()
    try:
        run_server()
    except OSError as e:
        print("\nCan't start on port %d (%s). Is the game already running in another window?\n" % (PORT, e))
        _exit(1)
    except KeyboardInterrupt:
        print("\nStopped. Results saved.")


if __name__ == "__main__":
    main()
