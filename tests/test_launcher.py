import os
import queue
import sys
import threading
import unittest
import uuid
from unittest.mock import Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import launcher  # noqa: E402


class LauncherShutdownTests(unittest.TestCase):
    def setUp(self):
        self.app = launcher.Launcher.__new__(launcher.Launcher)
        self.app.root = Mock()
        self.app.single_instance = Mock()
        self.app.single_instance.consume_show_request.return_value = False
        self.app.messages = queue.Queue()
        self.app.stop_event = threading.Event()
        self.app.server_thread = Mock()
        self.app.server_thread.is_alive.return_value = True
        self.app.status = Mock()
        self.app.action_buttons = [Mock(), Mock()]
        self.app.ready = True
        self.app.start_failed = False
        self.app.closing = False

    def close_launcher(self):
        with patch.object(launcher.messagebox, "askyesno", return_value=True):
            self.app._close()

    def test_waits_for_delayed_server_shutdown_before_destroying_window(self):
        self.close_launcher()
        self.assertTrue(self.app.stop_event.is_set())
        self.app._poll()

        self.app.root.destroy.assert_not_called()
        self.app.root.after.assert_called_once_with(150, self.app._poll)
        callback = self.app.root.after.call_args.args[1]
        self.app.messages.put(("stopped", None))
        callback()

        self.app.single_instance.close.assert_called_once()
        self.app.root.destroy.assert_called_once()
        self.assertEqual(self.app.root.after.call_count, 1)

    def test_startup_finishing_during_shutdown_does_not_reenable_controls(self):
        self.close_launcher()
        self.app.messages.put(("ready", None))
        self.app._poll()

        self.assertFalse(self.app.ready)
        self.app.status.configure.assert_called_once_with(text="Stopping game server…")
        for button in self.app.action_buttons:
            button.configure.assert_called_once_with(state="disabled")
        self.app.root.after.assert_called_once_with(150, self.app._poll)


@unittest.skipUnless(os.name == "nt", "Windows named mutexes are platform-specific")
class SingleInstanceTests(unittest.TestCase):
    def test_second_launch_requests_first_window_to_front(self):
        test_user = "launcher-test-" + uuid.uuid4().hex
        with patch.dict(os.environ, {"USERNAME": test_user}):
            primary = launcher.SingleInstance()
            try:
                secondary = launcher.SingleInstance()
                try:
                    self.assertTrue(secondary.is_secondary)
                    self.assertTrue(primary.consume_show_request())
                finally:
                    secondary.close()
            finally:
                primary.close()


if __name__ == "__main__":
    unittest.main()
