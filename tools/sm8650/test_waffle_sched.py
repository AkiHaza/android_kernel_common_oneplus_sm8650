# SPDX-License-Identifier: GPL-2.0-only
import struct
import unittest

from core_modules import ddk_names
from pjd110_dt import cpu_domains
from pjd110_inventory import ddk_selection
from waffle_sched import EXTRA, OPLUS, source_list


def be(*words):
    return struct.pack(">" + "I" * len(words), *words)


class WaffleSchedulerTest(unittest.TestCase):
    def setUp(self):
        self.epss = {"compatible": b"qcom,cpufreq-epss\0", "phandle": be(9),
                     "#freq-domain-cells": be(1),
                     "reg": be(0x17d91000, 4096, 0x17d92000, 4096, 0x17d93000, 4096, 0x17d94000, 4096)}
        self.tree = {"/soc/qcom,cpufreq-hw": self.epss}
        for cpu, (domain, cluster, core, cap) in enumerate((
            (0, 0, 0, 1024), (0, 0, 1, 1024), (3, 1, 0, 1792), (3, 1, 1, 1792),
            (3, 1, 2, 1792), (1, 2, 0, 1792), (1, 2, 1, 1792), (2, 3, 0, 1894),
        )):
            self.tree[f"/cpus/cpu@{cpu * 256:x}"] = {
                "reg": be(0, 256 * cpu), "phandle": be(cpu + 1), "qcom,freq-domain": be(9, domain),
                "capacity-dmips-mhz": be(cap),
            }
            self.tree[f"/cpus/cpu-map/cluster{cluster}/core{core}"] = {"cpu": be(cpu + 1)}

    def test_domain_order(self):
        cpu_domains(self.tree)
        self.tree["/cpus/cpu@200"]["qcom,freq-domain"] = be(9, 1)
        with self.assertRaisesRegex(ValueError, "CPU 2"):
            cpu_domains(self.tree)

    def test_wrong_window_or_disabled_provider(self):
        for name, value in (("reg", self.epss["reg"][:-8]), ("status", b"disabled\0"),
                            ("compatible", b"qcom,cpufreq-hw\0"), ("#freq-domain-cells", be(2))):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "EPSS"):
                cpu_domains(self.tree | {"/soc/qcom,cpufreq-hw": self.epss | {name: value}})

    def test_wrong_cpu_or_provider_phandle(self):
        for path, name, value in (("/cpus/cpu-map/cluster3/core0", "cpu", be(7)),
                                  ("/cpus/cpu@700", "qcom,freq-domain", be(8, 2)),
                                  ("/cpus/cpu@700", "capacity-dmips-mhz", be(1792))):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "CPU 7"):
                cpu_domains(self.tree | {path: self.tree[path] | {name: value}})

    def test_cycle_provider_or_extra_consumer(self):
        for path in ("/soc/walt", "/soc/walt/counter", "/cpus/cpu@800"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                cpu_domains(self.tree | {path: {"qcom,freq-domain": be(9, 0)}})

    def test_module_profiles(self):
        candidates = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
                      "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko"}
        extended = candidates | {n + ".ko" for n in EXTRA}
        for size, modules, power in ((68, candidates, False), (88, candidates, True), (100, extended, True)):
            names = ddk_names(power)
            graph = {n + ".ko" for n in names} | modules
            self.assertEqual(len(graph), size)
            self.assertEqual(ddk_selection(graph, modules), (names, power))
        for bad in (graph - {"smem.ko"}, graph - {"cpufreq_uag.ko"} | {"stale.ko"},
                    graph - {"qcom-cpufreq-hw.ko"}, graph | {"stale.ko"}):
            with self.assertRaises(ValueError):
                ddk_selection(bad, extended)
        with self.assertRaises(ValueError):
            ddk_selection(graph, extended - {"ua_cpu_ioctl.ko"})

    def test_config_selection_and_count(self):
        self.assertEqual(len(EXTRA), 12)
        self.assertEqual(sum(n for _, n in OPLUS.values()) + 2, 31)
        name = "oplus_bsp_task_cpustats"
        make = (f"obj-$(CONFIG_CPUSTATS) += {name}.o\n{name}-y := task_cpustats.o\n"
                f"{name}-$(CONFIG_OPTIONAL) += extra.o\n")
        self.assertEqual(source_list(name, make, {"CONFIG_CPUSTATS": "m"}), ["task_cpustats.c"])
        for config in ({}, {"CONFIG_CPUSTATS": "y"}, {"CONFIG_CPUSTATS": "m", "CONFIG_OPTIONAL": "y"}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                source_list(name, make, config)

    def test_qcom_bouncing(self):
        name = "cpufreq_bouncing"
        make = f"ifeq ($(CONFIG_OPLUS_SYSTEM_KERNEL_QCOM), y)\nobj-$(CONFIG_CB) += {name}.o\nendif\n"
        with self.assertRaises(ValueError):
            source_list(name, make, {"CONFIG_CB": "m"})
        self.assertEqual(source_list(name, make, {"CONFIG_CB": "m", "CONFIG_OPLUS_SYSTEM_KERNEL_QCOM": "y"}),
                         ["cpufreq_bouncing.c"])
