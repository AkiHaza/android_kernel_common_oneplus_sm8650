# SPDX-License-Identifier: GPL-2.0-only
import struct
import unittest

from core_modules import ddk_names
from pjd110_dt import cpu_mailbox
from pjd110_inventory import ddk_selection
from power_checks import check_config, decode_reasons
from workspace import HERE


def be(*words):
    return struct.pack(">" + "I" * len(words), *words)


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.cpu = {"compatible": b"qcom,cpucp\0", "reg": be(0x17400000, 16, 0x17d90000, 8192),
                    "#mbox-cells": be(1), "phandle": be(42)}
        self.scmi = {"mboxes": be(42, 0), "mbox-names": b"tx\0", "shmem": be(43)}
        self.mem = {"phandle": be(43), "reg": be(0, 0x17d09400, 0, 1024)}
        self.protocol = {"reg": be(128)}
        self.log = {"mboxes": be(42, 1)}
        self.candidates = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
                           "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko"}

    def check(self):
        cpu_mailbox(self.cpu, self.scmi, self.mem, self.protocol, self.log)

    def test_original_transport(self):
        self.check()

    def test_wrong_windows_or_transport(self):
        for key, value in (("compatible", b"qcom,cpucp-v2\0"), ("reg-names", b"tx\0rx\0"),
                           ("reg", be(0x17d90000, 8192, 0x17400000, 16))):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cpu_mailbox(self.cpu | {key: value}, self.scmi, self.mem, self.protocol, self.log)

    def test_channel_and_protocol_selection(self):
        for target, key, value in ((self.protocol, "reg", be(129)), (self.scmi, "mboxes", be(42, 1)),
                                   (self.scmi, "shmem", be(7)), (self.log, "mboxes", be(42, 0)),
                                   (self.mem, "reg", be(0, 0x17d09400, 0, 32))):
            saved = target[key]
            target[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check()
            target[key] = saved

    def test_override_requires_review(self):
        self.scmi["arm,max-msg-size"] = be(128)
        with self.assertRaises(ValueError):
            self.check()

    def test_both_module_profiles(self):
        for power, count in ((False, 62), (True, 82)):
            names = ddk_names(power)
            self.assertEqual(len(names), count)
            graph = {n + ".ko" for n in names} | self.candidates
            self.assertEqual(ddk_selection(graph, self.candidates), (names, power))
            with self.assertRaises(ValueError):
                ddk_selection(graph | {"stale.ko"}, self.candidates)
            with self.assertRaises(ValueError):
                ddk_selection(graph - {"smem.ko"}, self.candidates)

    def test_wrong_candidate_names(self):
        with self.assertRaisesRegex(ValueError, "Kbuild"):
            ddk_selection(set(), self.candidates - {"ufs_qcom.ko"} | {"stale.ko"})

    def test_oem_restart_order(self):
        raw = bytearray(320)
        strings = {i * 16: str(i) for i in range(18)}
        strings[288] = "other"
        raw[296] = 0x3e
        self.assertEqual(decode_reasons(raw, strings)[-1], ("other", 62))
        for bad in (strings | {0: "other"}, strings | {288: "invalid"}, strings | {304: "extra"}):
            with self.assertRaises(ValueError):
                decode_reasons(raw, bad)
        raw[296] = 0
        with self.assertRaises(ValueError):
            decode_reasons(raw, strings)

    def test_power_options(self):
        parent = {"CONFIG_" + s + "=y" for s in (
            "ARM_SCMI_PROTOCOL", "ARM_SCMI_TRANSPORT_MAILBOX", "MAILBOX", "SPMI",
            "REGMAP_SPMI", "REGMAP_I2C", "NVMEM", "IRQ_DOMAIN_HIERARCHY", "RTC_CLASS", "CFI",
        )}
        config = parent | set((HERE / "ddk/power_defconfig").read_text().splitlines())
        check_config(parent, config)
        for s in config:
            with self.subTest(option=s), self.assertRaises(ValueError):
                check_config(parent, config - {s})
        for key in ("REGMAP_QTI_DEBUGFS_ALLOW_WRITE", "QCOM_CPUCP_MBOX", "QCOM_CPU_PHYS_LOG_MAP",
                    "REGULATOR_STUB", "REGULATOR_QCOM_RPMH"):
            with self.subTest(option=key), self.assertRaises(ValueError):
                check_config(parent, config | {"CONFIG_" + key + "=y"})


if __name__ == "__main__":
    unittest.main()
