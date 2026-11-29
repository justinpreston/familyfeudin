#!/usr/bin/env python3
"""Desktop launcher (Windows and Mac) for the Family Feudin game server."""
import ctypes
import hashlib
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk


PORT = int(os.environ.get("FEUD_PORT", "8765"))
ROOT = Path(__file__).resolve().parent
BUNDLE = Path(getattr(sys, "_MEIPASS", ROOT))
IS_MAC = sys.platform == "darwin"


def log_dir(platform=sys.platform, environ=os.environ, home=None):
    home = Path(home or Path.home())
    if platform == "darwin":
        return home / "Library" / "Logs" / "Family Feudin"
    return Path(environ.get("LOCALAPPDATA", home)) / "SashasFamilyFeudin" / "logs"


LOG_DIR = log_dir()
UI_FONT = "Helvetica Neue" if IS_MAC else "Segoe UI"


def ui_font(size, *style):
    # Tk on the Mac draws points smaller than on Windows, so scale up to match.
    return (UI_FONT, round(size * 1.3) if IS_MAC else size) + style
LOG_FILE = LOG_DIR / "launcher.log"


def configure_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stream = LOG_FILE.open("a", encoding="utf-8", buffering=1)
    sys.stdout = stream
    sys.stderr = stream
    logging.basicConfig(filename=LOG_FILE, level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", force=True)
    return stream


class SingleInstance:
    ERROR_ALREADY_EXISTS = 183
    EVENT_MODIFY_STATE = 0x0002
    WAIT_OBJECT_0 = 0

    def __init__(self):
        self.is_secondary = False
        self._mutex = None
        self._event = None
        self._kernel32 = None
        if os.name != "nt":
            return

        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateEventW.restype = wintypes.HANDLE
        self._kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.OpenEventW.restype = wintypes.HANDLE
        self._kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        self._kernel32.SetEvent.restype = wintypes.BOOL
        self._kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._kernel32.WaitForSingleObject.restype = wintypes.DWORD
        self._kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        identity = os.environ.get("USERNAME", "user").casefold().encode("utf-8")
        suffix = hashlib.sha256(identity).hexdigest()[:12]
        prefix = "Local\\SashasFamilyFeudin-" + suffix
        self._event_name = prefix + "-show"
        self._mutex = self._kernel32.CreateMutexW(None, True, prefix + "-mutex")
        if not self._mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        if ctypes.get_last_error() == self.ERROR_ALREADY_EXISTS:
            self.is_secondary = True
            self._signal_existing_instance()
            self._kernel32.CloseHandle(self._mutex)
            self._mutex = None
            return

        self._event = self._kernel32.CreateEventW(None, False, False, self._event_name)
        if not self._event:
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def _signal_existing_instance(self):
        for _ in range(20):
            event = self._kernel32.OpenEventW(self.EVENT_MODIFY_STATE, False, self._event_name)
            if event:
                self._kernel32.SetEvent(event)
                self._kernel32.CloseHandle(event)
                return
            time.sleep(0.05)

    def consume_show_request(self):
        return bool(self._event and
                    self._kernel32.WaitForSingleObject(self._event, 0) == self.WAIT_OBJECT_0)

    def close(self):
        if self._kernel32 and self._event:
            self._kernel32.CloseHandle(self._event)
            self._event = None
        if self._kernel32 and self._mutex:
            self._kernel32.ReleaseMutex(self._mutex)
            self._kernel32.CloseHandle(self._mutex)
            self._mutex = None


class Launcher:
    def __init__(self, root, single_instance):
        self.root = root
        self.single_instance = single_instance
        self.messages = queue.Queue()
        self.stop_event = threading.Event()
        self.server_thread = None
        self.server_module = None
        self.ready = False
        self.start_failed = False
        self.closing = False
        self.log_stream = None
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        if IS_MAC:
            # Cmd+Q and the Dock's Quit ask before stopping, like the window's close button;
            # clicking the Dock icon brings the window back.
            self.root.createcommand("::tk::mac::Quit", self._close)
            self.root.createcommand("::tk::mac::ReopenApplication", self._show)
        self.root.after(100, self._poll)
        self._start_server()

    def _build_ui(self):
        self.root.title("Family Feudin")
        self.root.geometry("640x470" if IS_MAC else "570x420")
        self.root.minsize(*((580, 440) if IS_MAC else (510, 390)))
        self.root.configure(bg="#17121f")
        icon = BUNDLE / "public" / "icon.png"
        if icon.exists():
            self._icon = tk.PhotoImage(file=str(icon))
            self.root.iconphoto(True, self._icon)

        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background="#17121f", foreground="#f1edf6", font=ui_font(10))
        style.configure("TFrame", background="#17121f")
        style.configure("Title.TLabel", background="#17121f", foreground="#f2d57e",
                        font=ui_font(19, "bold"))
        style.configure("Subtitle.TLabel", background="#17121f", foreground="#ded9e8",
                        font=ui_font(10))
        style.configure("Status.TLabel", background="#17121f", font=ui_font(11, "bold"))
        style.configure("TButton", background="#362944", foreground="#f7f3ff",
                        bordercolor="#6c5a7a", focuscolor="#f2d57e", padding=(9, 7))
        style.map("TButton", background=[("disabled", "#28212f"), ("active", "#503865")],
                  foreground=[("disabled", "#a99eaf")])
        style.configure("Action.TButton", font=ui_font(10), padding=(10, 12))
        style.configure("TSeparator", background="#574e62")

        frame = ttk.Frame(self.root, padding=(28, 22))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="SASHA'S FAMILY IS FEUDING", style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Your game station is managed from here.", style="Subtitle.TLabel").pack(
            anchor="w", pady=(5, 16))

        self.status = ttk.Label(frame, text="Starting game server…", style="Status.TLabel")
        self.status.pack(anchor="w", pady=(0, 16))

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        for column in range(2):
            buttons.columnconfigure(column, weight=1, uniform="actions")
        self.actions = [
            ("Open TV board", lambda: self._open("/")),
            ("Phone setup & QR", lambda: self._open("/setup")),
            ("Open host controls", lambda: self._open("/host?pin=" + self._pin())),
            ("Edit questions", lambda: self._open("/editor?pin=" + self._pin())),
        ]
        self.action_buttons = []
        for index, (label, callback) in enumerate(self.actions):
            button = ttk.Button(buttons, text=label, command=callback, style="Action.TButton", state="disabled")
            button.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 8) if index % 2 == 0 else (8, 0),
                        pady=6)
            self.action_buttons.append(button)

        ttk.Separator(frame).pack(fill="x", pady=(16, 12))
        ttk.Label(frame, text="Leave this window open while playing. Your game saves after every action.",
                  style="Subtitle.TLabel", wraplength=500).pack(anchor="w")
        footer = ttk.Frame(frame)
        footer.pack(fill="x", pady=(18, 0))
        ttk.Button(footer, text="Open log folder", command=self._open_logs).pack(side="left")
        ttk.Button(footer, text="Quit", command=self._close).pack(side="right")

    def _start_server(self):
        self.server_thread = threading.Thread(target=self._serve, name="game-server", daemon=True)
        self.server_thread.start()

    def _serve(self):
        try:
            import server
            self.server_module = server
            server.run_server(stop_event=self.stop_event, on_ready=lambda _: self.messages.put(("ready", None)))
        except BaseException as error:
            logging.exception("The game server could not start or stopped unexpectedly.")
            self.messages.put(("error", error))
        finally:
            self.messages.put(("stopped", None))

    def _poll(self):
        try:
            while True:
                kind, value = self.messages.get_nowait()
                if kind == "ready" and not self.closing:
                    self.ready = True
                    self.status.configure(text=f"Game server running · port {PORT}", foreground="#247a3d")
                    for button in self.action_buttons:
                        button.configure(state="normal")
                elif kind == "error" and not self.closing:
                    self.start_failed = True
                    self.ready = False
                    for button in self.action_buttons:
                        button.configure(state="disabled")
                    self.status.configure(text="The game server could not start.", foreground="#a02a2a")
                    detail = str(value)
                    if isinstance(value, OSError) and getattr(value, "errno", None) in (48, 98, 10048):
                        detail = f"Port {PORT} is already in use. Another game may already be running."
                    messagebox.showerror("Could not start Family Feudin", f"{detail}\n\nDetails are in:\n{LOG_FILE}",
                                         parent=self.root)
                elif kind == "stopped" and not self.closing and not self.start_failed:
                    self.ready = False
                    for button in self.action_buttons:
                        button.configure(state="disabled")
                    self.status.configure(text="The game server stopped.", foreground="#a02a2a")
                    messagebox.showerror("Family Feudin stopped",
                                         f"The game server stopped unexpectedly.\n\nDetails are in:\n{LOG_FILE}",
                                         parent=self.root)
                elif kind == "stopped" and self.closing:
                    self._finish_close()
                    return
        except queue.Empty:
            pass

        if not self.closing and self.single_instance.consume_show_request():
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        self.root.after(150, self._poll)

    def _show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _pin(self):
        return self.server_module.HOST_PIN if self.server_module else ""

    def _open(self, path):
        if not self.ready:
            return
        try:
            opened = webbrowser.open(f"http://localhost:{PORT}{path}", new=2)
            if not opened:
                raise OSError("Could not open your default browser.")
        except Exception as error:
            logging.exception("Could not open browser page %s", path)
            messagebox.showerror("Could not open page", f"{error}\n\nDetails are in:\n{LOG_FILE}",
                                 parent=self.root)

    def _open_logs(self):
        try:
            if IS_MAC:
                subprocess.run(["open", str(LOG_DIR)], check=True, timeout=10)
            else:
                os.startfile(str(LOG_DIR))
        except (OSError, subprocess.SubprocessError) as error:
            messagebox.showerror("Could not open logs", str(error), parent=self.root)

    def _close(self):
        if self.closing:
            return
        if self.ready and not messagebox.askyesno(
                "Quit Family Feudin?",
                "This stops the game server. Progress is saved and will resume next time.",
                parent=self.root):
            return
        self.closing = True
        self.ready = False
        for button in self.action_buttons:
            button.configure(state="disabled")
        self.status.configure(text="Stopping game server…")
        self.stop_event.set()
        if not self.server_thread or not self.server_thread.is_alive():
            self._finish_close()

    def _finish_close(self):
        self.single_instance.close()
        self.root.destroy()


def main():
    try:
        log_stream = configure_logging()
        instance = SingleInstance()
    except Exception as error:
        logging.exception("Launcher initialization failed.")
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Family Feudin could not start", f"{error}\n\nDetails are in:\n{LOG_FILE}")
        root.destroy()
        return 1

    if instance.is_secondary:
        logging.info("Another launcher instance is already running; requested it to come forward.")
        return 0

    try:
        root = tk.Tk()
        app = Launcher(root, instance)
        app.log_stream = log_stream
        root.mainloop()
    except Exception as error:
        logging.exception("The desktop launcher stopped unexpectedly.")
        messagebox.showerror("Family Feudin stopped",
                             f"The launcher stopped unexpectedly.\n\n{error}\n\nDetails are in:\n{LOG_FILE}")
        instance.close()
        return 1
    finally:
        log_stream.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
