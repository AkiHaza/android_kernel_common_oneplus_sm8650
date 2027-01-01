# SPDX-License-Identifier: GPL-2.0-only
"""Reject configurations that silently compile out required transport calls."""

import unittest

from ufs_host_probe import BRIDGE, SCM, verify_edges


class UfsHostProbeTest(unittest.TestCase):
    def setUp(self):
        self.needs = BRIDGE | SCM | {"qti_hwkm_init"}
        self.gives = {"crypto_qti_keyslot_program", "crypto_qti_keyslot_evict",
                      "crypto_qti_derive_raw_secret"}

    def test_wrapped_profile(self):
        verify_edges("crypto_qti", self.needs, self.gives)

    def test_missing_transport(self):
        for name in self.needs:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                verify_edges("crypto_qti", self.needs - {name}, self.gives)

    def test_missing_profile_operation(self):
        for name in self.gives:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                verify_edges("crypto_qti", self.needs, self.gives - {name})

    def test_missing_mailbox(self):
        with self.assertRaisesRegex(ValueError, "mbox_send_message"):
            verify_edges("tmecom_intf", {"mbox_free_channel"},
                         {"tmecom_process_request", "tme_hwkm_master_broadcast_transportkey"})

    def test_missing_hwkm_provider(self):
        with self.assertRaisesRegex(ValueError, "tme_hwkm_master_broadcast_transportkey"):
            verify_edges("hwkm", set(), {"qti_hwkm_init"})


if __name__ == "__main__":
    unittest.main()
