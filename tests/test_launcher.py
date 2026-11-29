import os
import sys
import unittest
import uuid
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import launcher  # noqa: E402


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
