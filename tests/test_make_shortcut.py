import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from make_shortcut import make_portable_shortcut  # noqa: E402


class PortableShortcutTests(unittest.TestCase):
    def test_replaces_unicode_relative_target(self):
        header = bytearray(76)
        struct.pack_into("<I", header, 0, 76)
        struct.pack_into("<I", header, 20, 0x88)
        old_target = r"..\old\Game.exe"
        template = bytes(header) + struct.pack("<H", len(old_target)) + old_target.encode("utf-16le") + b"\0" * 4
        new_target = r".\FamilyFeudin\FamilyFeudin.exe"

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "template.lnk"
            output = Path(directory) / "portable.lnk"
            source.write_bytes(template)
            make_portable_shortcut(source, output, new_target)

            result = output.read_bytes()
            self.assertEqual(struct.unpack_from("<I", result, 20)[0], 0x88)
            length = struct.unpack_from("<H", result, 76)[0]
            self.assertEqual(length, len(new_target))
            self.assertEqual(result[78:78 + length * 2].decode("utf-16le"), new_target)
            self.assertEqual(result[-4:], b"\0" * 4)


if __name__ == "__main__":
    unittest.main()
