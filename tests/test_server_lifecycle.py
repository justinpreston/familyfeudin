import os
import socket
import sys
import threading
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402


class ServerLifecycle(unittest.TestCase):
    def test_server_starts_and_stops_cleanly(self):
        ready = threading.Event()
        stopped = threading.Event()
        stop_event = threading.Event()
        details = {}

        def on_ready(http_server):
            details["port"] = http_server.server_address[1]
            ready.set()

        def run():
            try:
                server.run_server(stop_event=stop_event, on_ready=on_ready, port=0)
            finally:
                stopped.set()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.assertTrue(ready.wait(5), "server did not become ready")

        with urllib.request.urlopen(
                f"http://127.0.0.1:{details['port']}/api/state?role=board", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b'"role": "board"', response.read())

        stop_event.set()
        thread.join(3)
        self.assertFalse(thread.is_alive(), "server did not stop promptly")
        self.assertTrue(stopped.is_set())

        with self.assertRaises((ConnectionError, OSError)):
            urllib.request.urlopen(f"http://127.0.0.1:{details['port']}/", timeout=1)

    def test_port_conflict_is_reported_to_caller(self):
        with socket.socket() as occupied:
            occupied.bind(("0.0.0.0", 0))
            port = occupied.getsockname()[1]
            with self.assertRaises(OSError):
                server.run_server(stop_event=threading.Event(), port=port)


if __name__ == "__main__":
    unittest.main()
