#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Recompile the affected GKI objects in isolation and review their DWARF versions."""

import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import kmi_review as kmi
import sched_probe as sched
import ufs_host_probe as ufs
from verify_gunyah import crc_table, require, run
from workspace import HERE

LIB = "drivers/firmware/efi/libstub/lib.a"
LD = "-EL -maarch64elf -z norelro --fatal-warnings --compress-debug-sections=zstd -z noexecstack"
FINAL = ("--no-undefined -X --pic-veneer -shared -Bsymbolic -z notext --no-apply-dynamic-relocs "
         "--fix-cortex-a53-843419 --build-id=sha1 --pack-dyn-relocs=relr --orphan-handling=error")
TASK_HEADER = "include/linux/sched/android_task_data.h"
HOOK_HEADER = "include/trace/hooks/sched.h"
UFS_HEADER = "drivers/ufs/core/ufshcd-priv.h"
SCK = "__SCK__tp_func_" + sched.TICK
NEW = kmi.paired(kmi.CANDIDATE)
ADDITIONS = NEW | kmi.paired(kmi.PRESENT)
EXPECTED = {
    "kernel/fork.o": {sched.STORAGE},
    "kernel/sched/vendor_hooks.o": {kmi.POINT + sched.TICK, kmi.ITER + sched.TICK, SCK},
    "drivers/ufs/core/ufshcd.o": {ufs.IOCTL, ufs.EXT},
}


def materialize(args, tmp, cache):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    enabled, extra = sched.profile(args, cpu, cache)
    sc, host = tmp / "scheduler", tmp / "host"
    sc.mkdir()
    host.mkdir()
    files = sched.prepare(sc, args, cpu, enabled)
    files["ufs_qcom"] = ufs.stage(host, args)["ufs_qcom"]
    tree = sc / "ack"
    # Keep the host-only overlay and the vendor include flags out of GKI.
    shutil.copytree(host / ufs.CORE, tree / ufs.CORE)
    (tree / "init").mkdir()
    shutil.copyfile(args.root / "common/init/main.c", tree / "init/main.c")
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/waffle-task-default.patch"], cwd=tree, check=True)
    require(not (tree / "include/linux/sched/task.h").exists(), "unexpected common task header edit")
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    flags = sched.compile_flags(sc, args, cache, args.bin / "device/oneplus/sm8650") + extra
    flags += ["-DCONFIG_QCOM_MINIDUMP_MODULE=1", "-DCONFIG_QCOM_MINIDUMP_PANIC_DUMP=1"]
    layout = sc / "layout.ll"
    subprocess.run([tools / "clang", "-I" + str(tree / "include"), *flags,
                    '-DKBUILD_MODFILE="sched_walt"', '-DKBUILD_MODNAME="sched_walt"',
                    '-D__KBUILD_MODNAME=kmod_sched_walt', '-DKBUILD_BASENAME="layout"',
                    "-emit-llvm", "-S", "-o", layout, sc / sched.WALT / "layout.c"],
                   cwd=cache, check=True)
    sizes = {k: int(v) for k, v in re.findall(
        r"^@probe_(\w+) = .*?constant i64 (\d+)", layout.read_text(), re.M)}
    task_profile(tree, args.root / "common", sizes)
    return tree, files


def ordered(text, *tokens):
    start = 0
    for token in tokens:
        at = text.find(token, start)
        require(at >= 0, f"missing or out of order: {token}")
        start = at + len(token)


def task_profile(tree, ack, sizes):
    init = (tree / "init/main.c").read_text()
    default = int(re.search(r"waffle_walt_bytes = (\d+) ", init)[1])
    require(default == sizes["walt"] <= sizes["limit"] and default % 8 == sizes["task"] % 8 == 0,
            f"review task tail: {sizes}, default={default}")
    ordered(init, "sizeof(struct task_struct) + waffle_walt_bytes;", "size = memparse(str, &str);",
            "size > CONFIG_GKI_TASK_STRUCT_VENDOR_SIZE_MAX", "sizeof(struct task_struct) + size;",
            'early_param("android_arch_task_struct_size", task_struct_vendor_size_setup);',
            "setup_arch_task_struct_size();", "setup_arch(&command_line);", "setup_boot_config();",
            "parse_early_param();", "fork_init();")
    ordered((ack / "arch/arm64/kernel/setup.c").read_text(), "setup_arch(char **cmdline_p)",
            "parse_early_param();")
    ordered((ack / "include/linux/sched/task.h").read_text(), "if (p == &init_task)",
            "return &vendor_data_pad[0];", "return p + 1;", "android_init_dynamic_vendor_data(",
            "memset((void *)android_task_vendor_data(p), 0x0,", "arch_task_struct_size - sizeof")
    ordered((tree / "kernel/fork.c").read_text(), 'kmem_cache_create_usercopy("task_struct",',
            "arch_task_struct_size, align,", "task_vendor_bytes = arch_task_struct_size - sizeof",
            "android_init_dynamic_vendor_data(tsk);", "trace_android_vh_dup_task_struct(tsk, orig);")
    print(f"waffle default request: {sizes['task']} + {default} = {sizes['task'] + default} bytes. "
          "Early command line may override. No device measurement.", flush=True)


def affected(cache, ack):
    # Include dependents of the two changed headers, including aggregate C units.
    hits = {key: set() for key in (HOOK_HEADER, UFS_HEADER, "kernel/sched/cputime.c",
                                   "include/linux/sched/task.h")}
    paths = {key: str(ack / key).encode() + b" " for key in hits}
    for cmd in cache.rglob(".*.o.cmd"):
        data = cmd.read_bytes()
        for key, path in paths.items():
            if path in data:
                hits[key].add(str(cmd.relative_to(cache).with_name(cmd.name[1:-4])))
    require(hits["kernel/sched/cputime.c"] == {"kernel/sched/build_policy.o"},
            "unexpected cputime aggregation")
    require(len(hits[HOOK_HEADER]) == 12 and len(hits[UFS_HEADER]) == 6, "header consumers changed")
    selected = hits[HOOK_HEADER] | hits[UFS_HEADER] | {"init/main.o", kmi.PLATFORM[:-1] + "o"}
    require(EXPECTED.keys() <= selected and selected <= set((cache / ".vmlinux.objs").read_text().split()),
            "unexpected GKI object membership")
    print(f"Cached dependents: task.h (untouched) {len(hits['include/linux/sched/task.h'])}, "
          f"sched hooks {len(hits[HOOK_HEADER])}, UFS private {len(hits[UFS_HEADER])}")
    return sorted(selected)


def versions(data):
    rows = [line.split()[1:] for line in data.splitlines() if line.startswith("#SYMVER ")]
    result = {}
    for symbol, value in rows:
        require(symbol not in result and re.fullmatch(r"0x[0-9a-f]{8}", value),
                f"bad version record for {symbol}")
        result[symbol] = int(value, 16)
    return result


def compare_versions(name, old, new, exported):
    changed = {sym for sym in old if old[sym] != new.get(sym)}
    require(not changed, f"{name}: removed or changed CRC: {sorted(changed)}")
    added = new.keys() - old.keys()
    require(added == EXPECTED.get(name, set()), f"{name}: unexpected new exports: {sorted(added)}")
    require(all(new[s] == exported[s] for s in new.keys() & exported.keys()),
            f"{name}: CRC differs from built Module.symvers")
    return added


def command_file(obj):
    return obj.with_name("." + obj.name + ".cmd")


def compile_one(cache, tree, ack, out, tools, name, exported):
    orig = (cache / command_file(Path(name))).read_text()
    order = shlex.split(orig.splitlines()[0].split(" := ", 1)[1])
    rel = Path(name).with_suffix(".c")
    require(order[0] == "clang" and order[-4:] == ["-c", "-o", name, str(ack / rel)],
            f"unexpected cc command: {name}")
    opts = [s for s in order[1:-4] if not s.startswith("-Wp,-MMD,")]
    require({"--target=aarch64-linux-gnu", "-g", "-gdwarf-5", "-gz=zstd", "-Werror",
             "-fsanitize=kcfi", "-fsanitize-cfi-icall-experimental-normalize-integers"} <= set(opts),
            f"unexpected GKI flags: {name}")
    src, obj = tree / rel, out / name
    src.parent.mkdir(parents=True, exist_ok=True)
    obj.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        shutil.copyfile(ack / rel, src)
    deps = obj.with_suffix(".d")
    subprocess.run([tools / "clang", "-I" + str(tree / "include"), *opts,
                    "-I" + str((ack / rel).parent), "-MMD", "-MF", deps, "-c", "-o", obj, src],
                   cwd=cache, check=True)
    used = deps.read_text()
    for path in (HOOK_HEADER, UFS_HEADER, "kernel/sched/cputime.c"):
        if str(ack / path) in orig:
            require(str(tree / path) in used and str(ack / path) not in used,
                    f"{name}: staged input not used: {path}")
    if name == "kernel/fork.o":
        require(str(tree / TASK_HEADER) in used, "missing task declaration")
    symbols = run(tools / "llvm-nm", obj)
    markers = re.findall(r" __export_symbol_(\S+)$", symbols, re.M)
    require(len(markers) == len(set(markers)), f"duplicate export in {name}")
    result = ""
    if markers:
        result = subprocess.check_output([cache / "scripts/gendwarfksyms/gendwarfksyms",
                                          "--stable", obj], text=True, input="\n".join(markers) + "\n")
    before, after = versions(orig), versions(result)
    require(after.keys() == set(markers), f"incomplete DWARF versions: {name}")
    new = compare_versions(name, before, after, exported)
    if name == "kernel/sched/build_policy.o":
        require(" U " + kmi.POINT + sched.TICK in symbols, "missing call to tick hook")
    # modpost scans only the #SYMVER records here. Never copy old CRCs for replayed objects.
    command_file(obj).write_text("\n" + result)
    print(f"{name}: {len(before)} existing CRCs unchanged, {len(new)} new markers", flush=True)
    return after


def compile_all(args, tmp):
    sched.check_inputs(args)
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    ack, kernel = args.root / "common", args.bin / "common/kernel_aarch64"
    for src, dst in ((".config", "kernel_aarch64_dot_config"), ("Module.symvers", "Module.symvers")):
        require((cache / src).read_bytes() == (kernel / dst).read_bytes(), f"stale cache: {src}")
    require('declare -x KBUILD_GENDWARFKSYMS_STABLE="1"' in
            (args.bin / "common/kernel_aarch64_env.sh").read_text(), "review DWARF command")
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    kmi.review(args.root, args.bin, tmp)
    tree, files = materialize(args, tmp, cache)
    out = tmp / "objects"
    out.mkdir()
    exported = crc_table((kernel / "Module.symvers").read_text())
    all_crcs = {}
    objects = affected(cache, ack)
    for name in objects:
        result = compile_one(cache, tree, ack, out, tools, name, exported)
        require(not all_crcs.keys() & result.keys(), f"duplicate CRC provider: {name}")
        all_crcs.update(result)
    require(ADDITIONS <= all_crcs.keys(), f"missing CRCs: {sorted(ADDITIONS - all_crcs.keys())}")
    for symbol in sorted(ADDITIONS | {SCK}):
        print(f"{symbol}\t{all_crcs[symbol]:#010x}\t" + ("trim" if symbol == SCK else "candidate"))
    print(f"{len(objects)} objects, {len(all_crcs) - len(NEW) - 1} unchanged pre-trim CRCs, "
          f"{len(exported.keys() & all_crcs.keys())} matched current exports.", flush=True)
    return out, cache, tools, objects, all_crcs, files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    args.frame_boost = args.hooks = args.esi = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory(dir=args.root / "out", prefix="core-probe.") as tmp:
        compile_all(args, Path(tmp))
        print("Object checks only. No linked kernel, modpost, ABI approval or device access.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
