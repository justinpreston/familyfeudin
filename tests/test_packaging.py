"""Where the packaged apps keep their data, and when the Mac app reopens itself in Terminal."""
import io
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import server as S  # noqa: E402


class FakeTTY(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty


class DataDirTests(unittest.TestCase):
    def test_source_checkout_uses_repo_data_folder(self):
        self.assertEqual(S.data_dir(frozen=False, root="/repo"), pathlib.Path("/repo/data"))

    def test_windows_exe_uses_folder_next_to_exe(self):
        d = S.data_dir(frozen=True, platform="win32", executable="/games/FamilyFeudin/FamilyFeudin.exe")
        self.assertEqual(d, pathlib.Path("/games/FamilyFeudin/data").resolve())

    def test_mac_app_uses_application_support_not_the_bundle(self):
        d = S.data_dir(frozen=True, platform="darwin",
                       executable="/Applications/Family Feudin.app/Contents/MacOS/FamilyFeudin", home="/Users/sasha")
        self.assertEqual(d, pathlib.Path("/Users/sasha/Library/Application Support/Family Feudin"))
        self.assertNotIn(".app", str(d))


class MacRelaunchTests(unittest.TestCase):
    def test_double_clicked_mac_app_reopens_in_terminal(self):
        self.assertTrue(S.mac_terminal_relaunch_needed(True, "darwin", FakeTTY(False), ["FamilyFeudin"]))
        self.assertTrue(S.mac_terminal_relaunch_needed(True, "darwin", None, ["FamilyFeudin"]))

    def test_already_in_terminal_runs_directly(self):
        self.assertFalse(S.mac_terminal_relaunch_needed(True, "darwin", FakeTTY(True), ["FamilyFeudin"]))

    def test_opt_out_flag(self):
        self.assertFalse(S.mac_terminal_relaunch_needed(True, "darwin", FakeTTY(False), ["x", "--no-terminal"]))

    def test_never_relaunches_outside_the_mac_app(self):
        self.assertFalse(S.mac_terminal_relaunch_needed(False, "darwin", FakeTTY(False), ["server.py"]))
        self.assertFalse(S.mac_terminal_relaunch_needed(True, "win32", FakeTTY(False), ["x.exe"]))


if __name__ == "__main__":
    unittest.main()
