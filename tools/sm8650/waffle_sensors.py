# SPDX-License-Identifier: GPL-2.0-only
"""Isolated TSENS, BCL and thermal history candidates for OnePlus 12."""

import subprocess

from verify_gunyah import normalize, require, run
from workspace import HERE, git


NAMES = {
    "thermal_minidump": ("thermal_minidump",),
    "qcom_tsens": ("tsens", "tsens-v2", "tsens-v1", "tsens-v0_1", "tsens-8960"),
    "bcl_pmic5": ("qti_bcl_pmic5", "qti_bcl_stats"),
}
OPTIONS = ("QTI_THERMAL_MINIDUMP", "QCOM_MINIDUMP", "QCOM_TSENS", "QTI_BCL_PMIC5", "IPC_LOGGING")
HISTORY = {"thermal_minidump_register", "thermal_minidump_update_data", "thermal_minidump_unregister"}
MSM = {"thermal_minidump.c", "include/linux/thermal_minidump.h", "waffle_bcl_trace.h"}
BLOBS = {
    "tsens.c": ("drivers/thermal/qcom/tsens.c", "f7b867e8cf24f9fd6862f027123cb6dd5d2ab04c"),
    "tsens.h": ("drivers/thermal/qcom/tsens.h", "72b83f0e2f8b5af90926fe0a6478e168f23966f3"),
    "tsens-v2.c": ("drivers/thermal/qcom/tsens-v2.c", "f3b59eae93a6fa082c8c6e4fd9da09fddc7a8d0f"),
    "tsens-v1.c": ("drivers/thermal/qcom/tsens-v1.c", "6e1f334880253891c18d5f65de4dce9b5914ca49"),
    "tsens-v0_1.c": ("drivers/thermal/qcom/tsens-v0_1.c", "a4624a3c9cb5c130cfbf8a3c98fab916e66bc12b"),
    "tsens-8960.c": ("drivers/thermal/qcom/tsens-8960.c", "4585904fb38002bb25c385be4cedc9e860745480"),
    "qti_bcl_pmic5.c": ("drivers/thermal/qcom/qti_bcl_pmic5.c", "6fb1cdc65ac56818ce21565e0542bd115f22a9b9"),
    "qti_bcl_common.h": ("drivers/thermal/qcom/qti_bcl_common.h", "09367ca74775f3ae88fca707697c042db28f3d60"),
    "qti_bcl_stats.c": ("drivers/thermal/qcom/qti_bcl_stats.c", "8ceb399242853a49f756e28c5eaab5e12ea00202"),
    "thermal_zone_internal.h": ("drivers/thermal/qcom/thermal_zone_internal.h", "09473ca44eff747a1eed79eefa6188b06eff3d73"),
    "thermal_minidump.c": ("drivers/thermal/qcom/thermal_minidump.c", "ae6c74737d75a1b19b639f9ed99633d750aa57db"),
    "include/linux/thermal_minidump.h": ("include/linux/thermal_minidump.h", "20c451a493c5727c4263d8c857cab8c54e2c5daf"),
    "waffle_bcl_trace.h": ("drivers/thermal/qcom/trace.h", "2bc704b726c45fb0368dab54199f0c4e92fa0cbe"),
}


def prepare(dst, soc, msm):
    for name, (key, oid) in BLOBS.items():
        repo = msm if name in MSM else soc
        require(git(repo, "rev-parse", "HEAD:" + key) == oid, "review sensor input " + key)
        file = dst / name
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as stream:
            subprocess.run(["git", "cat-file", "blob", oid], cwd=repo, stdout=stream, check=True)
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero", "--whitespace=error",
                    HERE / "patches/waffle-sensors.patch"], cwd=dst, check=True)


def kbuild(tmp, soc, msm, enabled, defs, cache):
    require(all(enabled.get("CONFIG_" + opt) == "m" for opt in OPTIONS), "review sensor profile")
    config = set((cache / ".config").read_text().splitlines())
    require(all("CONFIG_" + key + "=y" in config for key in
                ("THERMAL_OF", "THERMAL_HWMON", "POWER_SUPPLY", "DEBUG_FS", "TRACING", "SUSPEND")),
            "review ACK sensor configuration")
    src = tmp / "sensors"
    prepare(src, soc, msm)
    flags = [*defs, *("-DCONFIG_" + k + "_MODULE=1" for k in OPTIONS), f"-I{src}/include", f"-I{src}"]
    lines = []
    for name, files in NAMES.items():
        objects = ["sensors/" + unit + ".o" for unit in files]
        lines.extend([f"obj-m += {name}.o", f"{name}-y := " + " ".join(objects)])
        lines.extend(f"CFLAGS_{obj} += " + " ".join(flags) for obj in objects)
    return lines


def check(path, stock=False):
    from pjd110_inventory import inspect
    name = path.stem
    _, (imports, exports, _) = inspect(path)
    providers = {normalize(n) for n in run("modinfo", "-F", "depends", path).split(",") if n}
    if name == "thermal_minidump":
        expected = {"msm_minidump_add_region", "msm_minidump_remove_region"}
        expected |= {"msm_minidump_update_region"} if stock else {"md_init_done", "msm_minidump_enabled"}
        require(exports.keys() == HISTORY and providers == {"minidump"} and expected <= imports.keys()
                and ("msm_minidump_update_region" in imports) == stock, "review thermal history contract")
        return
    expected = {"devm_thermal_of_zone_register", "thermal_zone_device_update", "thermal_cdev_update",
                "ipc_log_context_create", "ipc_log_string"}
    clients = {"qcom_ipc_logging"}
    if not stock:
        expected.update(("ipc_log_context_destroy", "__devm_add_action"))
    if name == "qcom_tsens":
        expected |= HISTORY
        clients.add("thermal_minidump")
        compat = "qcom,tsens-v2"
    else:
        require(name == "bcl_pmic5", f"unexpected sensor {name}")
        expected.update(("power_supply_get_by_name", "power_supply_get_property", "thermal_zone_device_enable",
                         "thermal_zone_device_unregister"))
        expected |= ({"thermal_zone_device_register"} if stock else
                     {"thermal_zone_device_register_with_trips", "power_supply_put", "synchronize_irq"})
        require(b"bcl_stat\0" in path.read_bytes(), "review BCL trace")
        compat = "qcom,bcl-v5"
    require(not exports and providers == clients and expected <= imports.keys(), f"sensor contract: {name}")
    require(compat.encode() + b"\0" in path.read_bytes(), "review sensor compatible")
    if not stock:
        require("of:N*T*C" + compat in run("modinfo", "-F", "alias", path).splitlines(), "sensor alias")


def check_calls(tools, kernel, modules):
    from check_callbacks import call_words, callback_word
    sites = {
        "platform_probe": ("tsens_probe", "bcl_probe"),
        "__thermal_zone_get_temp": ("tsens_get_temp tsens_get_cold_status", "bcl_read_ibat bcl_read_lbat bcl_read_vbat_tz"),
        "thermal_zone_set_trips": ("tsens_set_trips", "bcl_set_lbat bcl_set_ibat"),
        "irq_thread_fn": ("tsens_irq_thread tsens_critical_irq_thread tsens_combined_irq_thread tsens_cold_irq_thread",
                          "bcl_handle_irq"),
        "devm_action_release": ("tsens_release tsens_drop_wake",
                                "bcl_unregister_vbat bcl_disarm bcl_release bcl_unregister_notifier"),
    }
    count = 0
    for site, groups in sites.items():
        word, = call_words(run(tools / "llvm-objdump", "--disassemble-symbols=" + site, kernel))
        for module, callbacks in zip(("qcom_tsens.ko", "bcl_pmic5.ko"), groups):
            for fn in callbacks.split():
                require(callback_word(modules / module, fn) == word, f"{site} -> {fn} kCFI mismatch")
                count += 1
    print(f"Matched {count} sensor callbacks including temperature, trips, IRQ and devres.")
