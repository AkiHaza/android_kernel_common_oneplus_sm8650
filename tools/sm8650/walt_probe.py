#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measure WALT and Frame Boost layouts and external references without producing a .ko."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from verify_gunyah import require, run
from workspace import HERE, git, projects


WALT = Path("kernel/sched/walt")
HEADER = Path("include/linux/sched/walt.h")
PATCH = "patches-soc-repo/0001-houji-sm8650-soc-repo-purified-6.18.patch"
PATCH_SHA = "2e08f16056812a0b2433f3b2c76c3700f6481eae558108d94d60330fcc62a28f"
LAYOUT = """#include "walt.h"
const unsigned long probe_task = sizeof(struct task_struct);
const unsigned long probe_walt = sizeof(struct walt_task_struct);
const unsigned long probe_limit = CONFIG_GKI_TASK_STRUCT_VENDOR_SIZE_MAX;
const unsigned long probe_group = sizeof(struct walt_task_group);
const unsigned long probe_reserved = sizeof(((struct task_group *)0)->android_vendor_data1);
"""


def check_inputs(args):
    pins = {name: rev for name, rev, _, _ in projects()}
    for path, rev in (
        (args.root / "soc-repo", pins["soc-repo"]),
        (args.root / "common", pins["common"]),
        (args.msm61, "b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb"),
        (args.vendor, "c951f93ec63fbee49d468ee2f9d93ac0e807da67"),
        (args.houji, "8b3804eeb81ff9fb5e3ffe1d811d5f5088ae8ff1"),
    ):
        require(git(path, "rev-parse", "HEAD") == rev, f"unexpected revision: {path}")
        require(not git(path, "status", "--porcelain", "--untracked-files=no"),
                f"tracked changes: {path}")
    require((args.msm61 / WALT / "oem_sched").readlink() ==
            Path("../../oplus_cpu/misc/sched_assist"), "unrecognized oem_sched link")
    require((args.msm61 / "kernel/oplus_cpu").readlink() ==
            Path("../../../vendor/oplus/kernel/cpu"), "unrecognized oplus_cpu link")


def prepare_sources(tmp, args, cpu):
    soc = args.root / "soc-repo"
    dest = tmp / WALT
    shutil.copytree(soc / WALT, dest)
    (tmp / HEADER).parent.mkdir(parents=True)
    shutil.copyfile(soc / HEADER, tmp / HEADER)
    raw = (args.houji / PATCH).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PATCH_SHA, "unexpected reference patch")
    # Only WALT files from the reference. Exclude the slab-size heuristic:
    # allocator rounding cannot establish the configured task data area.
    chunks = re.split(r"(?=^diff --git )", raw.decode(), flags=re.M)
    parts = []
    for part in chunks:
        if part.startswith(("diff --git a/kernel/sched/walt/", f"diff --git a/{HEADER} ")):
            if part.startswith("diff --git a/kernel/sched/walt/walt.c "):
                part = re.sub(r"^@@ -6232,6 .*?(?=^@@ )", "", part, flags=re.M | re.S)
            parts.append(part)
    require(len(parts) == 18 and "ksize(current)" not in "".join(parts), "reference changed")
    subprocess.run(["git", "apply", "--no-index", "-"], cwd=tmp, input="".join(parts),
                   text=True, check=True)
    (dest / "oem_sched").mkdir()
    for src, out in ((args.msm61 / WALT, dest),
                     (cpu / "misc/sched_assist", dest / "oem_sched")):
        for name in (("benchmark_test.c", "benchmark_test.h") if out == dest
                     else ("oem_fair.c", "trace_oem_sched.h")):
            (out / name).write_text((src / name).read_text())
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/walt-probe.patch"], cwd=tmp, check=True)
    if args.frame_boost:
        fb = tmp / "frame_boost"
        fb.mkdir()
        for f in (cpu / "sched/frame_boost").glob("*.[ch]"):
            (fb / f.name).write_text(f.read_text())
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / "patches/frame-boost-probe.patch"], cwd=tmp, check=True)
        (tmp / "eas_opt").symlink_to(cpu / "sched/eas_opt", target_is_directory=True)
    (tmp / "kernel/oplus_cpu").symlink_to(cpu, target_is_directory=True)
    (dest / "layout.c").write_text(LAYOUT)
    module = (dest / "modules.bzl").read_text().split('name = "kernel/sched/walt/sched-walt",')[1]
    srcs = re.findall(r'"(kernel/sched/walt/[^"]+\.c)"', module.split("conditional_srcs")[0])
    require(len(set(srcs)) == len(srcs) == 24, "unexpected Qualcomm object list")
    return [tmp / f for f in srcs] + [dest / "oem_sched/oem_fair.c", dest / "benchmark_test.c"]


def cached_flags(cache, action):
    # Read the existing GKI action as data. Only invoke the fixed local clang.
    line = (cache / action).read_text().splitlines()[0]
    command = shlex.split(line.split(" := ", 1)[1])
    require(command[0] == "clang" and "--target=aarch64-linux-gnu" in command,
            "expected cached arm64 GKI command")
    flags = []
    for arg in command[1:]:
        if arg.startswith("-DKBUILD_"):
            break
        if arg.startswith(("-Wp,-MMD", "-Wa,", "-fprofile-sample-use=", "-fsplit-machine-functions",
                           "-fno-sample-profile-use-profi", "-mllvm", "-enable-fs-discriminator",
                           "-improved-fs-discriminator", "-gz=", "-Werror=unused-command-line-argument")):
            continue
        flags.append(arg)
    else:
        raise ValueError("missing Kbuild defines")
    require("-fsanitize=kcfi" in flags and "-Werror" in flags, "unexpected GKI flags")
    return flags


def compile_flags(tmp, args, cache, device):
    flags = ["-DMODULE", "-DCONFIG_SCHED_WALT_MODULE=1", "-DCONFIG_SCHED_WALT_NR_CPUS=8",
             "-I" + str(device / "pineapple_io_config/out_dir/include")]
    flags.extend(cached_flags(cache, "init/.main.o.cmd"))
    config = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text()
    for name, value in re.findall(r"^(CONFIG_OPLUS_\w+)=([ym])$", config, re.M):
        flags.append("-D" + name + ("_MODULE" if value == "m" else "") + "=1")
    for name in ("CONFIG_OPLUS_FEATURE_SCHED_ASSIST_MODULE", "CONFIG_OPLUS_BENCHMARK_CPU",
                 "CONFIG_OPLUS_FEATURE_SCHED_SPREAD", "CONFIG_OPLUS_FEATURE_FRAME_BOOST_MODULE"):
        require("-D" + name + "=1" in flags, f"missing {name}")
    soc = args.root / "soc-repo"
    package = args.root / "device/oneplus/sm8650"
    return (["-I" + str(package / f) for f in ("io_include", "overlay")] + flags +
            ["-I" + str(path) for path in (tmp, tmp / "include", tmp / WALT, args.root / "common",
                                          soc / "include", soc / "arch/arm64/include", soc)])


def probe(args, tmp):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    srcs = prepare_sources(tmp, args, cpu)
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    device = args.bin / "device/oneplus/sm8650"
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    flags = compile_flags(tmp, args, cache, device)
    inspect_module(tmp, args, cpu, device, cache, tools, flags, "sched_walt", srcs)
    if args.frame_boost:
        mk = (cpu / "sched/frame_boost/Makefile").read_text()
        row = next(line for line in mk.splitlines() if line.startswith("oplus_bsp_frame_boost-y"))
        sources = [tmp / "frame_boost" / (f + ".c") for f in re.findall(r"\b(\w+)\.o\b", row)]
        require(len(sources) == 6, "unexpected Frame Boost object list")
        flags = flags + ["-I" + str(tmp / "frame_boost")]
        inspect_module(tmp, args, cpu, device, cache, tools, flags,
                       "oplus_bsp_frame_boost", sources)


def compile_module(tmp, cache, tools, flags, module, srcs):
    defined, undefined, exports = set(), set(), set()
    probes = [tmp / WALT / "layout.c"] if module == "sched_walt" else []
    for src in probes + srcs:
        macros = [f'-DKBUILD_MODFILE="{module}"', f'-DKBUILD_MODNAME="{module}"',
                  f'-D__KBUILD_MODNAME=kmod_{module}',
                  '-DKBUILD_BASENAME="' + src.stem.replace("-", "_") + '"']
        layout = src.stem == "layout"
        output = tmp / (src.stem + (".ll" if layout else ".bc"))
        subprocess.run([tools / "clang", *flags, *macros, "-emit-llvm", "-S" if layout else "-c",
                        "-o", output, src], cwd=cache, check=True)
        if layout:
            sizes = {k: int(v) for k, v in re.findall(
                r"^@probe_(\w+) = .*?constant i64 (\d+)", output.read_text(), re.M)}
            require(sizes["walt"] <= sizes["limit"] and sizes["group"] <= sizes["reserved"],
                    f"insufficient space: {sizes}")
            print(f"Layout in bytes: {sizes}", flush=True)
            continue
        nm = run(tools / "llvm-nm", "--format=posix", output)
        for row in nm.splitlines():
            symbol, kind, *_ = row.split()
            if kind in ("U", "w", "v"):
                undefined.add(symbol)
            elif symbol.startswith("__export_symbol_"):
                exports.add(symbol.removeprefix("__export_symbol_"))
            elif kind.isupper():
                defined.add(symbol)
    return defined, undefined - defined - {"__this_module"}, exports


def inspect_module(tmp, args, cpu, device, cache, tools, flags, module, srcs):
    defined, imports, _ = compile_module(tmp, cache, tools, flags, module, srcs)

    # Count only already verified imports from this build, never stale bitcode.
    providers = {}
    for path in (args.bin / "common/kernel_aarch64/Module.symvers",
                 device / "smem/smem_Module.symvers", device / "socinfo/socinfo_Module.symvers"):
        for row in path.read_text().splitlines():
            _, symbol, owner, *_ = row.split()
            providers[symbol] = owner
    print(f"{module}: {len(srcs)} files, {len(imports)} external bitcode references, "
          f"{len(imports & providers.keys())} in symvers", flush=True)
    pending = imports - providers.keys()
    exports = {}
    for rel in ("sched/sched_assist/sa_fair.c", "sched/sched_assist/sa_sysfs.c",
                "sched/frame_boost/frame_sysctl.c", "sched/sched_assist/sa_common.c",
                "sched/eas_opt/oplus_cap.c"):
        for symbol in re.findall(r"^EXPORT_(?:PER_CPU_)?SYMBOL(?:_GPL)?\((\w+)\);",
                                 (cpu / rel).read_text(), re.M):
            exports[symbol] = rel
    for symbol in sorted(pending):
        print(f"{symbol}\t{exports.get(symbol, 'unresolved')}")
    print("IR probe only. No DDK link, module load, boot allocation or Oplus call paths verified.")
    require(not pending - exports.keys(), "unresolved symbols outside the Oplus provider list")
    if module == "sched_walt":
        require({"benchmark_init", "sched_assist_spread_tasks"} <= defined, "missing OEM objects")
        require({"task_lb_count", "sysctl_input_boost_enabled"} <= pending, "missing OEM imports")
    else:
        require({"sysctl_input_boost_enabled", "sysctl_slide_boost_enabled"} <= defined,
                "missing Frame Boost definitions")
        require({"real_cpu_cap", "fbg_migrate_task_callback"} <= pending, "missing frame imports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--frame-boost", action="store_true", help="also probe Frame Boost")
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="walt-probe.") as directory:
        probe(args, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
