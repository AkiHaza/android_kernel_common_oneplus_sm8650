# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core_modules import ddk_names
from pjd110_inventory import ddk_selection
from pjd110_sources import ENABLED, check_zone, source_nodes
from test_waffle_sched import be
from waffle_sched import EXTRA
from waffle_sensors import HISTORY, NAMES, OPTIONS, check, kbuild


class SensorTest(unittest.TestCase):
    def test_require_complete_set(self):
        old = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
               "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko", "thermal_pause.ko", "cpu_hotplug.ko",
               "msm_performance.ko"} | {n + ".ko" for n in EXTRA}
        all_modules = old | {n + ".ko" for n in NAMES}
        ddk = {n + ".ko" for n in ddk_names(True)}
        self.assertEqual(len(ddk | all_modules), 106)
        self.assertEqual(ddk_selection(ddk | all_modules, all_modules), (ddk_names(True), True))
        for key in all_modules:
            subset = all_modules - {key}
            with self.subTest(key=key), self.assertRaises(ValueError):
                ddk_selection(ddk | subset, subset)

    def test_config(self):
        profile = {"CONFIG_" + name: "m" for name in OPTIONS}
        for key in profile:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "profile"):
                kbuild(None, None, None, profile | {key: "n"}, [], None)
        with TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "ACK sensor"):
            (Path(tmp) / ".config").write_text("CONFIG_THERMAL_OF=y\n")
            kbuild(None, None, None, profile, [], Path(tmp))

    @patch("waffle_sensors.run", return_value="minidump")
    @patch("pjd110_inventory.inspect")
    def test_fixed_region(self, inspect, run):
        path = Path("thermal_minidump.ko")
        symbols = {"msm_minidump_add_region", "msm_minidump_remove_region"}
        for stock in (False, True):
            req = symbols | ({"msm_minidump_update_region"} if stock else {"msm_minidump_enabled", "md_init_done"})
            for key in req | HISTORY | {None}:
                inspect.return_value = path.name, (dict.fromkeys(req - {key}), dict.fromkeys(HISTORY - {key}), "")
                if key is None:
                    check(path, stock)
                else:
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        check(path, stock)
        inspect.return_value = path.name, (dict.fromkeys(req), dict.fromkeys(HISTORY), "")
        with self.assertRaises(ValueError):
            check(path, False)

    def test_source_nodes(self):
        tree = {path: {"compatible": name.encode() + b"\0"} for name, path in ENABLED.items()}
        source_nodes(tree)
        for key, node in (("/soc", {"status": b"disabled\0"}),
                          ("/soc/new", {"compatible": b"qcom,tlmm-vm-irq\0"}),
                          ("/soc/qcom,qbt_handler", {"compatible": b"other\0"}),
                          ("/soc/new", {"compatible": b"novatek,NVT-ts\0"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                source_nodes(tree | {key: node})

    def test_bcl_trip(self):
        tree = {"/zone": {"thermal-sensors": be(9, 0)}, "/zone/trips/ibat": {"temperature": be(10000)}}
        check_zone(tree, "/zone", be(9), 0, [10000])
        for ref, channel, value in ((10, 0, 10000), (9, 1, 10000), (9, 0, 11500)):
            with self.assertRaises(ValueError):
                check_zone(tree, "/zone", be(ref), channel, [value])
