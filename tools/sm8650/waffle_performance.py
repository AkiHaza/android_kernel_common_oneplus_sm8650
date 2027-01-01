# SPDX-License-Identifier: GPL-2.0-only
"""PJD110 performance soft dependency for the scheduler candidate."""

from pathlib import Path
import re
import subprocess

from verify_gunyah import normalize, require, run
from workspace import HERE, git


NAME = "msm_performance"
BLOBS = {
    "drivers/soc/qcom/msm_performance.c": "f9c3f62cb460b7bd6971435a3473b7bf604f7511",
    "include/soc/qcom/msm_performance.h": "3166bb3e7bf7b32227102a4b272c0d674e15fa66",
}
OPTIONS = ("MSM_PERFORMANCE", "QCOM_PMU_LIB", "QTI_SCMI_VENDOR_PROTOCOL", "QTI_QCOM_SCMI_CLIENT")
IMPORTS = {"get_qcom_scmi_device", "qcom_pmu_event_supported", "qcom_pmu_read",
           "core_ctl_notifier_register", "core_ctl_notifier_unregister"}
EXPORTS = {"cpucp_plh_init", "msm_perf_events_update"}
PROVIDERS = {"qcom_pmu_lib", "qcom_scmi_client", "sched_walt"}


def prepare(dst, msm):
    for key, oid in BLOBS.items():
        require(git(msm, "rev-parse", "HEAD:" + key) == oid, f"review {key}")
        file = dst / (key if key.startswith("include/") else Path(key).name)
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            subprocess.run(["git", "cat-file", "blob", oid], cwd=msm, stdout=stream, check=True)
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero", HERE / "patches/waffle-performance.patch"],
                   cwd=dst, check=True)


def kbuild(tmp, msm, enabled, defs):
    require(all(enabled.get("CONFIG_" + opt) == "m" for opt in (*OPTIONS, "SCHED_WALT")),
            "check MSM performance profile")
    prepare(tmp / "performance", msm)
    flags = [*defs, *("-DCONFIG_" + k + "_MODULE=1" for k in OPTIONS)]
    return ["obj-m += msm_performance.o", "msm_performance-y := performance/msm_performance.o",
            "CFLAGS_performance/msm_performance.o += " + " ".join(flags)]


def check(path):
    from pjd110_inventory import inspect
    _, (imports, exports, _) = inspect(path)
    providers = {normalize(n) for n in run("modinfo", "-F", "depends", path).split(",")}
    require(IMPORTS <= imports.keys() and EXPORTS == exports.keys() and providers == PROVIDERS,
            f"performance contract changed for {path}")
    require(run("modinfo", "-F", "softdep", path) == "pre: qcom_scmi_client", "SCMI ordering changed")


def check_calls(tools, kernel, modules, device):
    from check_callbacks import compare
    objdump = tools / "llvm-objdump"
    ko = modules / (NAME + ".ko")
    compare(objdump, kernel, "platform_probe", ko, ["scmi_plh_init"])
    compare(objdump, kernel, "atomic_notifier_call_chain", ko, ["msm_perf_core_ctl_notify"])
    from check_callbacks import call_words, callback_word

    vendor = device / "qcom_scmi_vendor/qcom_scmi_vendor.ko"
    types = {callback_word(vendor, "qcom_scmi_" + func)
             for func in ("set_param", "start_activity", "stop_activity")}
    words = call_words(run(objdump, "--disassemble-symbols=plh_update", ko))
    # Clang merges start/stop into a single indirect call. Both types must agree.
    require(len(types) == 1 and len(words) == 3 and set(words) == types, "review PLH activity types")
    words = call_words(run(objdump, "--disassemble-symbols=cpucp_plh_init", ko))
    require(len(words) == 2, "expected SCMI get/put")
    for op, expected in zip(("get", "put"), words):
        name = "scmi_devm_protocol_" + op
        code = run(objdump, "--disassemble-symbols=" + name, kernel)
        addr = int(re.search(r"^([0-9a-f]+) <" + name + r">:", code, re.M)[1], 16)
        window = run(objdump, "-d", f"--start-address={addr - 4:#x}", f"--stop-address={addr + 4:#x}", kernel)
        require(re.search(rf"^{addr - 4:x}:.*\.word\s+0x{expected:x}$", window, re.M),
                f"SCMI {op} kCFI mismatch")
    print("Matched seven performance calls including both SCMI protocol methods and three PLH sites.")
