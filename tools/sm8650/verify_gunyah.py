#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the Pineapple DDK dependency graph offline. Never load a module."""

import argparse
from graphlib import TopologicalSorter
from pathlib import Path
import re
import struct
import subprocess
import sys

from workspace import HERE, projects

# Export sites in the materialized package. Include modules without exports.
SOURCES = {
    "gh_arm_drv": ("arm64/gh_arm.c", "arm64/irq.c", "arm64/reset.c"),
    "gh_dbl": ("virt/gh_dbl.c",),
    "gh_msgq": ("msgq/gh_msgq.c",),
    "qcom-scm": ("adapt/firmware/qcom_scm.c", "firmware/qcom_scm-scm.c",
                 "firmware/qcom_scm-legacy.c", "firmware/qcom_scm-smc.c",
                 "firmware/qcom_tzmem.c", "firmware/qtee_shmbridge.c"),
    "secure_buffer": ("adapt/soc/secure_buffer.c",),
    "mdt_loader": ("soc/mdt_loader.c",),
    "gh_rm_drv": ("adapt/virt/gh_rm_core.c", "virt/gh_rm_iface.c", "virt/gh_devices.c"),
    "gunyah_loader": ("adapt/virt/gh_main.c", "adapt/virt/gh_proxy_sched.c",
                      "adapt/virt/gh_secure_vm_loader.c", "virt/gh_secure_vm_virtio_backend.c"),
    "gh_cpusys_vm_mem_access": ("cpusys/gh_cpusys_vm_mem_access.c",),
    "gh_ctrl": ("virt/gh_ctrl.c",),
    "gh_rm_booster": ("virt/gh_rm_booster.c",),
    "gh_mem_notifier": ("virt/gh_mem_notifier.c",),
    "gh_irq_lend": ("virt/gh_irq_lend.c",),
    "gh_panic_notifier": ("virt/gh_panic_notifier.c",),
}

PLATFORM = {
    "qcom_hwspinlock": ("hwspinlock/qcom_hwspinlock.c",),
    "smem": ("adapt/soc/smem.c",),
    "socinfo": ("adapt/soc/socinfo.c",),
    "qcom-ipcc": ("adapt/mailbox/qcom-ipcc.c",),
    "pinctrl-msm": ("adapt/pin/pinctrl-msm.c",),
    "pinctrl-pineapple": ("adapt/pin/pinctrl-pineapple.c",),
    "gh_tlmm_vm_mem_access": ("adapt/soc/gh_tlmm_vm_mem_access.c",),
}

EARLY = {
    "phy-qcom-ufs": ("adapt/phy/phy-qcom-ufs.c",),
    "phy-qcom-ufs-qmp-v4-pineapple": ("adapt/phy/phy-qcom-ufs-qmp-v4-pineapple.c",),
    "sched-penalty": ("sched/penalty.c",),
}


def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def normalize(name):
    return Path(name).name.replace("-", "_")


def crc_table(text):
    result = {}
    for line in text.splitlines():
        if line.strip():
            value, symbol, *_ = line.split()
            require(symbol not in result, f"duplicate CRC for {symbol}")
            result[symbol] = int(value, 16)
    return result


def register(providers, name, exports):
    conflicts = sorted(providers.keys() & exports.keys())
    require(not conflicts, f"{name}: duplicate providers for {conflicts}")
    providers.update({sym: (name, crc) for sym, crc in exports.items()})


def compare_imports(name, imports, providers, declared):
    require("module_layout" in imports, f"{name}: missing version table")
    required = set()
    for symbol, crc in imports.items():
        require(symbol in providers, f"{name}: unresolved {symbol}")
        owner, expected = providers[symbol]
        require(owner != name, f"{name}: imports its own {symbol}")
        require(expected == crc, f"{name}: CRC mismatch for {symbol} from {owner}")
        if owner != "vmlinux":
            required.add(owner)
    require(required == declared, f"{name}: expected dependencies {required}, found {declared}")
    return required


def read_module(path, package, sources, release, scm, providers):
    name = normalize(path.stem)
    with path.open("rb") as f:
        header = f.read(20)
    require(len(header) == 20 and header[:6] == b"\x7fELF\x02\x01"
            and struct.unpack_from("<HH", header, 16) == (1, 183),
            f"{path}: expected an AArch64 relocatable object")
    require(run("modinfo", "-F", "name", path) == name, f"{name}: internal name mismatch")
    version = run("modinfo", "-F", "vermagic", path).split()
    require(version and version[0] == release and "modversions" in version, f"{name}: {version}")
    require(run("modinfo", "-F", "scmversion", path) == scm, f"{name}: expected {scm}")
    imports = crc_table(run("modprobe", "--show-modversions", path))
    und = {row.split()[7] for row in run("readelf", "-Ws", path).splitlines()
           if len(row.split()) >= 8 and row.split()[4:7] == ["GLOBAL", "DEFAULT", "UND"]}
    require(und == imports.keys() - {"module_layout"},
            f"{name}: ELF and versioned imports differ {und ^ (imports.keys() - {'module_layout'})}")
    # kmod returns ENODATA for a consumer-only module such as gh_rm_booster.
    sections = set(run("readelf", "-SW", path).split())
    require({"__versions", "__version_ext_crcs", "__version_ext_names"} <= sections,
            f"{name}: incomplete basic/extended version sections")
    has_exports = "__ksymtab" in sections
    exports = crc_table(run("modprobe", "--show-exports", path)) if has_exports else {}
    symvers = path.with_name(path.stem + "_Module.symvers").read_text()
    require(crc_table(symvers) == exports, f"{name}: export CRCs differ from module symvers")
    expected = set()
    for source in sources:
        text = (package / source).read_text()
        expected.update(re.findall(r"^EXPORT_SYMBOL(?:_GPL)?\((\w+)\);", text, re.M))
        for event in re.findall(r"^EXPORT_TRACEPOINT_SYMBOL(?:_GPL)?\((\w+)\);", text, re.M):
            expected.update(prefix + event for prefix in ("__tracepoint_", "__traceiter_", "__SCK__tp_func_"))
    if name == "qcom_scm":
        # CONFIG_QCOM_QSEECOM depends on QCOM_SCM=y. This target has SCM=m.
        expected -= {"qcom_scm_qseecom_app_get_id", "qcom_scm_qseecom_app_send"}
    if name == "clk_qcom":
        # The Pineapple fragment does not enable QCOM_MINIDUMP_CLK.
        expected.remove("clk_debug_register_minidump")
    if name == "qcom_iommu_util":
        # This notifier exists only with CONFIG_IOMMU_IO_PGTABLE_FAST_PROVE_TLB.
        expected.remove("av8l_register_notify")
    require(set(exports) == expected, f"{name}: export difference {set(exports) ^ expected}")
    register(providers, name, exports)
    deps = {normalize(m) for m in run("modinfo", "-F", "depends", path).split(",") if m}
    signer = run("modinfo", "-F", "signer", path) or "unsigned"
    return imports, deps, len(exports), signer


def check_fabric_config(parent, settings, requested):
    expected = {s for s in parent if s.startswith("CONFIG_") and "=" in s} | requested
    require(expected <= settings, f"fabric settings missing: {sorted(expected - settings)}")
    forbidden = ("CONFIG_CFI_PERMISSIVE=", "CONFIG_QCOM_MINIDUMP_RM=", "CONFIG_QCOM_MINIDUMP_VIRTIO=",
                 "CONFIG_QCOM_MINIDUMP_CLK=", "CONFIG_IPC_LOGGING_CDEV=", "CONFIG_SCHED_WALT_DEBUG=")
    require(not any(row.startswith(forbidden) for row in settings), "unexpected fabric configuration")


def check_fabric_edges(modules, providers):
    from sched_probe import READY, STORAGE
    from storage_providers import CLOCKS
    edges = {
        "minidump": {"qcom_smem_get", "debug_symbol_lookup_name", "stack_trace_save_tsk",
                     "dma_buf_iter_begin", "dma_buf_iter_next", "dma_buf_put", "is_dma_buf_file",
                     "__tracepoint_sched_switch", "__tracepoint_android_vh_ipi_stop"},
        "qcom_ipc_logging": {"msm_minidump_add_region", "msm_minidump_enabled"},
        "crm": {"ipc_log_string", "ipc_log_context_create"},
        "qcom_rpmh": {"cmd_db_is_standalone", "crm_dump_regs", "ipc_log_string"},
        "icc_bcm_voter": {"crm_write_bw_pt_vote", "rpmh_write_batch", "rpmh_invalidate"},
        "icc_rpmh": {"socinfo_get_part_info", "qcom_icc_debug_register", "qcom_icc_debug_unregister",
                     "qcom_icc_bcm_voter_commit", "cmd_db_read_addr", "qcom_icc_xlate_extended"},
        "qnoc_pineapple": {"qcom_icc_rpmh_probe", "qcom_icc_rpmh_remove", "qcom_qnoc4_ops"},
        "clk_qcom": {"devm_icc_clk_register", "gdsc_debug_print_regs", "crm_get_device",
                     "crm_write_perf_ol", "crm_write_bw_vote"},
        "clk_rpmh": {"cmd_db_read_addr", "rpmh_write", "rpmh_write_async"},
        **{n + "_pineapple": {"qcom_cc_really_probe", "qcom_cc_map"} for n in CLOCKS if n != "debugcc"},
    }
    for name, symbols in edges.items():
        missing = symbols - modules[name][0].keys()
        require(not missing, f"{name}: missing fabric imports {sorted(missing)}")
    require(not {STORAGE, "sched_set_boost"} & modules["minidump"][0].keys(),
            "minidump must not require scheduler initialization")
    for sym, name in ((READY, "minidump"), ("qcom_clk_set_flags", "clk_qcom"),
                      ("ipc_log_string", "qcom_ipc_logging")):
        require(sym in providers and providers[sym][0] == name, f"missing {sym} from {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("bazel_bin", type=Path, help="Kleaf bazel-bin output directory")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--early", action="store_true", help="check pineapple_early")
    group.add_argument("--platform", action="store_true", help="check pineapple_platform")
    group.add_argument("--storage", action="store_true", help="check pineapple_storage")
    group.add_argument("--iommu", action="store_true", help="check pineapple_iommu")
    group.add_argument("--fabric", action="store_true", help="check pineapple_fabric")
    group.add_argument("--power", action="store_true", help="check waffle_power")
    args = parser.parse_args()
    if args.power:
        args.fabric = True
    if args.fabric:
        args.iommu = True
    if args.iommu:
        args.storage = True
    if args.storage:
        args.early = True
    revisions = {name: rev for name, rev, _, _ in projects()}
    release = "6.18.70-android17-6-g" + revisions["common"][:12] + "-4k"
    scm = "g" + revisions["soc-repo"][:12] + "-op12"
    base = args.bazel_bin.resolve()
    device = base / "device/oneplus/sm8650"
    package = args.root / "device/oneplus/sm8650"
    config = set((device / "pineapple_config/out_dir/.config").read_text().splitlines())
    expected = {line for line in (HERE / "ddk/pineapple_defconfig").read_text().splitlines()
                if line.startswith("CONFIG_")}
    gki_config = (base / "common/kernel_aarch64/kernel_aarch64_dot_config").read_text()
    required = {"CONFIG_" + key + "=y" for key in (
        "ARM64_4K_PAGES", "CFI", "CFI_ICALL_NORMALIZE_INTEGERS", "GENDWARFKSYMS", "GUNYAH",
        "SPARSEMEM_VMEMMAP", "SECURITY_SELINUX", "MODULE_SIG_PROTECT", "MODVERSIONS",
        "BASIC_MODVERSIONS", "EXTENDED_MODVERSIONS", "TRIM_UNUSED_KSYMS",
    )}
    for label, settings in (("DDK", config), ("GKI", set(gki_config.splitlines()))):
        require("CONFIG_CFI_PERMISSIVE=y" not in settings, f"{label}: permissive CFI")
        require(required <= settings, f"{label}: missing {sorted(required - settings)}")
    require(expected <= config, f"missing configuration {sorted(expected - config)}")
    targets = SOURCES.copy()
    if args.platform or args.early:
        targets.update(PLATFORM)
        io = set((device / "pineapple_io_config/out_dir/.config").read_text().splitlines())
        inherited = {s for s in config if s.startswith("CONFIG_") and "=" in s}
        additions = set((HERE / "ddk/io_defconfig").read_text().splitlines())
        require(inherited <= io, f"IO config dropped settings: {sorted(inherited - io)}")
        require(additions <= io, f"IO config missing settings: {sorted(additions - io)}")
        require("CONFIG_CFI_PERMISSIVE=y" not in io, "IO config: permissive CFI")
    if args.early:
        targets.update(EARLY)
        ufs = set((device / "pineapple_ufs_config/out_dir/.config").read_text().splitlines())
        inherited = {s for s in io if s.startswith("CONFIG_") and "=" in s}
        additions = set((HERE / "ddk/ufs_defconfig").read_text().splitlines())
        additions.add("CONFIG_PHY_QCOM_UFS_V4=m")
        require(inherited <= ufs, f"UFS config dropped settings: {sorted(inherited - ufs)}")
        require(additions <= ufs, f"UFS config missing settings: {sorted(additions - ufs)}")
        require("CONFIG_CFI_PERMISSIVE=y" not in ufs, "UFS config: permissive CFI")
        require({"CONFIG_ANDROID_VENDOR_HOOKS=y", "CONFIG_TRACEPOINTS=y", "CONFIG_PROC_SYSCTL=y",
                 "CONFIG_SYSFS=y"} <= config, "missing sched-penalty prerequisites")
        penalty = device / "sched-penalty/sched-penalty.ko"
        soft = set(run("modinfo", "-F", "softdep", penalty).splitlines())
        require(soft == {"post: sched-walt", "post: msm_performance"}, "penalty softdeps changed")
        require("cleanup_module" not in run("readelf", "-Ws", penalty).split(),
                "sched-penalty must stay loaded for the restricted hook")
        refs = crc_table(run("modprobe", "--show-modversions", penalty))
        require({"android_rvh_probe_register", "__tracepoint_android_rvh_before_do_sched_yield",
                 "proc_dointvec_minmax", "register_sysctl_sz", "unregister_sysctl_table",
                 "usleep_range_state"} <= refs.keys(), "missing sched-penalty interfaces")
    if args.storage:
        from storage_ddk import SOURCES as storage
        targets.update({name: ["storage/" + str(src) for src in paths] for name, paths in storage.items()})
        conf = device / "pineapple_storage_config/out_dir/.config"
        active = set(conf.read_text().splitlines())
        inherited = {s for s in ufs if s.startswith("CONFIG_") and "=" in s}
        requested = set((HERE / "ddk/storage_defconfig").read_text().splitlines())
        expected = inherited | requested | {"CONFIG_INTERCONNECT_CLK=m", "CONFIG_UFSTW_RESTORE_WB=y"}
        require(expected <= active, f"storage settings missing: {sorted(expected - active)}")
        require(not any(row.startswith(("CONFIG_CFI_PERMISSIVE=", "CONFIG_QTI_HW_KEY_MANAGER_V1=",
                                       "CONFIG_QTI_CRYPTO_TZ=", "CONFIG_REGULATOR_PROXY_CONSUMER_LEGACY="))
                        for row in active), "unexpected storage configuration")
    if args.iommu:
        from iommu_probe import OPTIONS, SOURCES as iommu
        targets.update({name: ["iommu/" + str(src) for src in paths] for name, paths in iommu.items()})
        current = set((device / "pineapple_iommu_config/out_dir/.config").read_text().splitlines())
        expected = {s for s in active if s.startswith("CONFIG_") and "=" in s}
        expected.update("CONFIG_" + item for item in OPTIONS)
        expected.update({"CONFIG_ARM_SMMU_MMU_500_CPRE_ERRATA=y", "CONFIG_IOMMU_DEFAULT_DMA_STRICT=y",
                         "CONFIG_IOMMU_DMA=y", "CONFIG_IOMMU_IO_PGTABLE_LPAE=y", "CONFIG_ARM_GIC_V3_ITS=y"})
        require(expected <= current, f"IOMMU settings missing: {sorted(expected - current)}")
        forbidden = ("CONFIG_ARM_SMMU_V3=", "CONFIG_DRM_MSM=", "CONFIG_CFI_PERMISSIVE=",
                     "CONFIG_ARM_SMMU_QCOM_DEBUG=", "CONFIG_IOMMU_IO_PGTABLE_FAST_PROVE_TLB=")
        require(not any(row.startswith(forbidden) for row in current), "unexpected IOMMU settings")
    if args.fabric:
        from fabric_ddk import DEFAULTS, SOURCES as fabric
        targets.update({name: ["fabric/" + str(src) for src in paths] for name, paths in fabric.items()})
        settings = set((device / "pineapple_fabric_config/out_dir/.config").read_text().splitlines())
        requested = set((HERE / "ddk/fabric_defconfig").read_text().splitlines())
        check_fabric_config(current, settings, requested | DEFAULTS)
    if args.power:
        from power_ddk import SOURCES as power
        from power_checks import check_config, check_edges
        targets.update({name: ["power/" + str(src) for src in paths] for name, paths in power.items()})
        check_config(settings, set((device / "pineapple_power_config/out_dir/.config").read_text().splitlines()))
    providers = {}
    for row in (base / "common/kernel_aarch64/Module.symvers").read_text().splitlines():
        value, symbol, owner, *_ = row.split()
        register(providers, normalize(owner), {symbol: int(value, 16)})

    modules = {}
    for target, sources in targets.items():
        path = device / target / (target + ".ko")
        modules[normalize(target)] = read_module(path, package, sources, release, scm, providers)

    if args.storage:
        from storage_providers import PROJECT
        from ufs_host_probe import verify_edges
        for name in ("tmecom_intf", "hwkm", "crypto_qti", "ufshcd_crypto_qti"):
            exports = {s for s, (owner, _) in providers.items() if owner == name}
            verify_edges(name, set(modules[name][0]), exports)
        for name, symbols in {
                PROJECT: {"qcom_smem_get", "cdt", "build_variant", "serial_no"},
                "device_info": {"get_project", "get_Modem_Version", "get_Operator_Version"},
                "gdsc_regulator": {"devm_regulator_debug_register", "devm_regulator_proxy_consumer_register",
                                   "regulator_proxy_consumer_sync_state"},
                "icc_debug": {"__tracepoint_suspend_resume"},
                "debug_regulator": {"__tracepoint_suspend_resume"},
        }.items():
            require(symbols <= modules[name][0].keys(), f"missing storage dependency of {name}")
    if args.iommu:
        for name, symbols in {
                "qcom_iommu_util": {"iommu_get_msi_cookie", "iommu_alloc_pages_node_sz", "iommu_free_pages",
                                    "__tracepoint_android_rvh_iommu_setup_dma_ops", "qcom_scm_assign_mem"},
                "arm_smmu": {"fast_smmu_init_mapping", "fast_smmu_put_dma_cookie", "iommu_logger_register",
                             "qcom_iommu_get_fast_iova_range", "qcom_scm_qsmmu500_wait_safe_toggle"},
        }.items():
            require(symbols <= modules[name][0].keys(), f"missing IOMMU dependency of {name}")
        util = device / "qcom_iommu_util/qcom_iommu_util.ko"
        require("cleanup_module" not in run("readelf", "-Ws", util).split(),
                "IOMMU utility owns restricted vendor hooks and must stay loaded")
    if args.fabric:
        check_fabric_edges(modules, providers)
        namespaces = run("modinfo", "-F", "import_ns", device / "minidump/minidump.ko")
        require(set(namespaces.splitlines()) == {"DMA_BUF", "MINIDUMP"}, "minidump namespace mismatch")
    if args.power:
        check_edges(modules, device)
    graph = {}
    matched = external = exported = 0
    for name, (imports, deps, count, signer) in modules.items():
        graph[name] = compare_imports(name, imports, providers, deps)
        cross = sum(providers[sym][0] != "vmlinux" for sym in imports)
        matched += len(imports)
        external += cross
        exported += count
        print(f"{name}: imports={len(imports)} cross-module={cross} exports={count} "
              f"depends={','.join(sorted(deps)) or '-'} signer={signer}")
    order = list(TopologicalSorter(graph).static_order())
    require(set(order) == set(modules), f"additional modules required: {set(order) - modules.keys()}")
    print(f"Verified {release}, {scm}, {len(modules)} modules, "
          f"{matched} imports ({external} cross-module), {exported} exports.")
    print("Dependency order only:", " ".join(order))
    print("Runtime behavior, signature trust and callback types remain untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
