#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated modpost and first-pass ELF ABI review using the pinned GKI build cache."""

import argparse
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from core_probe import ADDITIONS, FINAL, LD, LIB, SCK, command_file, compile_all
from verify_gunyah import crc_table, require


MODPOST = ("-M -m -b -x -E -o Module.symvers -T modules.order -v g9a2b741e3933 "
           "-t -u abi_symbollist.raw -p protected_module_names_list vmlinux.o")


def saved(cache, name):
    return shlex.split((cache / name).read_text().splitlines()[0].split(" := ", 1)[1])


def inputs(cache, out, objects):
    """Only share files that ld and modpost read. All generated files are private."""
    def link(path):
        dest = out / path
        require(not path.is_absolute() and ".." not in path.parts, f"invalid cache member {path}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_symlink():
            require(not dest.exists(), f"refusing to replace {dest}")
            dest.symlink_to((cache / path).resolve(strict=True))

    builtins = (cache / ".vmlinux.objs").read_text().splitlines()
    modules = (cache / "modules.order").read_text().splitlines()
    require(len(builtins) == len(set(builtins)) and set(objects) <= set(builtins),
            "unexpected vmlinux member set")
    require(len(modules) == len(set(modules)) == 112, "GKI module selection changed")
    for path in (".vmlinux.objs", "modules.order", "protected_module_names_list"):
        link(Path(path))
    # Thin archives must resolve against the private output tree.
    for path in ("vmlinux.a", LIB):
        require((cache / path).read_bytes()[:8] == b"!<thin>\n", f"unexpected archive: {path}")
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cache / path, out / path)
    for name in builtins:
        if name not in objects:
            link(Path(name))
            link(command_file(Path(name)))
    for name in modules:
        link(Path(name))
        mod = Path(name).with_suffix(".mod")
        link(mod)
        for src in (cache / mod).read_text().splitlines():
            link(command_file(Path(os.path.normpath(src))))
    print(f"Link inputs: {len(objects)} replayed and {len(builtins) - len(objects)} cached objects, "
          f"{len(modules)} original GKI modules.", flush=True)


def check_table(before, after, crcs):
    old, new = crc_table(before), crc_table(after)
    require(new.keys() - old.keys() == ADDITIONS and SCK not in new, "unexpected trimmed export set")
    require(set(before.splitlines()) <= set(after.splitlines()), "lost or changed baseline exports")
    for line in after.splitlines():
        crc, name, *info = line.rstrip().split("\t")
        if name in ADDITIONS:
            require(info == ["vmlinux", "EXPORT_SYMBOL_GPL"] and int(crc, 16) == crcs[name],
                    f"wrong owner, license, namespace or CRC: {name}")
    return len(old), len(new)


def modpost(args, out, cache, tools, objects, crcs):
    abi = args.root / "build/kernel/abi"
    inputs(cache, out, objects)
    cmd = ["ld.lld", *LD.split(), "-r", "-o", "vmlinux.o", "--whole-archive", "vmlinux.a",
           "--no-whole-archive", "--start-group", "./" + LIB, "--end-group"]
    require(saved(cache, ".vmlinux.o.cmd") == cmd, "review relocatable link")
    require(saved(cache, ".Module.symvers.cmd") == ["./scripts/mod/modpost", *MODPOST.split()],
            "review modpost settings")
    raw = subprocess.check_output([sys.executable, "-B", abi / "flatten_symbol_list.py"],
                                  input=(out.parent / "paired").read_bytes())
    original = set((cache / "abi_symbollist.raw").read_text().splitlines())
    require(raw.decode().splitlines() == sorted(original | ADDITIONS), "wrong raw symbol list")
    (out / "abi_symbollist.raw").write_bytes(raw)
    subprocess.run([tools / cmd[0], "--threads=2", *cmd[1:]], cwd=out, check=True)
    subprocess.run([cache / "scripts/mod/modpost", *MODPOST.split()], cwd=out, check=True)
    table = (out / "Module.symvers").read_text()
    old, new = check_table((cache / "Module.symvers").read_text(), table, crcs)
    owners = sorted({row.split()[2] for row in table.splitlines()})
    subprocess.run([sys.executable, "-B", abi / "verify_ksymtab.py",
                    "--raw-kmi-symbol-list", "abi_symbollist.raw", "--symvers-file",
                    "Module.symvers", "--objects", *owners], cwd=out, check=True)
    print(f"modpost: {old} baseline records intact, {new} total. Strict list {len(raw.splitlines())}. "
          "Static-call key trimmed.", flush=True)


def link_first_pass(out, cache, tools):
    # Reproduce the first ELF link (input to BTF generation) for DWARF only.
    # Do not use any addresses from a previous kernel's generated kallsyms/BTF.
    opts = saved(cache, "..vmlinux.export.o.cmd")
    require(opts[0] == "clang" and opts[-4:] ==
            ["-c", "-o", ".vmlinux.export.o", ".vmlinux.export.c"], "review ksymtab build")
    ccflags = [s for s in opts[1:-4] if not s.startswith("-Wp,-MMD,")]
    subprocess.run([tools / "clang", *ccflags, "-c", "-o", out / ".vmlinux.export.o",
                    out / ".vmlinux.export.c"], cwd=cache, check=True)
    link = saved(cache, ".vmlinux.unstripped.cmd")
    require(link[0].endswith("/scripts/link-vmlinux.sh") and link[1:4] ==
            ["ld.lld", LD.replace("-EL ", "-EL  "), FINAL], "review final link")
    require((cache / ".tmp_vmlinux0.syms").stat().st_size == 0, "unexpected initial kallsyms")
    elf = out / "abi-only.elf"
    subprocess.run([tools / "ld.lld", "--threads=2", *LD.split(), *FINAL.split(),
                    "--script=" + str(cache / "arch/arm64/kernel/vmlinux.lds"), "-o", elf,
                    "--whole-archive", "vmlinux.a", ".vmlinux.export.o",
                    cache / "init/version-timestamp.o", "--no-whole-archive", "--start-group",
                    LIB, "--end-group", cache / ".tmp_vmlinux0.kallsyms.o"], cwd=out, check=True)
    return elf


def check_abi(args, out, cache, elf, report):
    tools = args.root / "prebuilts/kernel-build-tools/linux_musl-x86/bin"
    reference = args.root / "common/gki/aarch64/abi.stg"
    modules = sorted(cache.rglob("*.ko"))
    require(len(modules) == 112, "expected 112 unstripped GKI modules")
    full = out / "full.stg"
    subprocess.run([tools / "stg", "--files", "*.h", "--output", full,
                    "--elf", elf, *modules], check=True)
    for label in ("original", "paired"):
        # stg expects the combined sectioned file, not abi_symbollist.raw.
        filtered = out / (label + ".stg")
        subprocess.run([tools / "stg", "--symbols", ":" + str(out.parent / label),
                        "--output", filtered, "--stg", full], check=True)
        diff = report / (label + ".diff")
        result = subprocess.run([tools / "stgdiff", "--stg", reference, filtered,
                                 "--format", "short", "--output", diff])
        count = filtered.read_text().count("elf_symbol {")
        print(f"{label}: {count} symbols, stgdiff returned {result.returncode}", flush=True)
        if label == "original":
            require(not result.returncode and not diff.stat().st_size and
                    filtered.read_bytes() == reference.read_bytes(), "existing ABI changed")
        else:
            check_diff(result.returncode, diff.read_text())
            shutil.copyfile(filtered, report / "candidate.stg")
    print("The expanded ABI differs from ACK. The reviewed additions are not an upstream approval.")


def check_diff(code, text):
    require(code == 4, f"expected an explicit ABI difference, got {code}")
    expected = Path(__file__).with_name("core-abi.expected").read_text()
    require(text.rstrip("\n") == expected.rstrip("\n"), "unexpected ABI changes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    parser.add_argument("--report", required=True, type=Path, help="new directory outside the source trees")
    parser.add_argument("--modules", action="store_true", help="also build and verify the six Kbuild candidates")
    parser.add_argument("--power", action="store_true", help="include waffle_power in the six-module check")
    parser.add_argument("--waffle-sched", action="store_true", help="include the 12 additional PJD110 CPU modules")
    parser.add_argument("--waffle-perf", action="store_true", help="also include msm_performance")
    parser.add_argument("--waffle-cooling", action="store_true", help="include thermal_pause and cpu_hotplug")
    parser.add_argument("--waffle-sensors", action="store_true", help="include TSENS, BCL and thermal history")
    args = parser.parse_args()
    if args.waffle_sensors:
        args.waffle_cooling = True
    if args.waffle_cooling:
        args.waffle_perf = True
    if args.waffle_perf:
        args.waffle_sched = True
    if args.waffle_sched:
        args.power = True
    if args.power:
        args.modules = True
    args.frame_boost = args.hooks = args.esi = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    report = args.report.resolve()
    report.mkdir()
    with TemporaryDirectory(dir=args.root / "out", prefix="core-abi.") as directory:
        tmp = Path(directory)
        out, cache, tools, objects, crcs, files = compile_all(args, tmp)
        modpost(args, out, cache, tools, objects, crcs)
        elf = link_first_pass(out, cache, tools)
        check_abi(args, out, cache, elf, report)
        for name in ("Module.symvers", "abi_symbollist.raw"):
            shutil.copyfile(out / name, report / name)
        shutil.copyfile(tmp / "sm8650-review", report / "sm8650.symbols")
        if args.modules:
            from core_modules import candidates
            candidates(args, out, cache, tools, elf, files, report)
    print("Offline candidate only. No Kleaf release, boot image, signing or device load.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
