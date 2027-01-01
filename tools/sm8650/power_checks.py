# SPDX-License-Identifier: GPL-2.0-only
"""Offline checks for the waffle_power DDK group and the CN01 restart table."""

import re

from power_ddk import SOURCES
from verify_gunyah import check_fabric_config, normalize, require, run
from workspace import HERE


def check_config(parent, settings):
    requested = set((HERE / "ddk/power_defconfig").read_text().splitlines())
    check_fabric_config(parent, settings, requested)
    required = {"CONFIG_" + key + "=y" for key in (
        "ARM_SCMI_PROTOCOL", "ARM_SCMI_TRANSPORT_MAILBOX", "MAILBOX", "SPMI",
        "REGMAP_SPMI", "REGMAP_I2C", "NVMEM", "IRQ_DOMAIN_HIERARCHY", "RTC_CLASS",
    )}
    require(required <= settings, f"missing power prerequisites: {sorted(required - settings)}")
    forbidden = ("CONFIG_REGMAP_QTI_DEBUGFS_ALLOW_WRITE=", "CONFIG_QCOM_CPUCP_MBOX=",
                 "CONFIG_QCOM_CPU_PHYS_LOG_MAP=", "CONFIG_REGULATOR_STUB=", "CONFIG_REGULATOR_QCOM_RPMH=")
    require(not any(s.startswith(forbidden) for s in settings), "unexpected power configuration")


def check_edges(modules, device):
    imports = {
        "qcom-pdc": {"platform_irqchip_probe", "qcom_scm_io_readl", "qcom_scm_io_writel", "ipc_log_string"},
        "qcom_aoss": {"ipc_log_string", "mbox_request_channel", "mbox_send_message"},
        "msm_qmp": {"qcom_smem_get", "qmp_get", "qmp_send", "mbox_controller_register"},
        "qcom_cpucp": {"mbox_chan_received_data", "mbox_controller_register", "platform_get_resource",
                       "platform_get_resource_byname"},
        "qcom_scmi_vendor": {"scmi_protocol_register", "scmi_protocol_unregister"},
        "qcom_scmi_client": {"scmi_driver_register", "scmi_driver_unregister"},
        "qcom_llcc_pmu": {"perf_pmu_register", "devm_ioremap_resource"},
        "qcom-pmu-lib": {"get_qcom_scmi_device", "qcom_llcc_pmu_hw_type", "perf_event_create_kernel_counter",
                         "__tracepoint_android_vh_cpu_idle_enter", "__tracepoint_android_vh_cpu_idle_exit"},
        "dcvs_fp": {"cmd_db_read_addr", "rpmh_init_fast_path", "rpmh_update_fast_path"},
        "qcom-dcvs": {"icc_set_bw", "setup_ddrllcc_fp_device"},
        "rpmh-regulator": {"devm_regulator_proxy_consumer_register", "regulator_proxy_consumer_sync_state",
                           "devm_regulator_debug_register", "rpmh_write", "rpmh_write_async", "cmd_db_read_addr"},
        "qti-regmap-debugfs": {"regmap_read", "regmap_check_range_table"},
        "qcom-i2c-pmic": {"__devm_regmap_init_i2c", "devm_regmap_qti_debugfs_register"},
        "qcom-spmi-pmic": {"__devm_regmap_init_spmi_ext", "devm_regmap_qti_debugfs_register"},
        "spmi-pmic-arb": {"devm_spmi_controller_add", "irq_domain_instantiate"},
        "rtc-pm8xxx": {"devm_rtc_allocate_device", "nvmem_cell_read"},
        "nvmem_qcom-spmi-sdam": {"devm_nvmem_register", "regmap_bulk_read", "regmap_bulk_write"},
        "pmic-pon-log": {"devm_nvmem_device_get", "nvmem_device_read", "ipc_log_string"},
        "qpnp-power-on": {"devm_input_allocate_device", "regmap_update_bits_base", "regmap_write"},
        "qcom-reboot-reason": {"devm_register_reboot_notifier", "devm_nvmem_cell_get", "nvmem_cell_write"},
    }
    require(imports.keys() == SOURCES.keys(), "incomplete power provider review")
    soft = {"qcom-pmu-lib": "qcom_scmi_client", "qcom_scmi_client": "qcom_scmi_vendor",
            "qcom_scmi_vendor": "qcom_cpucp"}
    for name, symbols in imports.items():
        refs = modules[normalize(name)][0]
        require(symbols <= refs.keys(), f"{name}: missing {sorted(symbols - refs.keys())}")
        path = device / name / (name + ".ko")
        require(run("modinfo", "-F", "description", path), f"missing module description: {name}")
        expected = "pre: " + soft[name] if name in soft else ""
        require(run("modinfo", "-F", "softdep", path) == expected, f"review {name} softdeps")
    require("regmap_write" not in modules["qti_regmap_debugfs"][0], "unexpected debugfs writes")


def check_callbacks(tool, kernel, device):
    from check_callbacks import compare
    sites = {
        "platform_probe": {
            "qcom_aoss": "qmp_probe", "msm_qmp": "qmp_mbox_probe", "qcom_cpucp": "qcom_cpucp_probe",
            "pmic-pon-log": "pmic_pon_log_probe", "qcom_llcc_pmu": "qcom_llcc_pmu_probe",
            "qcom-pmu-lib": "qcom_pmu_driver_probe", "dcvs_fp": "qcom_dcvs_fp_probe",
            "qcom-dcvs": "qcom_dcvs_probe", "rpmh-regulator": "rpmh_regulator_probe",
            "spmi-pmic-arb": "spmi_pmic_arb_probe", "rtc-pm8xxx": "pm8xxx_rtc_probe",
            "nvmem_qcom-spmi-sdam": "sdam_probe", "qpnp-power-on": "qpnp_pon_probe",
            "qcom-reboot-reason": "qcom_reboot_reason_probe",
        },
        "platform_remove": {
            "qcom_aoss": "qmp_remove", "msm_qmp": "qmp_mbox_remove", "qcom_cpucp": "qcom_cpucp_remove",
            "pmic-pon-log": "pmic_pon_log_remove", "spmi-pmic-arb": "spmi_pmic_arb_remove",
            "rtc-pm8xxx": "pm8xxx_remove", "qpnp-power-on": "qpnp_pon_remove",
            "qcom-pmu-lib": "qcom_pmu_driver_remove",
        },
        "platform_irqchip_probe": {"qcom-pdc": "qcom_pdc_init"},
        "scmi_dev_probe": {"qcom_scmi_client": "scmi_client_probe"},
        "scmi_dev_remove": {"qcom_scmi_client": "scmi_client_remove"},
        "spmi_drv_probe": {"qcom-spmi-pmic": "pmic_spmi_probe"},
        "spmi_drv_remove": {"qcom-spmi-pmic": "pmic_spmi_remove"},
    }
    for site, drivers in sites.items():
        for name, fn in drivers.items():
            compare(tool, kernel, site, device / name / (name + ".ko"), [fn])
    for site in ("configure_cpucp_map", "store_enable_trace"):
        compare(tool, device / "qcom-pmu-lib/qcom-pmu-lib.ko", site,
                device / "qcom_scmi_vendor/qcom_scmi_vendor.ko", ["qcom_scmi_set_param"])


def reasons(path):
    """Recover (command, code) pairs from the AArch64 reasons[] relocations, including order."""
    symbols = run("readelf", "-Ws", path).splitlines()
    entries = [r.split() for r in symbols if r.split()[-1:] == ["reasons"]]
    require(len(entries) == 1 and entries[0][2:4] == ["320", "OBJECT"], f"{path}: review reasons[]")
    start, section = int(entries[0][1], 16), int(entries[0][6])
    data = path.read_bytes()
    sections = {}
    for match in re.finditer(r"^\s*\[\s*(\d+)\]\s+(\.\S+) +PROGBITS\s+\S+\s+(\w+)\s+(\w+)\s",
                             run("readelf", "-SW", path), re.M):
        idx, name, offset, length = match.groups()
        off, size = int(offset, 16), int(length, 16)
        require(off + size <= len(data), "section exceeds file")
        if name == ".data":
            require(section == int(idx), "wrong restart data section")
        sections[name] = data[off:off + size]
    table = sections[".data"][start:start + 320]
    require(len(table) == 320 and table[-16:] == bytes(16), "missing restart sentinel")
    strings = {}
    active = False
    for line in run("readelf", "-Wr", path).splitlines():
        if line.startswith("Relocation section "):
            active = line.startswith("Relocation section '.rela.data' ")
        fields = line.split()
        if not active or len(fields) < 3 or fields[2] != "R_AARCH64_ABS64":
            continue
        pos = int(fields[0], 16) - start
        if not 0 <= pos < len(table):
            continue
        require(len(fields) == 7 and fields[4] in (".rodata", ".rodata.str1.1") and fields[5] == "+"
                and pos not in strings, "unexpected restart relocation")
        blob = sections[fields[4]]
        index = int(fields[3], 16) + int(fields[6], 16)
        strings[pos] = blob[index:blob.index(0, index)].decode("ascii")
    return decode_reasons(table, strings)


def decode_reasons(table, strings):
    require(len(table) == 320 and strings.keys() == set(range(0, 304, 16)), "incomplete restart table")
    result = [(strings[pos], table[pos + 8]) for pos in sorted(strings)]
    require(len(set(strings.values())) == 19 and result[-1] == ("other", 0x3e), "review OEM fallback")
    return result


def compare_stock(ramdisk, built):
    from pjd110_inventory import inspect
    count = 0
    for name in SOURCES:
        key = name + ".ko"
        old = inspect(ramdisk / key)[1][1].keys()
        new = inspect(built[key])[1][1].keys()
        extra = {"platform_get_qcom_scmi_device"} if name == "qcom_scmi_client" else set()
        require(old <= new and new - old == extra, f"review stock exports: {name}")
        count += len(old)
    key = "qcom-reboot-reason.ko"
    require(reasons(ramdisk / key) == reasons(built[key]), "CN01 restart reasons changed")
    print(f"{count} stock power export names retained, one additional SCMI lookup. "
          "19 ordered restart commands and codes match CN01.")
