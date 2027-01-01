# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core_modules import ddk_names
from pjd110_cooling import HOT, PAUSE, controls, routes
from pjd110_inventory import ddk_selection
from test_waffle_sched import be
from waffle_cooling import CLIENTS, COMMON, EXPORTS, OPTIONS, check, kbuild
from waffle_sched import EXTRA


class CoolingTest(unittest.TestCase):
    def setUp(self):
        self.nodes = {}
        for cpu in range(8):
            self.nodes[f"/cpus/cpu@{cpu << 8:x}"] = {"phandle": be(cpu + 1)}
            self.nodes[f"{PAUSE}/a{cpu}"] = {"qcom,cpus": be(cpu + 1), "#cooling-cells": be(2),
                                            "qcom,cdev-alias": f"thermal-pause-{1 << cpu:X}\0".encode(),
                                            "phandle": be(10 + cpu)}
            self.nodes[f"{PAUSE}/b{cpu}"] = {"qcom,cpus": be(cpu + 1),
                                            "qcom,cdev-alias": f"pause-cpu{cpu}\0".encode()}
            self.nodes[f"{HOT}/{cpu}"] = {"qcom,cpu": be(cpu + 1), "#cooling-cells": be(2),
                                         "qcom,cdev-alias": f"cpu-hotplug{cpu}\0".encode(), "phandle": be(20 + cpu)}
        for idx, (alias, mask) in enumerate((("1C", (3, 4, 5)), ("E0", (6, 7, 8)))):
            self.nodes[f"{PAUSE}/{alias}"] = {"qcom,cpus": be(*mask), "#cooling-cells": be(2),
                                              "qcom,cdev-alias": f"thermal-pause-{alias}\0".encode(),
                                              "phandle": be(30 + idx)}

    def test_reject_bad_masks(self):
        self.assertEqual(len(controls(self.nodes)), 18)
        for path, key, data in ((PAUSE + "/E0", "qcom,cpus", be(6, 7)),
                                (PAUSE + "/E0", "qcom,cpus", be(6, 7, 7)),
                                (PAUSE + "/1C", "qcom,cpus", be(3, 4, 99)),
                                (HOT + "/3", "qcom,cpu", be(4, 5)),
                                (PAUSE + "/b1", "qcom,cdev-alias", b"pause-cpu0\0"),
                                (HOT + "/1", "phandle", be(20)),
                                (HOT + "/2", "#cooling-cells", be(1))):
            with self.subTest(path=path, key=key), self.assertRaises(ValueError):
                controls(self.nodes | {path: self.nodes[path] | {key: data}})

    def test_routes(self):
        all_rows = routes()
        self.assertEqual(len(set(all_rows)), 39)
        cpu_rows = [r for r in all_rows if r[0].startswith("cpu-")]
        self.assertEqual(len(cpu_rows), 30)
        self.assertEqual({r[4] - r[5] for r in cpu_rows}, {100000})
        self.assertEqual({r[3] for r in all_rows if r[0] == "pm8550vs_e_tz"},
                         {"thermal-pause-1C", "thermal-pause-E0"})
        self.assertEqual([r[4] for r in all_rows if r[0] == "socd"], [100])

    def test_pair_required(self):
        modules = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
                   "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko", "thermal_pause.ko", "cpu_hotplug.ko",
                   "msm_performance.ko"} | {n + ".ko" for n in EXTRA}
        ddk = {n + ".ko" for n in ddk_names(True)}
        self.assertEqual(len(ddk | modules), 103)
        self.assertEqual(ddk_selection(ddk | modules, modules), (ddk_names(True), True))
        for missing in ("msm_performance.ko", "thermal_pause.ko", "cpu_hotplug.ko", "sched-walt.ko"):
            incomplete = modules - {missing}
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                ddk_selection(ddk | incomplete, incomplete)

    def test_config(self):
        profile = {"CONFIG_" + name: "m" for name in (*OPTIONS, "SCHED_WALT")}
        for key in profile:
            with self.subTest(key=key), self.assertRaises(ValueError):
                kbuild(None, None, profile | {key: "n"}, [], None)
        with TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "ACK cooling"):
            (Path(tmp) / ".config").write_text("CONFIG_HOTPLUG_CPU=y\nCONFIG_THERMAL=y\n"
                                                "CONFIG_THERMAL_OF=y\nCONFIG_THERMAL_STATISTICS=y\n")
            kbuild(None, None, profile, [], Path(tmp))

    @patch("waffle_cooling.run")
    @patch("pjd110_inventory.inspect")
    def test_contract(self, inspect, run):
        for name, deps, exports in (("thermal_pause", "sched-walt", EXPORTS), ("cpu_hotplug", "", set())):
            path = Path(name + ".ko")
            imports = COMMON | CLIENTS[name]
            if exports:
                imports = imports | {"__tracepoint_android_vh_disable_thermal_cooling_stats"}
            run.return_value = deps
            for missing in (None, *sorted(imports | exports)):
                inspect.return_value = (path.name, (dict.fromkeys(imports - {missing}),
                                                    dict.fromkeys(exports - {missing}), ""))
                if missing is None:
                    check(path, stock=True)
                else:
                    with self.subTest(name=name, missing=missing), self.assertRaises(ValueError):
                        check(path, stock=True)
