"""Replace a Windows shell link's target with a package-relative executable path."""
import struct
import sys
from pathlib import Path


def _skip_string(data, offset, unicode):
    length = struct.unpack_from("<H", data, offset)[0]
    return offset + 2 + length * (2 if unicode else 1)


def make_portable_shortcut(template, output, relative_target):
    data = Path(template).read_bytes()
    flags = struct.unpack_from("<I", data, 20)[0]
    if not flags & 0x08:
        raise ValueError("The Windows shortcut has no relative-path field.")

    offset = 76
    if flags & 0x01:
        offset += 2 + struct.unpack_from("<H", data, offset)[0]
    if flags & 0x02:
        offset += struct.unpack_from("<I", data, offset)[0]
    unicode = bool(flags & 0x80)
    if flags & 0x04:
        offset = _skip_string(data, offset, unicode)

    target_offset = offset
    old_end = _skip_string(data, offset, unicode)
    encoded = relative_target.encode("utf-16le" if unicode else "latin1")
    replacement = data[:target_offset] + struct.pack("<H", len(relative_target)) + encoded + data[old_end:]
    Path(output).write_bytes(replacement)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: make_shortcut.py TEMPLATE OUTPUT RELATIVE_TARGET")
    make_portable_shortcut(sys.argv[1], sys.argv[2], sys.argv[3])
