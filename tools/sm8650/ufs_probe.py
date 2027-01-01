#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Probe the four Samsung UFS feature objects with the pinned ACK core, in isolation."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_callbacks import call_words
from verify_gunyah import require, run
from walt_probe import cached_flags, compile_module
from workspace import HERE, git, projects


CORE = Path("drivers/ufs/core")
HOST = Path("drivers/ufs/host")
FEATURES = ("ufsfeature", "ufsfeature-mimic", "ufstw", "ufshid")
EXT = "ufshcd_query_flag_ext"
MSM = "b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb"


def check_inputs(args):
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    ack = next(rev for name, rev, _, _ in projects() if name == "common")
    for tree, expected in ((args.root / "common", ack), (args.msm61, MSM)):
        require(git(tree, "rev-parse", "HEAD") == expected, f"unexpected revision: {tree}")
        require(not git(tree, "status", "--porcelain", "--untracked-files=no"),
                f"tracked changes: {tree}")


def profile(args, cache):
    gki = (cache / ".config").read_text().splitlines()
    for name in ("SCSI_UFSHCD", "SCSI_UFS_CRYPTO", "SCSI_UFSHCD_PLATFORM", "CFI", "CFI_ICALL_NORMALIZE_INTEGERS",
                 "MODVERSIONS", "TRIM_UNUSED_KSYMS"):
        require(f"CONFIG_{name}=y" in gki, f"missing ACK option {name}")
    src = args.msm61 / HOST
    config = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text()
    enabled = dict(re.findall(r"^CONFIG_(\w+)=([ym])$", config, re.M))
    options = ("UFSFEATURE", "UFSTW", "UFSTW_IGNORE_GUARANTEE_BIT", "UFSTW_BOOT_ENABLED",
               "UFSHID", "UFSHID_POC", "UFSHID_DEBUG")
    modules = ("QTI_HW_KEY_MANAGER", "SCSI_UFS_CRYPTO_QTI", "SCSI_UFS_QCOM")
    require(all(enabled.get(k) == "y" for k in options), "unexpected UFS feature configuration")
    require(all(enabled.get(k) == "m" for k in modules), "unexpected host configuration")
    require('source "drivers/ufs/host/vendor/Kconfig"' in (src / "Kconfig").read_text(),
            "missing vendor Kconfig")
    kconfig = (src / "vendor/Kconfig").read_text()
    block = kconfig.split("\nconfig UFSTW_RESTORE_WB\n", 1)
    require(len(block) == 2 and "\tdefault y\n" in block[1].split("\nconfig ")[0] and
            "CONFIG_UFSTW_RESTORE_WB" not in config, "recheck Write Booster default")
    enabled["UFSTW_RESTORE_WB"] = "y"
    selected = []
    for line in (src / "Makefile").read_text().splitlines():
        if line.startswith("ufs_qcom-"):
            row = re.fullmatch(r"ufs_qcom-(?:y|\$\(CONFIG_(\w+)\))\s+\+=\s+(.*)", line)
            require(row, f"unexpected Makefile entry: {line}")
            if row[1] is None or row[1] in enabled or f"CONFIG_{row[1]}=y" in gki:
                selected.extend(row[2].split())
    require(selected == ["ufs-qcom.o", "ufs-qcom-ice.o"] +
            [f"vendor/{name}.o" for name in FEATURES], f"host objects changed: {selected}")
    return ["-DCONFIG_" + key + ("_MODULE" if value == "m" else "") + "=1"
            for key, value in enabled.items() if key.startswith(("UFS", "OPLUS_")) or key in modules]


def pause_header(ack):
    # These four private functions are not exported. Keep the pinned ACK locking
    # order and unwind verbatim, using local names in the HID translation unit.
    head = ack[:ack.index("#include")]
    code = ack[ack.index("static u32 ufshcd_pending_cmds("):ack.index("/**\n * ufshcd_scale_gear -")]
    names = ("pending_cmds", "wait_for_pending_cmds", "pause_command_processing",
             "resume_command_processing")
    for name in names:
        code = code.replace("ufshcd_" + name, "ufsf_" + name)
    code = re.sub(r"^(int|void) ufsf_", r"static \1 ufsf_", code, flags=re.M)
    require(len(re.findall(r"^static \w+ ufsf_", code, re.M)) == 4, "unexpected pause helpers")
    return head + code


def prepare(tmp, args):
    src = args.msm61 / HOST
    core = tmp / CORE
    host = tmp / HOST
    vendor = host / "vendor"
    core.mkdir(parents=True)
    vendor.mkdir(parents=True)
    for name in ("ufshcd.c", "ufshcd-priv.h", "ufs_trace_types.h"):
        shutil.copyfile(args.root / "common" / CORE / name, core / name)
    shutil.copyfile(src / "ufs-qcom.h", host / "ufs-qcom.h")
    files = ("ufsfeature.h", "ufsfeature-trace.h", "ufshid.h", "ufstw.h",
             "ufsfeature.c", "ufshid.c", "ufstw.c")
    for name in files:
        shutil.copyfile(src / "vendor" / name, vendor / name)
    # No selected consumer may depend on the old private TM or BKOPS copies.
    for name in ("ufs-qcom.c", "ufs-qcom-ice.c", *(f"vendor/{n}" for n in files if n.endswith(".c"))):
        require(not re.search(r"\bufsf_(issue_tm_cmd|get_bkops_status|query_flag)\(",
                              (src / name).read_text()), f"review legacy UFS call in {name}")
    shutil.copyfile(HERE / "ufsfeature-mimic.c", vendor / "ufsfeature-mimic.c")
    (vendor / "ufsf-pause.h").write_text(pause_header((core / "ufshcd.c").read_text()))
    for patch in ("ufs-query", "ufs-feature"):
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / f"patches/{patch}-probe.patch"], cwd=tmp, check=True)
    if getattr(args, "hooks", False):
        shutil.copyfile(src / "ufs-qcom.c", host / "ufs-qcom.c")
        shutil.copyfile(HERE / "ufs-feature-hooks.h", vendor / "ufs-feature-hooks.h")
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / "patches/ufs-hooks-probe.patch"], cwd=tmp, check=True)
        code = (host / "ufs-qcom.c").read_text()
        require(code.count("ufsf_register_hooks(hba)") == 1 and
                code.count("ufsf_unregister_hooks(hba)") == 3 and
                "ufs_samsung_register_hooks" not in code, "unexpected host hook lifecycle")
    if getattr(args, "esi", False):
        from ufs_esi_probe import prepare_esi
        prepare_esi(tmp, args, host)
    return [vendor / (name + ".c") for name in FEATURES]


def kcfi(ir, name, kind):
    lines = [line for line in ir.splitlines() if line.startswith(kind + " ") and "@" + name + "(" in line]
    require(len(lines) == 1, f"missing or ambiguous {kind} for {name}")
    ref = re.search(r"!kcfi_type !(\d+)", lines[0])
    require(ref, f"missing kCFI metadata for {name}")
    match = re.search(r"^!" + ref[1] + r" = !\{i32 (-?\d+)\}$", ir, re.M)
    require(match, f"bad kCFI type for {name}")
    return int(match[1]) & 0xffffffff


def check_types(core, adapter):
    key = kcfi(core, EXT, "define")
    require(kcfi(adapter, EXT, "declare") == key, "query declaration mismatch")
    target = kcfi(adapter, "ufsf_add_query_upiu_trace", "define")
    body = re.search(r"^define [^\n]*@ufshcd_exec_dev_cmd_traced\([^\n]*\n(.*?)^\}", core, re.M | re.S)
    require(body, "missing traced command body")
    calls = re.findall(r'call void %\w+\([^\n]*"kcfi"\(i32 (-?\d+)\)', body[1])
    require([int(i) & 0xffffffff for i in calls] == [target, target], "unexpected UPIU callbacks")
    print(f"IR kCFI: {EXT}={key:#010x}, both UPIU calls={target:#010x}")


def compile_core(tmp, ack, tools, cache):
    flags = cached_flags(cache, CORE / ".ufshcd.o.cmd")
    flags += ["-I" + str(ack / CORE), '-DKBUILD_MODFILE="drivers/ufs/core/ufshcd-core"',
              '-DKBUILD_MODNAME="ufshcd_core"', "-D__KBUILD_MODNAME=kmod_ufshcd_core",
              '-DKBUILD_BASENAME="ufshcd"']
    subprocess.run([tools / "clang", *flags, "-emit-llvm", "-c", "-o", tmp / "ufshcd.bc",
                    tmp / CORE / "ufshcd.c"], cwd=cache, check=True)
    symbols = run(tools / "llvm-nm", "--format=posix", tmp / "ufshcd.bc")
    for name in (EXT, "ufshcd_query_flag", "ufshcd_query_flag_retry"):
        require(re.search(rf"^{name} T ", symbols, re.M) and
                re.search(rf"^__export_symbol_{name} ", symbols, re.M), f"missing {name} in ACK IR")


def probe(tmp, args):
    ack = args.root / "common"
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    options = profile(args, cache)
    srcs = prepare(tmp, args)
    compile_core(tmp, ack, tools, cache)
    host = tmp / HOST
    flags = ["-DMODULE", "-I" + str(host), "-I" + str(host / "vendor")]
    flags += cached_flags(cache, "init/.main.o.cmd") + options
    defined, imports, _ = compile_module(tmp, cache, tools, flags, "ufs_qcom", srcs)
    require({"ufsf_query_flag_retry", "ufstw_get_dev_info", "ufshid_init", "ufsf_set_init_state",
             "__tracepoint_ufsfeature_upiu"} <= defined, "missing feature object or tracepoint")
    require({EXT, "ufshcd_query_flag_retry", "ufshcd_read_desc_param", "ufshcd_ahit_disable",
             "ufshcd_ahit_enable", "blk_mq_quiesce_tagset", "blk_mq_unquiesce_tagset"} <= imports,
            "missing TW, WB or HID path")
    if args.hooks:
        hooks = {"__tracepoint_android_vh_ufs_" + name
                 for name in ("prepare_command", "transfer_rsp_status", "update_sdev")}
        require(hooks | {"tracepoint_probe_unregister", "synchronize_rcu_tasks_trace",
                         "synchronize_rcu", "scsi_alloc_request", "blk_execute_rq"} <= imports,
                "missing UFS feature hook or request lifetime path")
        require({"ufsf_register_hooks", "ufsf_unregister_hooks"} <= defined,
                "missing UFS hook entry points")
        ir = run(tools / "llvm-dis", tmp / "ufsfeature.bc", "-o", "-")
        kernel = args.bin / "common/kernel_aarch64/vmlinux"
        for name in ("prepare_command", "transfer_rsp_status", "update_sdev"):
            fn = "__traceiter_android_vh_ufs_" + name
            asm = run(tools / "llvm-objdump", "--disassemble-symbols=" + fn, kernel)
            target = kcfi(ir, "ufsf_" + name, "define")
            require(f"<{fn}>:" in asm and call_words(asm) == [target], f"kCFI mismatch: {fn}")
            print(f"vmlinux -> candidate IR: {fn} = {target:#010x}")
    check_types(*(run(tools / "llvm-dis", tmp / (name + ".bc"), "-o", "-")
                  for name in ("ufshcd", "ufsfeature-mimic")))
    symvers = args.bin / "common/kernel_aarch64/Module.symvers"
    providers = {row.split()[1] for row in symvers.read_text().splitlines()}
    missing = imports - providers
    print("Vendor IR:", ", ".join(FEATURES), "with UFSTW_RESTORE_WB=y")
    print(f"{len(imports)} imports, {len(imports & providers)} in real symvers, {len(missing)} missing")
    print("Unresolved:", ", ".join(sorted(missing)) or "none")
    print("IR preflight only. No full host, ICE, DDK, CRC or hardware validation.")
    require(not missing - {EXT}, f"unexpected unresolved symbols {sorted(missing - {EXT})}")
    if args.esi:
        from ufs_esi_probe import probe_esi
        gaps = probe_esi(tmp, args, host, tools, cache, options, providers)
        require(not gaps - {"msm_minidump_enabled", "msm_minidump_add_region"},
                f"unexpected IPC imports: {sorted(gaps)}")
        missing |= gaps
        print("Unresolved across features, ESI and IPC:", ", ".join(sorted(missing)) or "none")
    if args.require_kmi:
        require(not missing, "DDK blocked by missing exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--esi", action="store_true", help="include hooks, ESI subset and IPC")
    parser.add_argument("--hooks", action="store_true", help="probe the host-scoped callbacks too")
    parser.add_argument("--require-kmi", action="store_true")
    args = parser.parse_args()
    args.hooks |= args.esi
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="ufs-probe.") as directory:
        probe(Path(directory), args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
