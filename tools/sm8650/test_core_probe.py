# SPDX-License-Identifier: GPL-2.0-only

from pathlib import Path
import unittest

from core_abi import check_diff, check_table
from core_modules import check_protection
from core_probe import ADDITIONS, EXPECTED, SCK, compare_versions, ordered, versions


class CoreTest(unittest.TestCase):
    def test_dwarf_versions(self):
        record = "#SYMVER probe 0x012345ab\n"
        self.assertEqual(versions("cmd := clang\n" + record), {"probe": 0x12345ab})
        for text in (record * 2, record[:-2], record + "#SYMVER truncated", record.replace("ab", "zz")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                versions(text)

    def test_crc_and_markers(self):
        old = {"base": 1}
        name = "kernel/fork.o"
        added = EXPECTED[name]
        new = old | dict.fromkeys(added, 2)
        self.assertEqual(compare_versions(name, old, new, old), added)
        for trial, built in ((old, old), (dict.fromkeys(added, 2), old),
                             (new | {"base": 3}, old), (new, {"base": 4}),
                             (new | {"another": 5}, old)):
            with self.assertRaises(ValueError):
                compare_versions(name, old, trial, built)

    def test_trimmed_table(self):
        def row(name):
            return f"0x00000001\t{name}\tvmlinux\tEXPORT_SYMBOL_GPL\t\n"
        before = row("base")
        additions = "".join(map(row, sorted(ADDITIONS)))
        after = before + additions
        crcs = dict.fromkeys(ADDITIONS, 1)
        self.assertEqual(check_table(before, after, crcs), (1, 11))
        for trial in (after + row(SCK), additions, after + before,
                      before + additions.replace("vmlinux", "driver", 1),
                      before + additions.replace("_GPL", "", 1),
                      before + additions.replace("01\t", "02\t", 1),
                      after.replace("base", "other")):
            with self.assertRaises(ValueError):
                check_table(before, trial, crcs)

    def test_strict_diff(self):
        text = Path(__file__).with_name("core-abi.expected").read_text()
        check_diff(4, text)
        for code, report in ((0, text), (4, ""), (4, text.replace("7 function", "6 function")),
                             (4, text.replace("u64*", "u32*")), (4, text + "  changed offset\n")):
            with self.assertRaises(ValueError):
                check_diff(code, report)

    def test_symbol_protection(self):
        text = "SYMBOL_FLAGS(foo, 0x01);\nPROTECT_EXPORT(reserved);\n"
        check_protection(text, {"foo"}, {"foo"}, {"ours"})
        for profile, raw, exports in ((text, set(), set()), (text, {"foo"}, {"reserved"}),
                                      (text.replace("01", "03"), {"foo"}, set()),
                                      (text.splitlines()[0], {"foo"}, set())):
            with self.assertRaises(ValueError):
                check_protection(profile, raw, {"foo"}, exports)

    def test_order(self):
        ordered("start it then finish it", "it", "finish", "it")
        for seq in (("finish", "start"), ("it", "it", "it"), ("missing",)):
            with self.assertRaises(ValueError):
                ordered("start it then finish it", *seq)
