# SPDX-License-Identifier: GPL-2.0-only
import unittest
from unittest.mock import patch

from check_callbacks import call_words, compare

SAMPLE = """\
00000000 <trace>:
  0: b85fc110 ldur w16, [x8, #-0x4]
  4: 7299c931 movk w17, #0xce49
  8: 72a83911 movk w17, #0x41c8, lsl #16
  c: 6b11021f cmp w16, w17
 10: 54000040 b.eq 0x18 <trace+0x18>
 14: d4304500 brk #0x8228
 18: d63f0100 blr x8
"""


class CallbackTest(unittest.TestCase):
    def test_type_id(self):
        self.assertEqual(call_words(SAMPLE), [0x41c8ce49])

    def test_empty(self):
        with self.assertRaisesRegex(ValueError, "no guarded"):
            call_words("")

    def test_changed_register(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            call_words(SAMPLE.replace("blr x8", "blr x9"))

    def test_missing_check(self):
        with self.assertRaisesRegex(ValueError, "unsupported"):
            call_words(SAMPLE.replace("cmp w16, w17", "nop"))

    @patch("check_callbacks.run", return_value=SAMPLE)
    @patch("check_callbacks.callback_word", return_value=0x41c8ce48)
    def test_wrong_type(self, word, disasm):
        with self.assertRaisesRegex(ValueError, "0x41c8ce49 != 0x41c8ce48"):
            compare("tool", "caller", "trace", "module", ["callback"])

    @patch("check_callbacks.run", return_value=SAMPLE)
    def test_count(self, disasm):
        with self.assertRaisesRegex(ValueError, "changed number"):
            compare("tool", "caller", "trace", "module", ["first", "second"])


if __name__ == "__main__":
    unittest.main()
