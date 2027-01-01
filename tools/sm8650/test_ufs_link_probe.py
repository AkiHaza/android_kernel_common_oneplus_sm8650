# SPDX-License-Identifier: GPL-2.0-only

from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ufs_link_probe import check_direct, declaration_types, kernel_types, linked_imports


class HostLinkTest(unittest.TestCase):
    def test_internal_trace_definitions(self):
        nm = "tp U\ntp D 0 4\ncb T 4 8\ncb U\nexternal U\nweak w\nvariable v\n__this_module U"
        self.assertEqual(linked_imports(nm), {"external", "weak", "variable"})

    def test_kcfi_metadata(self):
        ir = "declare !dbg !1 !kcfi_type !3 i32 @name()\n!3 = !{i32 -256}\n"
        self.assertEqual(declaration_types(ir), {"name": 0xffffff00})
        for malformed in (ir.splitlines()[0], ir + ir):
            with self.assertRaisesRegex(ValueError, "invalid declaration"):
                declaration_types(malformed)

    def test_direct_call(self):
        ir = "declare i64 @strlen(ptr)\n  %1 = tail call i64 @strlen(ptr %p)"
        check_direct(ir, "strlen")
        for extra in ("\n  store ptr @strlen, ptr %p", "\n  %2 = call i64 @f(ptr @strlen)"):
            with self.assertRaisesRegex(ValueError, "non-direct"):
                check_direct(ir + extra, "strlen")

    @patch("ufs_link_probe.run")
    def test_linked_virtual_address(self, readelf):
        image = bytearray(256)
        struct.pack_into("<6s10xHH", image, 0, b"\x7fELF\x02\x01", 3, 183)
        struct.pack_into("<Q", image, 40, 64)
        struct.pack_into("<HH", image, 58, 64, 2)
        struct.pack_into("<4Q", image, 136, 6, 0x80000000, 192, 64)
        struct.pack_into("<I", image, 204, 0x1234abcd)
        readelf.return_value = ("1: 80000010 12 FUNC GLOBAL DEFAULT 1 entry\n"
                                 "2: 80000030 8 OBJECT GLOBAL DEFAULT 1 data")
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "vmlinux"
            file.write_bytes(image)
            self.assertEqual(kernel_types(file, {"entry", "data"}), ({"entry": 0x1234abcd}, {"data"}))
            for bad in ("80000000", "80000040"):
                readelf.return_value = f"1: {bad} 12 FUNC GLOBAL DEFAULT 1 entry"
                with self.assertRaisesRegex(ValueError, "invalid code address"):
                    kernel_types(file, {"entry"})


if __name__ == "__main__":
    unittest.main()
