#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the complete Pineapple host, HWKM and auxiliary modules against the pinned ACK."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_callbacks import call_words
from minidump_probe import SOC, probe as probe_md
from sched_probe import profile as sched_profile
from storage_providers import UFS_DEPS, probe as probe_providers
from storage_topology import topology
from ufs_probe import (CORE, HOST, EXT, check_types, compile_core, kcfi, prepare, profile)
from verify_gunyah import require, run
from walt_probe import WALT, cached_flags, check_inputs, compile_flags, compile_module
from workspace import HERE


IOCTL = "ufshcd_set_variant_ioctl"
TME = SOC / "tmecom"
BRIDGE = {"qtee_shmbridge_" + name for name in
          ("allocate_shm", "free_shm", "flush_shm_buf", "inv_shm_buf")}
SCM = {"qcom_scm_config_set_ice_key", "qcom_scm_clear_ice_key", "qcom_scm_derive_sw_secret"}
HOOKS = {"send_command": "hook_send_command", "compl_command": "hook_compl_command",
         "send_uic_command": "hook_send_uic_command", "check_int_errors": "hook_check_int_errors",
         "update_sdev": "update_sdev"}


def source(args, path):
    # Read pinned blobs without changing the sparse checkout or implicitly fetching.
    return subprocess.check_output(["git", "-C", args.msm61, "show", "HEAD:" + str(path)])


def stage(tmp, args):
    features = prepare(tmp, args)
    dt = args.vendor / "kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi"
    block = dt.read_text().split("ufshc_mem: ufshc@1d84000 {", 1)[1].split("\n\t};", 1)[0]
    reg = block.split("reg =", 1)[1].split(";", 1)[0]
    require(re.findall(r"<(0x[0-9a-f]+) (0x[0-9a-f]+)>", reg) == [
        ("0x1d84000", "0x3000"), ("0x1d88000", "0x8000"), ("0x1d90000", "0x9000"),
        ("0x1da5000", "0x2000"), ("0x1da4000", "0x10")] and
        'reg-names = "ufs_mem", "ufs_ice", "ufs_ice_hwkm", "mcq_sqd", "mcq_vs";' in block and
        "qcom,broken-ahit-wa;" in block, "review Pineapple windows or AHIT policy")
    for name in ("ufshid.h", "ufstw.h"):
        text = (tmp / HOST / "vendor" / name).read_text()
        require("block/blk.h" not in text and "<linux/blkdev.h>" in text,
                f"unexpected block header dependency: {name}")
    ack_header = (args.root / "common/include/ufs/ufshcd.h").read_text()
    quirks = ack_header.split("enum ufshcd_android_quirks {", 1)[1].split("};", 1)[0]
    require(re.findall(r"<<\s*(\d+)", quirks) == ["30", "31"] and "BIT(" not in quirks,
            "recheck candidate Android quirk bits")
    host = tmp / HOST
    for name in ("ufs-qcom-ice.c", "ufshcd-crypto-qti.c", "ufs-qcom-trace.h"):
        shutil.copyfile(args.msm61 / HOST / name, host / name)
    for name in ("ufs-mcq.h", "ufs-host-hooks.h"):
        shutil.copyfile(HERE / name, host / name)
    for orig, dst in (
            (args.vendor / "vendor/oplus/kernel/device_info/device_info/device_info.h",
             "include/soc/oplus/device_info.h"),
            (args.root / "common" / HOST / "ufshcd-pltfrm.h", HOST / "ufshcd-pltfrm.h"),
            (args.root / "common" / CORE / "ufshcd-crypto.h", "include/ufs/ufshcd-crypto.h"),
            (args.root / "soc-repo/include/ufs/ufshcd-crypto-qti.h", "include/ufs/ufshcd-crypto-qti.h")):
        (tmp / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(orig, tmp / dst)
    files = {
        Path("include/linux"): ("crypto-qti-common.h", "hwkm.h", "tme_hwkm_master.h",
                                "tme_hwkm_master_defs.h", "tmelog.h"),
        SOC: ("crypto-qti-common.c", "crypto-qti-hwkm.c", "crypto-qti-ice-regs.h",
              "crypto-qti-platform.h", "hwkm.c", "hwkmregs.h", "hwkm_serialize.h"),
        TME: ("tmecom.c", "tmecom.h", "tme_hwkm_master.c", "tme_hwkm_master_intf.h", "tmelog.c"),
    }
    for folder, names in files.items():
        (tmp / folder).mkdir(parents=True, exist_ok=True)
        for name in names:
            (tmp / folder / name).write_bytes(source(args, folder / name))
    for label in ("ufs-controller", "ufs-host", "ufs-ice"):
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / f"patches/{label}-probe.patch"], cwd=tmp, check=True)
    code = (host / "ufs-qcom.c").read_text()
    require(all(old not in code for old in ("hostt->", "hba->res[", "ufs_qcom_hosts[hba->dev->id]",
                                            "REG_AUTO_HIBERNATE_IDLE_TIMER", "is_mcq_enabled(")),
            "old host interface survived")
    require("#define TRACE_INCLUDE_PATH ." in (host / "ufs-qcom-trace.h").read_text().splitlines(),
            "host trace must include its own definitions")
    require("print_key(" not in (tmp / SOC / "crypto-qti-hwkm.c").read_text() and
            "print_hex_dump_bytes" not in (tmp / TME / "tmecom.c").read_text(),
            "unexpected diagnostic payload")
    return {
        "tmecom_intf": [tmp / TME / n for n in ("tmecom.c", "tme_hwkm_master.c", "tmelog.c")],
        "hwkm": [tmp / SOC / "hwkm.c"],
        "crypto_qti": [tmp / SOC / n for n in ("crypto-qti-common.c", "crypto-qti-hwkm.c")],
        "ufshcd_crypto_qti": [host / "ufshcd-crypto-qti.c"],
        "ufs_qcom": [host / "ufs-qcom.c", host / "ufs-qcom-ice.c", *features],
    }


def flags_for(args, tmp, cache, device, *, diagnostic_headers=None):
    cfg = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text().splitlines()
    actual = (device / "pineapple_ufs_config/out_dir/include/config/auto.conf").read_text().splitlines()
    require({"CONFIG_QTEE_SHM_BRIDGE=y", "CONFIG_QCOM_SCM=m", "CONFIG_PHY_QCOM_UFS=m",
             "CONFIG_COMPAT=y"} <= set(actual), "check the built Pineapple configuration")
    extras = ("SCHED_WALT", "QCOM_SOCINFO", "QCOM_SCM", "QCOM_SMEM", "PHY_QCOM_UFS",
              "QCOM_MINIDUMP", "IPC_LOGGING", "QTI_CRYPTO_COMMON", "COMMON_CLK_QCOM",
              "MSM_TMECOM_QMP", "ARM_QCOM_CPUFREQ_HW")
    require(all(f"CONFIG_{key}=m" in cfg for key in extras), "Pineapple fragment changed")
    require(not any(row.startswith(("CONFIG_QTI_HW_KEY_MANAGER_V1=", "CONFIG_QTI_CRYPTO_TZ="))
                    for row in cfg), "recheck HWKM variant")
    manifest = source(args, SOC / "Makefile").decode().splitlines()
    require({"crypto-qti-y += crypto-qti-common.o",
             "crypto-qti-$(CONFIG_QTI_HW_KEY_MANAGER) += crypto-qti-hwkm.o",
             "obj-$(CONFIG_QTI_HW_KEY_MANAGER) += hwkm.o"} <= set(manifest), "HWKM objects changed")
    require("obj-$(CONFIG_SCSI_UFS_CRYPTO_QTI) += ufshcd-crypto-qti.o" in
            (args.msm61 / HOST / "Makefile").read_text().splitlines(), "QTI UFS profile changed")
    require("tmecom-intf-objs := tmecom.o tme_hwkm_master.o tmelog.o" in
            source(args, TME / "Makefile").decode().splitlines(), "QMP objects changed")
    pkg = args.root / "device/oneplus/sm8650"
    inc = [tmp / "include", tmp / HOST, tmp / HOST / "vendor", pkg / "io_include",
           pkg / "overlay", diagnostic_headers or tmp / "diag/include"]
    return (["-DMODULE", *["-I" + str(p) for p in inc]] +
            cached_flags(cache, "init/.main.o.cmd") + profile(args, cache) +
            ["-DCONFIG_" + name + "_MODULE=1" for name in extras] +
            ["-DCONFIG_QTEE_SHM_BRIDGE=1", "-DCONFIG_SCHED_WALT_NR_CPUS=8",
             "-I" + str(args.root / "soc-repo/include")])


def verify_edges(name, imports, exports):
    expected = {
        "tmecom_intf": ({"mbox_send_message", "mbox_free_channel"},
                        {"tmecom_process_request", "tme_hwkm_master_broadcast_transportkey"}),
        "hwkm": ({"tme_hwkm_master_broadcast_transportkey"}, {"qti_hwkm_init"}),
        "crypto_qti": (BRIDGE | SCM | {"qti_hwkm_init"}, {"crypto_qti_keyslot_program",
                       "crypto_qti_keyslot_evict", "crypto_qti_derive_raw_secret"}),
        "ufshcd_crypto_qti": ({"crypto_qti_keyslot_program", "crypto_qti_keyslot_evict",
                               "crypto_qti_derive_raw_secret", "ufshcd_hold", "ufshcd_release",
                               "devm_blk_crypto_profile_init"}, {"ufshcd_qti_hba_init_crypto_capabilities"}),
        "ufs_qcom": ({"qcom_scm_ice_available", "qcom_scm_is_available", "ufshcd_ahit_disable",
                      "ufshcd_ahit_enable", "ufshcd_qti_hba_init_crypto_capabilities",
                      "ufs_qcom_phy_save_controller_version", "sched_set_boost", "socinfo_get_id",
                      "ipc_log_context_create", "ipc_log_context_destroy", "ipc_log_string",
                      "msm_minidump_add_region", "msm_minidump_remove_region",
                      "platform_device_msi_init_and_alloc_irqs", "ufshcd_mcq_poll_cqe_lock",
                      "crypto_qti_debug", "crypto_qti_disable", "ufshcd_pltfrm_remove",
                      "devm_of_icc_get", "icc_set_bw", "blk_execute_rq",
                      "tracepoint_probe_unregister", EXT, IOCTL} | UFS_DEPS.keys() |
                     {"__tracepoint_android_vh_ufs_" + n for n in HOOKS},
                     {"ufs_send_cmd_handle", "ufs_compl_cmd_handle"}),
    }
    needs, gives = expected[name]
    require(needs <= imports and gives <= exports,
            f"{name}: missing imports {sorted(needs - imports)}, exports {sorted(gives - exports)}")


def verify_types(tmp, tools, kernel):
    def ir(name):
        return run(tools / "llvm-dis", tmp / (name + ".bc"), "-o", "-")

    driver, core = ir("ufs-qcom"), ir("ufshcd")
    check_types(core, ir("ufsfeature-mimic"))
    dispatcher = kcfi(core, IOCTL, "define")
    require(dispatcher == kcfi(driver, IOCTL, "declare"), "registration prototype changed")
    target = kcfi(driver, "ufs_qcom_ioctl", "define")
    body = re.search(r"^define [^\n]*@ufshcd_variant_ioctl\([^\n]*\n(.*?)^\}", core, re.M | re.S)
    require(body, "no ioctl dispatch in core")
    calls = re.findall(r'call i32 %\w+\([^\n]*"kcfi"\(i32 (-?\d+)\)', body[1])
    require([int(v) & 0xffffffff for v in calls] == [target], "ioctl kCFI mismatch")
    print(f"IR registration={dispatcher:#010x}, ioctl dispatch={target:#010x}")
    qti = ir("ufshcd-crypto-qti")
    checks = (("scsi_ioctl", core, "ufshcd_variant_ioctl", 2),
              ("blk_crypto_get_keyslot", qti, "ufshcd_crypto_qti_keyslot_program", 1),
              ("blk_crypto_reprogram_all_keys", qti, "ufshcd_crypto_qti_keyslot_program", 1),
              ("__blk_crypto_evict_key", qti, "ufshcd_crypto_qti_keyslot_evict", 2),
              ("blk_crypto_derive_sw_secret", qti, "ufshcd_crypto_qti_derive_raw_secret", 1))
    for site, code, fn, count in checks:
        asm = run(tools / "llvm-objdump", "--disassemble-symbols=" + site, kernel)
        key = kcfi(code, fn, "define")
        words = call_words(asm)
        if site == "scsi_ioctl":
            # There is one unrelated guarded call before the compat/native pair.
            require(len(words) == 3 and key == target, "SCSI host template layout changed")
            words = words[1:]
        require(f"<{site}>:" in asm and words == [key] * count, f"kCFI mismatch: {site}")
        print(f"vmlinux -> candidate IR: {site} x {count} = {key:#010x}")
    for name, fn in HOOKS.items():
        site = "__traceiter_android_vh_ufs_" + name
        asm = run(tools / "llvm-objdump", "--disassemble-symbols=" + site, kernel)
        target = kcfi(driver, "ufs_qcom_" + fn, "define")
        require(f"<{site}>:" in asm and call_words(asm) == [target], f"kCFI mismatch: {site}")
        print(f"vmlinux -> host IR: {site} = {target:#010x}")


def probe(args, tmp):
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    device = args.bin / "device/oneplus/sm8650"
    modules = stage(tmp, args)
    flags = flags_for(args, tmp, cache, device)
    compile_core(tmp, args.root / "common", tools, cache)
    nm = run(tools / "llvm-nm", "--format=posix", tmp / "ufshcd.bc")
    require("__export_symbol_" + IOCTL + " " in nm, "missing candidate ioctl export")
    diag = tmp / "diag"
    diag.mkdir()
    providers, gaps = probe_md(argparse.Namespace(**{**vars(args), "require_kmi": False}), diag)
    for name, expected in (("qcom-scm", BRIDGE | SCM | {"qcom_scm_ice_available",
                                                       "qcom_scm_is_available"}),
                           ("phy-qcom-ufs", {"ufs_qcom_phy_save_controller_version",
                                             "ufs_qcom_phy_get_tx_hs_equalizer"}),
                           ("socinfo", {"socinfo_get_id"})):
        rows = (device / name / (name + "_Module.symvers")).read_text().splitlines()
        exported = {row.split()[1] for row in rows}
        require(expected <= exported and not exported & providers.keys(), f"bad provider: {name}")
        providers.update(dict.fromkeys(exported, name))
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    _, extra = sched_profile(args, cpu, cache)
    opts = ["-I" + str(diag / "ack/include")] + compile_flags(diag, args, cache, device) + extra
    _, _, boost = compile_module(diag, cache, tools, opts, "sched_walt", [diag / WALT / "boost.c"])
    require("sched_set_boost" in boost, "WALT boost IR export absent")
    providers["sched_set_boost"] = "sched_walt/boost"
    power = tmp / "power"
    probe_providers(power, args, tools, cache, providers)
    topology(args, power)
    if args.cases:
        from storage_providers import cases
        cases(power, args)
    for sym, owner in UFS_DEPS.items():
        require(providers.get(sym) == owner, f"wrong provider for {sym}")
    for name, files in modules.items():
        defined, imports, exports = compile_module(tmp, cache, tools, flags, name, files)
        require(not exports - defined and not exports & providers.keys(), f"bad exports for {name}")
        verify_edges(name, imports, exports)
        if len(files) > 1:
            subprocess.run([tools / "llvm-link", *[tmp / (f.stem + ".bc") for f in files],
                            "-o", tmp / (name + ".linked.bc")], check=True)
        missing = imports - providers.keys()
        print(f"{name}: {len(files)} sources, {len(exports)} IR exports, {len(imports)} imports, "
              f"{len(imports) - len(missing)} resolved, missing {sorted(missing)}", flush=True)
        require(not missing or (name == "ufs_qcom" and missing <= {EXT, IOCTL}),
                f"unexpected imports {sorted(missing)}")
        providers.update(dict.fromkeys(exports, name))
        gaps |= missing
    host_ir = run(tools / "llvm-dis", tmp / "ufs-qcom.bc", "-o", "-")
    for symbol, owner in UFS_DEPS.items():
        src = "common" if owner == "clk-qcom" else "device_info"
        provider = run(tools / "llvm-dis", power / (src + ".bc"), "-o", "-")
        key = kcfi(provider, symbol, "define")
        require(kcfi(host_ir, symbol, "declare") == key, f"prototype mismatch: {symbol}")
        print(f"Host IR -> {owner}: {symbol} = {key:#010x}")
    verify_types(tmp, tools, args.bin / "common/kernel_aarch64/vmlinux")
    if args.cases:
        from ufs_host_cases import check
        check(tmp)
    print("sched_set_boost checked in boost.c only. Full WALT dependencies require sched_probe.py.")
    print("Unresolved including diagnostic dependencies:", ", ".join(sorted(gaps)) or "none")
    print("ARM64 LLVM IR only. No DDK, module CRC, live firmware, device I/O or keys.")
    if args.require_kmi:
        require(not gaps, "DDK blocked by missing exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--require-kmi", action="store_true")
    parser.add_argument("--cases", action="store_true")
    args = parser.parse_args()
    args.frame_boost = args.hooks = args.esi = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="ufs-host.") as path:
        probe(args, Path(path))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
