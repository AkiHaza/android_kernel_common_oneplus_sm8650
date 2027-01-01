# SPDX-License-Identifier: GPL-2.0-only
import unittest
from unittest.mock import patch

from core_modules import ddk_names
from pjd110_inventory import ddk_selection
from waffle_performance import EXPORTS, IMPORTS, OPTIONS, check, kbuild
from waffle_sched import EXTRA


class PerformanceTest(unittest.TestCase):
    def test_soft_dependency_is_separate(self):
        candidates = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
                      "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko"} | {n + ".ko" for n in EXTRA}
        existing = {n + ".ko" for n in ddk_names(True)}
        full = candidates | {"msm_performance.ko"}
        self.assertEqual(ddk_selection(existing | full, full), (ddk_names(True), True))
        for bad in (full - {"cpufreq_uag.ko"}, full | {"unknown.ko"}, candidates):
            with self.assertRaises(ValueError):
                ddk_selection(existing | full, bad)

    def test_profile_requires_real_providers(self):
        profile = {"CONFIG_" + opt: "m" for opt in (*OPTIONS, "SCHED_WALT")}
        for key in profile:
            with self.subTest(key=key), self.assertRaises(ValueError):
                kbuild(None, None, profile | {key: "n"}, [])

    @patch("waffle_performance.run")
    @patch("pjd110_inventory.inspect")
    def test_contract(self, inspect, run):
        deps = "qcom-pmu-lib,sched-walt,qcom_scmi_client"
        soft = "pre: qcom_scmi_client"
        for missing in (None, *sorted(EXPORTS | IMPORTS)):
            run.side_effect = [deps, soft]
            inspect.return_value = ("msm_performance.ko",
                                    (dict.fromkeys(IMPORTS - {missing}), dict.fromkeys(EXPORTS - {missing}), ""))
            if missing is None:
                check("msm_performance.ko")
            else:
                with self.subTest(missing=missing), self.assertRaises(ValueError):
                    check("msm_performance.ko")
        inspect.return_value = ("msm_performance.ko", (dict.fromkeys(IMPORTS), dict.fromkeys(EXPORTS), ""))
        for direct, order in ((deps, ""), ("sched-walt", soft)):
            run.side_effect = [direct, order]
            with self.assertRaises(ValueError):
                check("msm_performance.ko")
