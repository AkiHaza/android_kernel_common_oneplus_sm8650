#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the six UFS host objects with built exports only. No candidate providers."""

import argparse
from collections import Counter
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_callbacks import callback_word
from fabric_ddk import SOURCES as FABRIC
from iommu_probe import SOURCES as IOMMU
from storage_ddk import SOURCES as STORAGE
from ufs_host_probe import EXT, IOCTL, flags_for, stage, verify_edges
from verify_gunyah import EARLY, PLATFORM, SOURCES, crc_table, register, require, run
from walt_probe import check_inputs, compile_module


# These six assembly functions have no C type prefix. Clang emits a direct bcmp
# declaration without !kcfi_type. Keep them out of the matched type count.
ASM = {"strlen", "strnlen", "strcmp", "strncmp", "__arch_copy_to_user", "__arch_copy_from_user"}
DIRECT = ASM | {"bcmp"}
PENDING = {EXT, IOCTL, "sched_set_boost"}


def providers(kernel, device):
    result = {}
    register(result, "vmlinux", crc_table((kernel / "Module.symvers").read_text()))
    for name in (*SOURCES, *PLATFORM, *EARLY, *STORAGE, *IOMMU, *FABRIC):
        module = device / name / (name + ".ko")
        table = crc_table((module.parent / (name + "_Module.symvers")).read_text())
        sections = run("readelf", "-SW", module).split()
        actual = crc_table(run("modprobe", "--show-exports", module)) if "__ksymtab" in sections else {}
        require(actual == table, f"{name}: wrong export table")
        register(result, name, actual)
    return result


def linked_imports(nm):
    # llvm-nm can emit both a reference from inline assembly and a definition
    # for the same tracepoint in a linked bitcode object.
    refs, definitions = set(), set()
    for line in nm.splitlines():
        name, kind, *_ = line.split()
        if kind in ("U", "w", "v"):
            refs.add(name)
        elif kind.isupper():
            definitions.add(name)
    return refs - definitions - {"__this_module"}


def declaration_types(ir):
    metadata = {k: int(v) & 0xffffffff for k, v in
                re.findall(r"^!(\d+) = !\{i32 (-?\d+)\}$", ir, re.M)}
    result = {}
    for key, name in re.findall(r"^declare .*?!kcfi_type !(\d+) .*?@(\w+)\(", ir, re.M):
        require(key in metadata and name not in result, f"invalid declaration: {name}")
        result[name] = metadata[key]
    return result


def check_direct(ir, name):
    marker = "@" + name
    uses = [row for row in ir.splitlines() if re.search(re.escape(marker) + r"\b", row)]
    calls = [row for row in uses if not row.startswith("declare ")]
    require(calls and len(uses) == len(calls) + 1 and
            all(row.count(marker) == 1 and re.search(r"\bcall\b[^@]*" + marker + r"\(", row)
                for row in calls), f"review non-direct use: {name}")


def check_assembly(root):
    lib = root / "common/arch/arm64/lib"
    for name in ASM:
        path = lib / (name.removeprefix("__arch_") + ".S")
        marker = (f"SYM_FUNC_START({name})" if name.startswith("__arch_")
                  else f"SYM_FUNC_ALIAS_WEAK({name}, __pi_{name})")
        require(marker in path.read_text().splitlines(), f"review assembly provider for {name}")


def kernel_types(kernel, names):
    # vmlinux is a linked AArch64 ET_DYN. Convert symbol VAs using the owning
    # section, unlike the section-relative offsets in the relocatable modules.
    rows = {}
    for row in run("readelf", "-Ws", kernel).splitlines():
        fields = row.split()
        if len(fields) == 8 and fields[7] in names and fields[4] in ("WEAK", "GLOBAL"):
            name = fields[7]
            require(name not in rows and fields[6].isdigit(), f"ambiguous vmlinux symbol: {name}")
            rows[name] = fields
    require(names == rows.keys(), f"missing kernel symbols: {sorted(names - rows.keys())}")
    types, objects = {}, set()
    with kernel.open("rb") as stream:
        head = stream.read(64)
        require(head[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", head, 16) == (3, 183),
                "expected pinned ARM64 vmlinux")
        offset, = struct.unpack_from("<Q", head, 40)
        size, count = struct.unpack_from("<HH", head, 58)
        require(size == 64 and offset + count * size <= kernel.stat().st_size, "invalid section table")
        for name, row in rows.items():
            idx = int(row[6])
            require(0 < idx < count, f"invalid section: {name}")
            if row[3] == "OBJECT":
                objects.add(name)
                continue
            require(row[3] == "FUNC", f"unexpected symbol kind: {name}")
            if name in DIRECT:
                continue
            stream.seek(offset + idx * size + 8)
            flags, addr, start, length = struct.unpack("<4Q", stream.read(32))
            rel = int(row[1], 16) - addr
            require(flags & 4 and 4 <= rel < length and start + length <= kernel.stat().st_size,
                    f"invalid code address: {name}")
            stream.seek(start + rel - 4)
            types[name], = struct.unpack("<I", stream.read(4))
    return types, objects


def compare(root, device, vmlinux, ir, imports, built):
    missing = imports - built.keys()
    known = imports - missing
    core = {s for s in known if built[s][0] == "vmlinux"}
    other = known - core
    declared = declaration_types(ir)
    actual, objects = kernel_types(vmlinux, core)
    require(DIRECT <= core - objects, "review direct call inventory")
    check_assembly(root)
    for name in sorted(DIRECT):
        check_direct(ir, name)
    require(not (objects & declared.keys()), "data imported as function")
    for sym in sorted(other):
        owner = built[sym][0]
        actual[sym] = callback_word(device / owner / (owner + ".ko"), sym)
    require(actual.keys() == known - objects - DIRECT, "incomplete function coverage")
    for sym, key in sorted(actual.items()):
        owner = built[sym][0]
        require(key == declared.get(sym), f"UFS prototype mismatch: {sym} in {owner}")
        print(f"Type {owner} {sym} {key:#010x}")
    for owner, count in sorted(Counter(built[s][0] for s in known).items()):
        print(f"Provider {owner}: {count}")
    print("Data exports (names only):", ", ".join(sorted(objects)))
    print("Direct calls without type comparison:", ", ".join(sorted(DIRECT)))
    print(f"Built exports: {len(known)}/{len(imports)} imports, {len(core)} kernel, {len(other)} module")
    print(f"Type matches: {len(actual)} functions. Name checks: {len(objects)} data symbols. "
          f"Direct use only: {len(DIRECT)} functions.")
    print("Missing from built outputs:", ", ".join(sorted(missing)) or "none", flush=True)
    require(missing <= PENDING, f"unexpected missing imports: {sorted(missing - PENDING)}")
    return missing


def probe(args, tmp):
    check_inputs(args)
    device = args.bin / "device/oneplus/sm8650"
    kernel = args.bin / "common/kernel_aarch64"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    files = stage(tmp, args)["ufs_qcom"]
    headers = args.root / "device/oneplus/sm8650/fabric/include"
    flags = flags_for(args, tmp, cache, device, diagnostic_headers=headers)
    flags.insert(1, "-I" + str(device / "pineapple_fabric_config/out_dir/include"))
    defined, imports, exports = compile_module(tmp, cache, tools, flags, "ufs_qcom", files)
    verify_edges("ufs_qcom", imports, exports)
    built = providers(kernel, device)
    require(exports <= defined and not exports & built.keys(), "unexpected host exports")
    linked = tmp / "host.bc"
    subprocess.run([tools / "llvm-link", *[tmp / (f.stem + ".bc") for f in files], "-o", linked],
                   check=True)
    nm = run(tools / "llvm-nm", "--format=posix", linked)
    require(linked_imports(nm) == imports, "linked UFS imports changed")
    ir = run(tools / "llvm-dis", linked, "-o", "-")
    missing = compare(args.root, device, kernel / "vmlinux", ir, imports, built)
    print("Candidate UFS consumer only. No host modpost, import CRCs, device access or loading.")
    if args.require_kmi:
        require(not missing, "DDK blocked by missing exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    parser.add_argument("--require-kmi", action="store_true")
    args = parser.parse_args()
    args.frame_boost = args.hooks = args.esi = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory(dir=args.root / "out", prefix="ufs-link.") as tmp:
        probe(args, Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
