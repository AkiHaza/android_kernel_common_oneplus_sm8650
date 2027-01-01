# SPDX-License-Identifier: GPL-2.0-only

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pjd110_boot import (SECTIONS, check_crc, check_notes, check_partitions, identity, loader_inputs,
                         note_hash, requests, sections)


class BootBaseline(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_complete_stream(self):
        stream = "".join("# " + name + "\n" for name in SECTIONS)
        self.assertEqual(list(sections(stream)), list(SECTIONS))
        for bad in (stream[:-6], stream + "other\n", "# modules\n" + stream, stream.replace("# notes", "# x")):
            with self.assertRaises(ValueError):
                sections(bad)

    def test_script_filters(self):
        vendor = ["abc.ko", "qca_cld3_kiwi_v2.ko", "abc.ko", "abc_extra.ko", "other_mod.ko"]
        self.assertEqual(requests(vendor, ["other-mod", "qca_cld3_kiwi"]),
                         ["abc.ko", "qca_cld3_kiwi_v2.ko", "abc_extra.ko"])
        system = ["kernel/net/can-raw.ko", "net/can_raw.ko", "kernel/mm/zsmalloc.ko", "mii.ko"]
        self.assertEqual(requests(system, ["can-raw", "zsmalloc"], system=True), ["mii.ko"])
        with self.assertRaises(ValueError):
            requests(vendor, [".*"])

    @patch("pjd110_boot.run", return_value="Build ID: 591bfda412bc0c4a01018320ed1e1006aaee27c9")
    def test_known_modules_only(self, run):
        module = {"sched-walt.ko": Path("sched-walt.ko")}
        digest = note_hash("591bfda412bc0c4a01018320ed1e1006aaee27c9")
        stream = {"modules": ["sched_walt Live", "unrelated Live"],
                  "drivers": ["sched_walt 0 0"],
                  "notes": [digest + " /sys/module/sched_walt/notes/.note.gnu.build-id"]}
        self.assertEqual(check_notes(stream, module), {"sched-walt.ko": (0, 0)})
        for bad in ({"notes": []}, {"notes": [stream["notes"][0].replace(digest, "0"*64)]},
                    {"drivers": []}, {"modules": ["sched_walt Loading"]},
                    {"modules": ["sched_walt Live"] * 2}):
            with self.assertRaises(ValueError):
                check_notes(stream | bad, module)

    def test_layout_and_other_imports(self):
        records = {"a.ko": ({"module_layout": 1, "same": 2, "changed": 3, "vendor": 1}, {}, "")}
        path = self.tmp / "Module.symvers"
        path.write_text("0x4 module_layout vmlinux\n0x2 same vmlinux\n0x4 changed vmlinux\n0x2 vendor driver\n")
        self.assertEqual(check_crc(records, path), {"a.ko": 1})
        for contents in ("0x1 module_layout vmlinux\n", "0x1 module_layout driver\n", ""):
            path.write_text(contents)
            with self.assertRaises(ValueError):
                check_crc(records, path)

    def test_namespace_and_loader(self):
        with self.assertRaisesRegex(ValueError, "links"):
            loader_inputs(["/vendor/lib/modules"], self.tmp, self.tmp, self.tmp)
        with self.assertRaisesRegex(ValueError, "branch"):
            identity({"identity": ["ro.vendor.qti.load_dlkm.service=native"]}, self.tmp)

    def test_partition_scope(self):
        names = ["boot", "init_boot", "vendor_boot", "dtbo", "system_dlkm", "vendor_dlkm"]
        reference = "1" * 64
        lines = [f"{n} 3 {reference}" for n in names]
        for name in names:
            (self.tmp / f"{name}.img").write_bytes(b"abc")
        (self.tmp / "pjd110-inputs.sha256").write_text("".join(f"{reference}  {n}.img\n" for n in names))
        with patch("pjd110_boot.DOCS", self.tmp):
            check_partitions(lines, self.tmp)
            check_partitions([s.replace(reference, "2"*64) if s.startswith("init_boot ") else s for s in lines],
                             self.tmp)
            for bad in (lines[:-1], lines + lines[:1], [lines[0].replace(" 3 ", " 4 ")] + lines[1:],
                        [lines[0].replace(reference, "2"*64)] + lines[1:]):
                with self.assertRaises(ValueError):
                    check_partitions(bad, self.tmp)


    def test_system_targets(self):
        from pjd110_system import targets
        self.assertEqual(targets(["gzvm.ko", "diag.ko"]), ["gzvm.ko", "tipc_diag.ko"])
        for bad in ([], ["diag.ko", "tipc_diag.ko"], ["diag.ko", "zram.ko"], ["diag.ko"] * 2):
            with self.assertRaises(ValueError):
                targets(bad)

    def test_system_dependencies(self):
        from pjd110_system import check_graph
        roots = ["hci_uart.ko", "mac802154.ko"]
        deps = {"mac802154.ko": {"crc-ccitt.ko"}, "hci_uart.ko": {"pwrseq-core.ko"},
                "crc-ccitt.ko": set(), "pwrseq-core.ko": set()}
        check_graph(roots, deps, deps)
        for override in ({"mac802154.ko": set()}, {"hci_uart.ko": {"other.ko"}},
                         {"crc-ccitt.ko": {"mac802154.ko"}}, {"extra.ko": set()}):
            with self.assertRaises(ValueError):
                check_graph(roots, deps | override, deps | override)

    def test_ambiguous_names(self):
        from pjd110_system import TARGET, check_union
        dest = self.tmp / "lib/modules" / TARGET
        dest.mkdir(parents=True)
        (dest / "modules.dep").write_text("kernel/net/tipc/tipc_diag.ko:\n")
        previous = self.tmp / "device.dep"
        previous.write_text("extra/tipc-diag.ko:\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check_union(self.tmp, None, {}, previous, self.tmp)


    def test_external_provider_selection(self):
        from pjd110_boot import external_edges
        records = {"first": ({"early_export": 11, "other": 12, "core": 10}, {}, ""),
                   "early": ({}, {"early_export": 11}, ""),
                   "vendor": ({}, {"other": 12}, ""),
                   "excluded": ({}, {"other": 12}, "")}
        dep = {"first": {"vendor"}, "vendor": set()}
        self.assertEqual(external_edges(records, {"early"}, ["first", "vendor"], [], dep),
                         {("first", "early"): {"early_export"}})
        for extra in (["excluded"], []):
            with self.assertRaises(ValueError):
                external_edges(records, {"early"}, ["first", "vendor"], extra, dep | {"first": set()})
