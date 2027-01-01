#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cross-check Oplus scheduling modules and a private copy of three ACK translation units."""

import argparse
from graphlib import TopologicalSorter
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from verify_gunyah import require, run
from walt_probe import WALT, cached_flags, check_inputs, compile_flags, compile_module, prepare_sources
from workspace import HERE


SA = "oplus_bsp_sched_assist"
EAS = "oplus_bsp_eas_opt"
FB = "oplus_bsp_frame_boost"
WALT_MODULE = "sched_walt"
TICK = "android_vh_account_process_tick_gran"
STORAGE = "android_task_vendor_data_size"
READY = "qcom_minidump_walt_ready"
MISSING = {STORAGE, "__tracepoint_" + TICK, "__tracepoint_android_rvh_place_entity", "sysctl_sched_latency"}
CORE = ("kernel/fork.c", "include/linux/sched/task.h",
        "kernel/sched/cputime.c", "kernel/sched/build_policy.c",
        "kernel/sched/vendor_hooks.c", "include/trace/hooks/sched.h")


def profile(args, cpu, cache):
    config = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text()
    kconfig = (cpu / "sched/Kconfig").read_text()
    gki = (cache / ".config").read_text().splitlines()
    for name in ("FAIR_GROUP_SCHED", "SCHED_HW_PRESSURE", "CPU_FREQ", "IRQ_TIME_ACCOUNTING",
                 "ARCH_WANTS_DYNAMIC_TASK_STRUCT", "GKI_DYNAMIC_TASK_STRUCT_SIZE"):
        require(f"CONFIG_{name}=y" in gki, f"missing GKI option {name}")
    enabled = dict(re.findall(r"^(CONFIG_\w+)=([ym])$", config, re.M))
    extra = ["CONFIG_LOCKING_PROTECT", "CONFIG_PCPU_RWSEM_LOCKING_PROTECT",
             "CONFIG_UAG_NONLINEAR_FREQ_CTL"]
    for key in extra + ["CONFIG_OPLUS_FEATURE_TICK_GRAN", "CONFIG_OPLUS_SYSTEM_KERNEL_QCOM"]:
        require(enabled.get(key) == "y", f"missing vendor option {key}")
    # The vendor fragment omits both bool defaults. Check their actual definitions.
    for name, value in (("OPLUS_SCHED_GROUP_OPT", "FAIR_GROUP_SCHED"),
                        ("OPLUS_FEATURE_SCHED_DDL", "y")):
        block = kconfig.split("config " + name + "\n")[1].split("\nconfig ")[0]
        key = "CONFIG_" + name
        require("\tdefault " + value + "\n" in block and key not in config,
                f"recheck Kconfig default for {key}")
        enabled[key] = "y"
        extra.append(key)
    return enabled, ["-D" + key + "=1" for key in extra]


def objects(makefile, module, enabled):
    names = []
    for line in makefile.splitlines():
        if not line.startswith(module + "-"):
            continue
        match = re.fullmatch(re.escape(module) + r"-(y|\$\((CONFIG_\w+)\))\s*[:+]=\s*(.*)", line)
        require(match, f"unexpected Makefile entry {line}")
        if match[2] and match[2] not in enabled:
            continue
        for obj in match[3].split():
            require(re.fullmatch(r"\w+\.o", obj) and obj not in names, f"bad object {obj}")
            names.append(obj)
    return [Path(name).with_suffix(".c") for name in names]


def prepare(tmp, args, cpu, enabled):
    modules = {WALT_MODULE: prepare_sources(tmp, args, cpu)}
    # Redirect both spellings of the vendor includes to the same patched copy.
    (tmp / "eas_opt").unlink()
    link = tmp / "kernel/oplus_cpu"
    link.unlink()
    (link / "sched").mkdir(parents=True)
    for sub, module, count in (("sched_assist", SA, 14), ("eas_opt", EAS, 3), ("frame_boost", FB, 6)):
        src = cpu / "sched" / sub
        if module != FB:
            (tmp / sub).mkdir()
            for f in src.glob("*.[ch]"):
                (tmp / sub / f.name).write_text(f.read_text())
        (link / "sched" / sub).symlink_to(tmp / sub, target_is_directory=True)
        files = objects((src / "Makefile").read_text(), module, enabled)
        require(len(files) == count, f"unexpected object list for {module}: {files}")
        modules[module] = [tmp / sub / f for f in files]
    (link / "sched/sched_tune").symlink_to(cpu / "sched/sched_tune", target_is_directory=True)
    for name in CORE:
        dest = tmp / "ack" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.root / "common" / name, dest)
    shutil.copyfile(HERE / "walt-minidump.h", tmp / "include/linux/walt-minidump.h")
    for name in ("sched-tick", "sched-assist", "eas", "walt-storage"):
        subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                        HERE / f"patches/{name}-probe.patch"], cwd=tmp, check=True)
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/walt-minidump.patch"], cwd=tmp, check=True)
    # WALT occupies the beginning of task_group vendor data. SA stores a
    # pointer at OPLUS_SG_IDX. Verify the two uses fit together on this ABI.
    with (tmp / WALT / "layout.c").open("a") as out:
        out.write('''#include <kernel/oplus_cpu/sched/sched_assist/sa_group.h>
#define TG_DATA (((struct task_group *)0)->android_vendor_data1)
static_assert(sizeof(struct walt_task_group) <= OPLUS_SG_IDX * sizeof(TG_DATA[0]));
static_assert(OPLUS_SG_IDX < ARRAY_SIZE(TG_DATA));
const unsigned long probe_sa_slot = OPLUS_SG_IDX * sizeof(TG_DATA[0]);
''')
    return modules


def check_core(tmp, cache, tools):
    # Compile the real aggregation unit. cputime.c is included by build_policy.c.
    # No vendor -D overrides, external module flags, changes to common, or KMI additions.
    for source in ("kernel/fork", "kernel/sched/build_policy", "kernel/sched/vendor_hooks"):
        name = Path(source).name
        flags = cached_flags(cache, Path(source).parent / f".{name}.o.cmd")
        macros = [f'-DKBUILD_MODFILE="{source}"', f'-DKBUILD_MODNAME="{name}"',
                  f'-D__KBUILD_MODNAME=kmod_{name}', f'-DKBUILD_BASENAME="{name}"']
        out = tmp / (name + ".bc")
        subprocess.run([tools / "clang", "-I" + str(tmp / "ack/include"), *flags, *macros,
                        "-emit-llvm", "-c", "-o", out, tmp / f"ack/{source}.c"],
                       cwd=cache, check=True)
        symbols = {tuple(row.split()[:2]) for row in
                   run(tools / "llvm-nm", "--format=posix", out).splitlines()}
        if name == "fork":
            require((STORAGE, "T") in symbols and ("__export_symbol_" + STORAGE, "t") in symbols,
                    "no candidate task size export")
            print(f"ACK candidate fork: {STORAGE} checked", flush=True)
            continue
        for prefix in ("__tracepoint_", "__traceiter_"):
            symbol = prefix + TICK
            if name == "build_policy":
                require((symbol, "U") in symbols, f"no call to {symbol}")
            else:
                require(("__export_symbol_" + symbol, "t") in symbols and
                        any(s == symbol and k in ("D", "T") for s, k in symbols),
                        f"missing candidate export {symbol}")
        print(f"ACK candidate {name}: {TICK} checked", flush=True)


def dependencies(results, providers):
    owners = {}
    for module, (defined, _, exports) in results.items():
        for symbol in sorted(exports):
            require(symbol in defined, f"{module} exports undefined {symbol}")
            require(symbol not in providers and symbol not in owners, f"duplicate export {symbol}")
            owners[symbol] = module
    graph = {name: set() for name in results}
    gaps = set()
    for module, (_, imports, _) in results.items():
        pending = imports - providers
        for symbol in sorted(pending):
            owner = owners.get(symbol)
            if owner:
                graph[module].add(owner)
            else:
                gaps.add(symbol)
            print(f"{module}\t{symbol}\t{owner or 'MISSING'}")
        print(f"{module}: {len(imports)} imports, {len(imports & providers)} in symvers, "
              f"{len(pending & owners.keys())} in other candidates, {len(pending - owners.keys())} missing")
    return tuple(TopologicalSorter(graph).static_order()), gaps


def probe(args, tmp):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    device = args.bin / "device/oneplus/sm8650"
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    enabled, extra = profile(args, cpu, cache)
    modules = prepare(tmp, args, cpu, enabled)
    flags = ["-I" + str(tmp / "ack/include")] + compile_flags(tmp, args, cache, device) + extra
    require(enabled.get("CONFIG_QCOM_MINIDUMP") == "m" and
            enabled.get("CONFIG_QCOM_MINIDUMP_PANIC_DUMP") == "y", "review WALT diagnostic selection")
    check_core(tmp, cache, tools)
    results = {}
    walt_flags = flags + ["-DCONFIG_QCOM_MINIDUMP_MODULE=1", "-DCONFIG_QCOM_MINIDUMP_PANIC_DUMP=1"]
    for name, srcs in modules.items():
        opts = walt_flags if name == WALT_MODULE else flags + ["-I" + str(srcs[0].parent)]
        results[name] = compile_module(tmp, cache, tools, opts, name, srcs)
        print(f"{name}: {len(srcs)} files, {len(results[name][2])} IR exports", flush=True)
    for module, required in ((SA, {"sa_set_cpu_capacity", "ta_task", "bg_task", "fg_task",
                                  "test_task_ux", "task_lb_count"}),
                             (EAS, {"oplus_scale_capacity", "real_cpu_cap", "oplus_cap_systrace_c"}),
                             (FB, {"sysctl_input_boost_enabled", "sysctl_slide_boost_enabled"})):
        require(required <= results[module][2], f"missing IR exports from {module}")
    require({"benchmark_init", "sched_assist_spread_tasks"} <= results[WALT_MODULE][0],
            "missing Oplus WALT objects")
    require({STORAGE, READY, "sa_set_cpu_capacity", "oplus_scale_capacity"} <= results[WALT_MODULE][1],
            "missing WALT capacity or storage consumers")
    from minidump_probe import probe as diagnose, timestamp_layout
    from ufs_probe import kcfi
    args_md = argparse.Namespace(**{**vars(args), "cases": False, "require_kmi": True})
    diagnostic_modules = {}
    layout = timestamp_layout(tmp, tools, cache, walt_flags, "scheduler")
    diagnostic, _ = diagnose(args_md, tmp, scheduler_layout=layout, modules=diagnostic_modules)
    require(diagnostic.get(READY) == "minidump", "missing WALT timestamp registration")
    caller = run(tools / "llvm-dis", tmp / "walt.bc", "-o", "-")
    target = run(tools / "llvm-dis", tmp / "minidump_log.bc", "-o", "-")
    key = kcfi(target, READY, "define")
    require(kcfi(caller, READY, "declare") == key, "WALT registration prototype mismatch")
    print(f"WALT -> minidump: {READY} = {key:#010x}")
    providers = set()
    for path in (args.bin / "common/kernel_aarch64/Module.symvers",
                 device / "smem/smem_Module.symvers", device / "socinfo/socinfo_Module.symvers"):
        providers.update(line.split()[1] for line in path.read_text().splitlines())
    # Keep the registration in the dependency graph, not in the GKI symbol set.
    results.update(diagnostic_modules)
    order, gaps = dependencies(results, providers)
    require(order.index("minidump") < order.index(WALT_MODULE) and
            tuple(m for m in order if m not in diagnostic_modules) == (SA, EAS, FB, WALT_MODULE),
            f"unexpected dependency order {order}")
    print("Candidate order:", " -> ".join(order))
    print("Unresolved against real symvers:", ", ".join(sorted(gaps)) or "none")
    print("IR only. No kernel rebuild, DDK link, modpost, CRC, boot or hardware validation.")
    require(not gaps - MISSING, f"unexpected unresolved symbols {sorted(gaps - MISSING)}")
    if args.require_kmi:
        require(not gaps, "DDK blocked by missing exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    parser.add_argument("--require-kmi", action="store_true", help="fail on known missing exports too")
    args = parser.parse_args()
    args.frame_boost = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="sched-probe.") as directory:
        probe(args, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
