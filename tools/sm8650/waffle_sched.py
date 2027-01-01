# SPDX-License-Identifier: GPL-2.0-only
"""Additional PJD110 CPU modules for the isolated ACK candidate."""

import re
import shutil
import subprocess

from verify_gunyah import require
from workspace import HERE


# Relative to the pinned OnePlus CPU tree. Counts refer to the QCOM profile.
OPLUS = {
    "oplus_bsp_task_cpustats": ("sched/task_cpustats", 1),
    "oplus_bsp_task_sched": ("sched/task_sched", 1),
    "oplus_bsp_schedinfo": ("sched/sched_info", 15),
    "oplus_bsp_qos_sched": ("sched/qos_sched", 2),
    "oplus_bsp_cpufreq_health": ("cpufreq_health", 1),
    "oplus_bsp_omrg": ("oplus_omrg", 1),
    "cpufreq_bouncing": ("cpufreq_bouncing", 1),
    "cpufreq_uag": ("uad", 3),
    "ua_cpu_ioctl": ("uad", 3),
    "oplus_bsp_task_overload": ("oplus_overload", 1),
}
EXTRA = set(OPLUS) | {"qcom-cpufreq-hw", "oplus_power_notifier"}
HEADERS = {
    "linux/cpufreq_bouncing.h": "cpufreq_bouncing",
    "linux/cpufreq_health.h": "cpufreq_health",
    "linux/oplus_omrg.h": "oplus_omrg",
    "linux/task_overload.h": "oplus_overload",
    "trace/events/oplus_omrg_trace.h": "oplus_omrg",
}


def source_list(name, makefile, enabled):
    selectors = re.findall(r"^obj-\$\((CONFIG_\w+)\)\s*\+=\s*" + name + r"\.o\s*$", makefile, re.M)
    require(selectors and all(enabled.get(key) == "m" for key in selectors), f"check {name} selection")
    if name == "cpufreq_bouncing":
        require(enabled.get("CONFIG_OPLUS_SYSTEM_KERNEL_QCOM") == "y" and
                "ifeq ($(CONFIG_OPLUS_SYSTEM_KERNEL_QCOM), y)" in makefile, "expected QCOM bouncing")
        return ["cpufreq_bouncing.c"]
    entries = re.findall(r"^" + name + r"-(y|n|\$\((CONFIG_\w+)\))\s*[:+]=\s*([\w/]+)\.o\s*$",
                         makefile, re.M)
    files = [src + ".c" for value, key, src in entries if value == "y" or key in enabled]
    require(len(files) == len(set(files)) == OPLUS[name][1] and
            all(re.fullmatch(r"(ua_ioctl/)?\w+\.c", path) for path in files), f"check {name}: {files}")
    return files


def prepare(sc, args, cpu, enabled):
    for name in ("ARM_QCOM_CPUFREQ_HW", "OPLUS_POWER_NOTIFIER", "UA_KERNEL_CPU_IOCTL"):
        require(enabled.get("CONFIG_" + name) == "m", f"missing {name}")
    shutil.copyfile(HERE / "waffle-uag.h", sc / "include/linux/waffle-uag.h")
    root = sc / "kernel/oplus_cpu"
    files = {}
    for folder in sorted({s for s, _ in OPLUS.values()}):
        src = cpu / folder
        for file in src.rglob("*.[ch]"):
            dst = root / file.relative_to(cpu)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(file.read_text())
    for name, (folder, _) in OPLUS.items():
        paths = source_list(name, (cpu / folder / "Makefile").read_text(), enabled)
        files[name] = [root / folder / file for file in paths]
    for name, folder in HEADERS.items():
        dst = sc / "include" / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.symlink_to((root / folder / dst.name).resolve(strict=True))
    # Read a pinned file even when the 6.1 checkout is sparse.
    header = "include/misc/oplus_power_notifier.h"
    (sc / header).parent.mkdir(parents=True, exist_ok=True)
    (sc / header).write_bytes(subprocess.check_output(
        ["git", "-C", args.msm61, "show", "HEAD:" + header]))
    for name, src in (
        ("qcom-cpufreq-hw", args.root / "soc-repo/drivers/cpufreq/qcom-cpufreq-hw.c"),
        ("oplus_power_notifier", args.msm61 / "drivers/misc/oplus_power_notifier/oplus_power_notifier.c"),
    ):
        shutil.copyfile(src, sc / src.name)
        files[name] = [sc / src.name]
    require(set(files) == EXTRA and sum(map(len, files.values())) == 31, "check CPU translation units")
    for patch in ("cpufreq", "governor", "scheduler"):
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / f"patches/waffle-{patch}.patch"], cwd=sc, check=True)
    return files


def check_edges(imports):
    edges = {
        "oplus_bsp_frame_boost": {"waffle_sa_status"},
        "sched_walt": {"waffle_fbg_status", "hw_pressure", "cpufreq_pressure",
                       "android_rvh_replace_next_task_fair_handler", "test_task_overload",
                       "walt_update_cluster_id", "qcom_cpufreq_get_cpu_cycle_counter", "cb_update",
                       "cpufreq_health_get_edtask_state", "cpufreq_health_get_state",
                       "cpufreq_health_get_newtask_state", "sysctl_oplus_iowait_boost_enabled"},
        "oplus_bsp_sched_assist": {"cgroup_add_legacy_cftypes", "cgroup_add_dfl_cftypes"},
        "oplus_bsp_task_cpustats": {"sa_current_account_ticks", "em_cpu_get",
                                    "__tracepoint_android_vh_account_task_time"},
        "oplus_bsp_task_sched": {"__tracepoint_android_vh_account_task_time",
                                 "fbg_android_rvh_cpufreq_transition"},
        "oplus_bsp_schedinfo": {"walt_rq", "__tracepoint_sched_stat_runtime"},
        "qcom_cpufreq_hw": {"cpufreq_boost_set_sw", "cpufreq_health_register", "cb_stuff_init",
                             "omrg_cpufreq_register", "omrg_cpufreq_unregister", "omrg_cpufreq_check_limit"},
        "cpufreq_uag": {"sa_boost_util", "walt_uag_ready", "walt_uag_limit", "walt_uag_soft_limit",
                        "walt_sched_clock",
                        "sched_ravg_window", "cpu_util_freq_walt", "waltgov_cb_data", "waltgov_run_callback",
                        "fbg_add_update_freq_hook", "cpufreq_driver_resolve_freq", "freq_to_voltage",
                        "__tracepoint_android_vh_arch_set_freq_scale", "__tracepoint_android_vh_map_util_freq"},
    }
    for name, symbols in edges.items():
        missing = symbols - set(imports[name])
        require(not missing, f"{name}: missing CPU imports {sorted(missing)}")
    require(not {"register_kprobe", "unregister_kprobe"} & set(imports["cpufreq_uag"]),
            "UAG must use the typed SA boost provider")
    require("topology_update_hw_pressure" not in imports["cpufreq_uag"],
            "UAG must not overwrite hardware pressure")
    print(f"Checked {sum(map(len, edges.values()))} CPU imports across {len(edges)} modules.")


def check_calls(tools, kernel, modules):
    from check_callbacks import compare
    sites = [
        ("platform_probe", "qcom-cpufreq-hw", "qcom_cpufreq_hw_driver_probe"),
        ("platform_remove", "qcom-cpufreq-hw", "qcom_cpufreq_hw_driver_remove"),
        ("cpufreq_driver_fast_switch", "qcom-cpufreq-hw", "qcom_cpufreq_hw_fast_switch"),
        ("__traceiter_android_rvh_replace_next_task_fair", "sched-walt", "walt_cfs_replace_next_task_fair"),
        ("__traceiter_android_vh_account_task_time", "oplus_bsp_task_cpustats", "account_task_time_handler"),
        ("__traceiter_android_vh_account_task_time", "oplus_bsp_task_sched", "ctp_send_message_handler"),
        ("__traceiter_sched_stat_runtime", "oplus_bsp_schedinfo", "sched_stat_runtime_handler"),
        ("__traceiter_android_vh_cpufreq_fast_switch", "oplus_bsp_schedinfo",
         "android_vh_cpufreq_fast_switch_handler"),
        ("__traceiter_android_vh_arch_set_freq_scale", "cpufreq_uag", "nlopp_arch_set_freq_scale"),
        ("__traceiter_android_vh_map_util_freq", "cpufreq_uag", "uag_update_util"),
    ]
    for caller, name, fn in sites:
        compare(tools / "llvm-objdump", kernel, caller, modules / (name + ".ko"), [fn])
    for mode in ("single", "shared"):
        compare(tools / "llvm-objdump", modules / "sched-walt.ko", "waltgov_run_callback",
                modules / "cpufreq_uag.ko", ["uag_gov_update_" + mode])
    print(f"Matched {len(sites) + 2} additional CPU callback types.")


def compare_stock(ramdisk, modules):
    from pjd110_inventory import inspect
    count = 0
    for name in sorted(EXTRA):
        key = name + ".ko"
        stock = set(inspect(ramdisk / key)[1][1])
        current = set(inspect(modules[key])[1][1])
        require(stock == current, f"CPU export changes in {key}: {sorted(stock ^ current)}")
        count += len(stock)
    require(count == 34, "review CPU export set")
    print(f"{len(EXTRA)} additional CPU modules retain {count} stock export names.")
