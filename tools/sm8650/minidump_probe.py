#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Follow UFS IPC imports through the SMEM minidump candidate and WALT layout."""

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_sched_cases import extract
from sched_probe import STORAGE, prepare, profile
from verify_gunyah import require
from walt_probe import cached_flags, check_inputs, compile_module
from workspace import HERE


SOC = Path("drivers/soc/qcom")
MD = ("minidump_log", "msm_minidump", "minidump_memory", "minidump_smem")
NEEDED = {"msm_minidump_enabled", "msm_minidump_add_region"}


def options(args, cache):
    cfg = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text()
    enabled = dict(re.findall(r"^CONFIG_(\w+)=(y|m|\d+)$", cfg, re.M))
    gki = (cache / ".config").read_text().splitlines()
    require({"CONFIG_ANDROID_DEBUG_KINFO=y", "CONFIG_GKI_DYNAMIC_TASK_STRUCT_SIZE=y",
             "CONFIG_MODVERSIONS=y", "CONFIG_TRIM_UNUSED_KSYMS=y"} <= set(gki),
            "missing Android kinfo, task storage or KMI configuration")
    for name in ("QCOM_DEBUG_SYMBOL", "QCOM_MINIDUMP", "QCOM_SMEM", "SCHED_WALT"):
        require(enabled.get(name) == "m", f"missing {name}")
    for name in ("PANIC_DUMP", "PANIC_CPU_CONTEXT", "PANIC_MEMORY_INFO", "FTRACE", "PSTORE"):
        require(enabled.get("QCOM_MINIDUMP_" + name) == "y", f"missing {name}")
    require(enabled.get("IPC_LOGGING") == "m" and enabled.get("IPC_LOG_MINIDUMP_BUFFERS") == "16"
            and "IPC_LOGGING_CDEV" not in enabled, "unexpected IPC profile")
    require(enabled.get("MINIDUMP_MAX_ENTRIES") == "200", "unexpected region budget")
    for tree in (args.msm61, args.root / "soc-repo"):
        kconfig = (tree / SOC / "Kconfig").read_text()
        smem = kconfig.split("\nconfig QCOM_MINIDUMP_SMEM\n", 1)
        require(len(smem) == 2 and "\tdefault y\n" in smem[1].split("\nconfig ")[0],
                "unexpected SMEM default")
    require("CONFIG_QCOM_MINIDUMP_SMEM" not in cfg and "QCOM_MINIDUMP_RM" not in enabled,
            "review the minidump transport")
    flags = ["-DCONFIG_QCOM_MINIDUMP_SMEM=1", "-DCONFIG_SCHED_WALT_NR_CPUS=8"]
    for key, value in enabled.items():
        if key.startswith(("MINIDUMP_", "QCOM_MINIDUMP", "QCOM_DMABUF_HEAPS", "QCOM_DEBUG_SYMBOL",
                           "QCOM_SMEM", "SCHED_WALT", "GUNYAH_DRIVERS", "IPC_LOGGING", "OPLUS_")) or \
                key in ("QCOM_DYN_MINIDUMP_STACK", "QCOM_VA_MINIDUMP"):
            name = key + ("_MODULE" if value == "m" else "")
            flags.append("-DCONFIG_" + name + "=" + ("1" if value in ("m", "y") else value))
    return flags


def prepare_md(args, tmp, cache):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    enabled, _ = profile(args, cpu, cache)
    # Use the same patched task.h and walt.h as the joint scheduler candidate.
    prepare(tmp, args, cpu, enabled)
    src = args.root / "soc-repo" / SOC
    manifest = (src / "modules.bzl").read_text().split('name = "drivers/soc/qcom/minidump",')[1]
    files = re.findall(r'"drivers/soc/qcom/(\w+)\.c"', manifest.split("deps =")[0])
    require(files == [*MD, "minidump_rm"], "unexpected Qualcomm minidump manifest")
    (tmp / SOC).mkdir(parents=True)
    for name in MD:
        shutil.copyfile(src / (name + ".c"), tmp / SOC / (name + ".c"))
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/minidump-probe.patch"], cwd=tmp, check=True)


def probe(args, tmp):
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    soc = args.root / "soc-repo"
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    prepare_md(args, tmp, cache)
    flags = ["-DMODULE", "-I" + str(tmp / "ack/include"), "-I" + str(tmp / "include")]
    flags += cached_flags(cache, "init/.main.o.cmd") + options(args, cache)
    flags += ["-I" + str(p) for p in (soc / "include", soc / "arch/arm64/include",
                                      soc / SOC, args.root / "common", soc)]
    providers = {}
    for path in (args.bin / "common/kernel_aarch64/Module.symvers",
                 args.bin / "device/oneplus/sm8650/smem/smem_Module.symvers"):
        for line in path.read_text().splitlines():
            _, symbol, owner, *_ = line.split()
            providers[symbol] = owner
    gaps = set()
    for module, files in (("debug_symbol", [soc / SOC / "debug_symbol.c"]),
                          ("minidump", [tmp / SOC / (n + ".c") for n in MD]),
                          ("qcom_ipc_logging", [soc / "kernel/trace" / (n + ".c")
                                                for n in ("ipc_logging", "ipc_logging_debug")])):
        extra = ["-DCONFIG_IPC_LOG_MINIDUMP_BUFFERS=16"] if module == "qcom_ipc_logging" else []
        defined, imports, exports = compile_module(tmp, cache, tools, flags + extra, module, files)
        require(not exports - defined and not exports & providers.keys(), f"bad exports for {module}")
        if module == "debug_symbol":
            require({"debug_symbol_lookup_name", "debug_symbol_available"} <= exports, "kinfo provider")
        if module == "minidump":
            require(NEEDED <= exports, "missing minidump provider")
            require({STORAGE, "dma_buf_iter_begin", "dma_buf_iter_next", "is_dma_buf_file",
                     "dma_buf_put", "qcom_smem_get"} <= imports, "missing MD feature or transport")
        if module == "qcom_ipc_logging":
            require(NEEDED <= imports and "ipc_log_string" in exports, "IPC edge missing")
        missing = imports - providers.keys()
        print(f"{module}: {len(files)} sources, {len(exports)} IR exports, {len(imports)} imports, "
              f"{len(imports) - len(missing)} resolved, missing {sorted(missing)}", flush=True)
        gaps |= missing
        providers.update(dict.fromkeys(exports, module))
    if args.cases:
        memory = (tmp / SOC / "minidump_memory.c").read_text()
        (tmp / "memory.inc").write_text(extract(memory, "dump_bufinfo") + "\n" +
                                        extract(memory, "md_dma_buf_info"))
        output = tmp / "md-cases"
        subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                        "-fno-sanitize-recover=all", "-I", tmp, HERE / "minidump_cases.c",
                        "-o", output], check=True)
        subprocess.run([output], check=True)
    print("IR comparison only. No debug data was read, no device access or DDK build.")
    require(not gaps - {STORAGE}, f"unexpected imports {sorted(gaps - {STORAGE})}")
    if args.require_kmi:
        require(not gaps, "DDK blocked by missing exports")
    return providers, gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("--cases", action="store_true", help="exercise DMA iteration on the host")
    parser.add_argument("--require-kmi", action="store_true")
    args = parser.parse_args()
    args.frame_boost = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="minidump-probe.") as directory:
        probe(args, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
