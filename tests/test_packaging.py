"""Where the packaged Windows and Mac apps keep their data and logs."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import server as S  # noqa: E402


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


class LauncherLogDirTests(unittest.TestCase):
    def test_mac_logs_go_to_library_logs(self):
        import launcher
        self.assertEqual(launcher.log_dir("darwin", {}, home="/Users/sasha"),
                         pathlib.Path("/Users/sasha/Library/Logs/Family Feudin"))

    def test_windows_logs_go_to_local_app_data(self):
        import launcher
        self.assertEqual(launcher.log_dir("win32", {"LOCALAPPDATA": "/appdata"}),
                         pathlib.Path("/appdata/SashasFamilyFeudin/logs"))


class FastBindTests(unittest.TestCase):
    def test_bind_skips_dns_name_lookup(self):
        from unittest.mock import patch
        with patch("socket.getfqdn", side_effect=AssertionError("DNS lookup")):
            srv = S.QuietServer(("127.0.0.1", 0), S.Handler)
        try:
            self.assertEqual(srv.server_port, srv.server_address[1])
        finally:
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
