# SPDX-License-Identifier: GPL-2.0-only

from pathlib import Path
import stat
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pjd110_dt import props
from pjd110_images import mount_rules, ramdisk
from pjd110_inventory import closure, copies, dependencies, inspect


def entry(name, data=b"", mode=stat.S_IFREG):
    name = name.encode() + b"\0"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0]
    header = b"070701" + "".join(f"{n:08x}" for n in fields).encode() + name
    return header + bytes(-len(header) % 4) + data + bytes(-len(data) % 4)


class StockTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_newc(self):
        dest = self.tmp / "out"
        ramdisk(entry("lib/modules/a.ko", b"abc") + entry("TRAILER!!!"), dest)
        self.assertEqual((dest / "a.ko").read_bytes(), b"abc")

    def test_reject_unsafe_or_incomplete_archive(self):
        good = entry("lib/modules/a.ko")
        for i, data in enumerate((entry("../x"), entry("/tmp/y"), good * 2,
                                  entry("lib/modules/b.ko", b"x", stat.S_IFLNK),
                                  entry("lib/modules/c.ko", b"abcd")[:-2])):
            with self.subTest(i=i), self.assertRaises((ValueError, FileExistsError)):
                ramdisk(data + (entry("TRAILER!!!") if i != 4 else b""), self.tmp / str(i))

    def test_dependency_closure(self):
        path = self.tmp / "modules.dep"
        path.write_text("extra/a.ko: extra/b.ko\nextra/b.ko: extra/c.ko\nextra/c.ko:\n")
        graph = dependencies(path)
        self.assertEqual(closure(["a.ko"], graph), {"a.ko", "b.ko", "c.ko"})
        del graph["c.ko"]
        with self.assertRaisesRegex(ValueError, "missing"):
            closure(["a.ko"], graph)

    def test_copy_mismatch(self):
        x, y = self.tmp / "x", self.tmp / "y"
        x.write_bytes(b"abc")
        y.write_bytes(b"abd")
        with self.assertRaisesRegex(ValueError, "copies differ"):
            copies({"m": x}, {"m": y})

    @patch("pjd110_inventory.run")
    def test_gpl_only_provider(self, run):
        run.side_effect = ["0x12 module_layout", "1 __ksymtab_gpl PROGBITS",
                           "0x23 devm_reboot_mode_register", "6.1 SMP modversions"]
        name, (_, exports, version) = inspect(Path("reboot-mode.ko"))
        self.assertEqual((name, exports, version), ("reboot-mode.ko", {"devm_reboot_mode_register": 35}, "6.1"))

    def test_fdt_length(self):
        bad = struct.pack(">10I", 0xd00dfeed, 40, 40, 40, 0, 0, 0, 0, 0, 4)
        with self.assertRaisesRegex(ValueError, "header"):
            props(bad)

    def test_mount_policy(self):
        path = self.tmp / "fstab"
        text = "".join(f"{n} /{n} erofs ro slotselect,avb=vbmeta,logical,first_stage_mount\n"
                       for n in ("vendor_dlkm", "system_dlkm"))
        text += ("userdata /data f2fs inlinecrypt "
                 "fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0,"
                 "metadata_encryption=aes-256-xts:wrappedkey_v0,sysfs_path=/sys/devices/platform/soc/1d84000.ufshc\n")
        path.write_text(text)
        mount_rules(path)
        for token in ("avb=vbmeta", "first_stage_mount", "wrappedkey_v0", "inlinecrypt", "1d84000"):
            path.write_text(text.replace(token, "missing", 1))
            with self.assertRaises(ValueError):
                mount_rules(path)
