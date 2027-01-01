# SPDX-License-Identifier: GPL-2.0-only
"""CPU cooling for the PJD110 scheduler candidate."""

import shutil

from verify_gunyah import normalize, require, run
from workspace import HERE, git


NAMES = {"thermal_pause": "waffle-pause.c", "cpu_hotplug": "waffle-hotplug.c"}
OPTIONS = ("QTI_CPU_PAUSE_COOLING_DEVICE", "QTI_CPU_HOTPLUG_COOLING_DEVICE")
EXPORTS = {"thermal_pause_notifier_register", "thermal_pause_notifier_unregister", "thermal_paused_cpumask"}
COMMON = {"thermal_of_cooling_device_register", "thermal_cooling_device_unregister",
          "__cpuhp_setup_state", "__cpuhp_remove_state"}
CLIENTS = {"thermal_pause": {"walt_pause_cpus", "walt_resume_cpus"}, "cpu_hotplug": {"add_cpu", "remove_cpu"}}


def prepare(dst, soc):
    # Derived implementations in this directory share the asynchronous lifecycle.
    for path, oid in {
        "drivers/thermal/qcom/thermal_pause.c": "ea0a277353ada2209808c1ae2cc95eb7ca2fc100",
        "drivers/thermal/qcom/cpu_hotplug.c": "71f9b141f0d19a101cbf878144cc18ecb0fc3f82",
        "include/linux/thermal_pause.h": "0769cdd8d460404aa14a9cde82179455018c4984",
    }.items():
        require(git(soc, "hash-object", path) == oid, f"review upstream cooling interface: {path}")
    dst.mkdir(exist_ok=True)
    for name, src in NAMES.items():
        shutil.copyfile(HERE / src, dst / (name + ".c"))
    shutil.copyfile(HERE / "waffle-cooling.h", dst / "waffle-cooling.h")


def kbuild(tmp, soc, enabled, defs, cache):
    require(all(enabled.get("CONFIG_" + opt) == "m" for opt in (*OPTIONS, "SCHED_WALT")),
            "check CPU cooling profile")
    config = set((cache / ".config").read_text().splitlines())
    require({"CONFIG_HOTPLUG_CPU=y", "CONFIG_THERMAL=y", "CONFIG_THERMAL_OF=y",
             "# CONFIG_THERMAL_STATISTICS is not set"} <= config, "review ACK cooling configuration")
    prepare(tmp / "cooling", soc)
    flags = [*defs, *("-DCONFIG_" + k + "_MODULE=1" for k in OPTIONS)]
    lines = []
    for name in NAMES:
        lines.extend([f"obj-m += {name}.o", f"{name}-y := cooling/{name}.o",
                      f"CFLAGS_cooling/{name}.o += " + " ".join(flags)])
    return lines


def check(path, stock=False):
    from pjd110_inventory import inspect
    name = path.stem
    pause = name == "thermal_pause"
    _, (imports, exports, _) = inspect(path)
    providers = {normalize(n) for n in run("modinfo", "-F", "depends", path).split(",") if n}
    require(COMMON | CLIENTS[name] <= imports.keys() and exports.keys() == (EXPORTS if pause else set())
            and providers == ({"sched_walt"} if pause else set()), f"cooling contract changed: {path}")
    hook = "__tracepoint_android_vh_disable_thermal_cooling_stats"
    require((hook in imports) == (pause and stock), f"review statistics hook: {path}")
    if not stock:
        require({"cancel_work_sync", "system_unbound_wq", "of_cpu_node_to_id"} <= imports.keys(),
                f"review cooling worker lifecycle: {path}")
        compat = "qcom,thermal-pause" if pause else "qcom,cpu-hotplug"
        require("of:N*T*C" + compat in run("modinfo", "-F", "alias", path).splitlines(), "OF alias missing")


def check_calls(tools, kernel, modules):
    from check_callbacks import call_words, callback_word, compare
    objdump = tools / "llvm-objdump"
    hp = call_words(run(objdump, "--disassemble-symbols=cpuhp_invoke_callback", kernel))
    # Pinned ARM64 code: +0x210 is the single-instance cb(cpu) call.
    require(len(hp) == 12 and hp[2] == 0xf80d940d, "review CPUHP callback order")
    for name, probe in (("thermal_pause", "thermal_pause_probe"), ("cpu_hotplug", "cpu_hot_probe")):
        ko = modules / (name + ".ko")
        for site, fns in (("platform_probe", [probe]), ("platform_remove", ["cooling_remove"]),
                          ("__thermal_cooling_device_register", ["cooling_max", "cooling_get"]),
                          ("cur_state_show", ["cooling_get"]), ("cur_state_store", ["cooling_set"])):
            compare(objdump, kernel, site, ko, fns)
        require(callback_word(ko, "cooling_online") == hp[2], f"{name}: CPUHP type mismatch")
    print("Matched 14 cooling calls including the CPUHP single-instance callback for each module.")
