#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Review missing SM8650 imports with pinned Kleaf tooling, without changing ACK or its lists."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from verify_gunyah import crc_table, require
from workspace import HERE, git, projects


POINT = "__tracepoint_"
ITER = "__traceiter_"
PLATFORM = "drivers/virt/gunyah/gunyah_platform_hooks.c"
PRESENT = {
    "gunyah_rm_register_platform_ops": PLATFORM,
    "gunyah_rm_unregister_platform_ops": PLATFORM,
    POINT + "android_rvh_place_entity": "kernel/sched/vendor_hooks.c",
    "sysctl_sched_latency": "kernel/sched/fair.c",
}
CANDIDATE = {
    POINT + "android_vh_account_process_tick_gran": "sched-tick-probe.patch",
    "android_task_vendor_data_size": "walt-storage-probe.patch",
    "ufshcd_query_flag_ext": "ufs-query-probe.patch",
    "ufshcd_set_variant_ioctl": "ufs-controller-probe.patch",
}


def paired(names):
    return set(names) | {ITER + n[len(POINT):] for n in names if n.startswith(POINT)}


def export_macro(name):
    if name.startswith(POINT):
        return f"EXPORT_TRACEPOINT_SYMBOL_GPL({name[len(POINT):]});"
    return f"EXPORT_SYMBOL_GPL({name});"


def lists(ack):
    manifest = (ack / "BUILD.bazel").read_text()
    group = manifest.split('name = "aarch64_additional_kmi_symbol_lists",', 1)[1].split("\n)", 1)[0]
    target = manifest.split('name = "kernel_aarch64",', 1)[1].split("\n)", 1)[0]
    require(all(line in target for line in (
        'additional_kmi_symbol_lists = [":aarch64_additional_kmi_symbol_lists"]',
        'kmi_symbol_list = "gki/aarch64/symbols/base"', 'abi_definition_stg = "gki/aarch64/abi.stg"',
        'kmi_enforced = True', 'kmi_symbol_list_strict_mode = True', 'trim_nonlisted_kmi = True')),
        "unexpected ACK KMI settings")
    names = ["base", *re.findall(r'"gki/aarch64/symbols/(\w+)"', group)]
    require(len(names) == len(set(names)) and {"oplus", "qcom"} <= set(names), "review symbol lists")
    return [ack / "gki/aarch64/symbols" / n for n in names]


def process(abi, tmp, inputs, tag, expect_error=False):
    output = tmp / tag
    result = subprocess.run([sys.executable, "-B", abi / "process_symbols.py",
                             "--in-dir", tmp, "--out-dir", tmp, "--out-file", tag, *inputs],
                            text=True, capture_output=True)
    if expect_error:
        require(result.returncode == 1 and "Missing symbols" in result.stderr and
                all(n in result.stderr for n in paired(PRESENT | CANDIDATE) if n.startswith(ITER)),
                f"tracepoint negative control failed: {result.stderr}")
        return
    require(result.returncode == 0, f"symbol review failed: {result.stderr}")
    return subprocess.check_output([sys.executable, "-B", abi / "flatten_symbol_list.py"],
                                   input=output.read_bytes())


def review(root, base, tmp):
    ack = root / "common"
    abi = root / "build/kernel/abi"
    pins = {name: rev for name, rev, _, _ in projects()}
    for project in ("common", "build/kernel"):
        require(git(root / project, "rev-parse", "HEAD") == pins[project] and
                not git(root / project, "status", "--porcelain", "--untracked-files=no"),
                f"unverified inputs: {project}")
    kernel = base / "common/kernel_aarch64"
    config = set((kernel / "kernel_aarch64_dot_config").read_text().splitlines())
    require({"CONFIG_TRIM_UNUSED_KSYMS=y", 'CONFIG_UNUSED_KSYMS_WHITELIST="abi_symbollist.raw"',
             "CONFIG_MODVERSIONS=y", "CONFIG_CFI=y"} <= config, "review live build configuration")
    built = (base / "common/kernel_aarch64_raw_kmi_symbol_list/abi_symbollist.raw").read_bytes()
    inputs = lists(ack)
    original = process(abi, tmp, inputs, "original")
    require(original == built, "Kleaf symbol inputs differ from built raw list")
    names = set(original.decode().splitlines())
    exports = crc_table((kernel / "Module.symvers").read_text())
    seen = {line.split()[2] for line in (kernel / "System.map").read_text().splitlines()
            if len(line.split()) >= 3}
    direct = set(PRESENT) | set(CANDIDATE)
    all_names = paired(direct)
    require(not (all_names & (names | exports.keys())), "reassess missing exports")
    require(all_names & seen == paired(PRESENT), "unexpected definitions in System.map")
    for sym, path in PRESENT.items():
        require(export_macro(sym) in (ack / path).read_text().splitlines(), f"missing export: {sym}")
    for sym, patch in CANDIDATE.items():
        require("+" + export_macro(sym) in (HERE / "patches" / patch).read_text().splitlines(),
                f"missing candidate: {sym}")
    trial = tmp / "sm8650-review"
    for label, symbols in (("direct", direct), ("paired", all_names)):
        trial.write_text("[abi_symbol_list]\n" + "".join(f"  {n}\n" for n in sorted(symbols)))
        result = process(abi, tmp, [*inputs, trial], label, expect_error=label == "direct")
        if label == "paired":
            require(result.decode().splitlines() == sorted(names | all_names), "unexpected list changes")
    print(f"Pinned Kleaf inputs: {len(inputs)} lists, {len(names)} symbols, byte-identical to built raw list")
    print(f"Negative control: direct-only list ({len(direct)} symbols) rejected for missing iterators")
    print(f"Paired trial: {len(all_names)} additions, {len(names | all_names)} total, no deletions")
    print("symbol\trole\tSystem.map\tModule.symvers\traw_list\torigin")
    for symbol in sorted(all_names):
        role = "import" if symbol in direct else "iterator"
        key = symbol.replace(ITER, POINT)
        origin = PRESENT.get(key) or "patches/" + CANDIDATE[key]
        print(f"{symbol}\t{role}\t{int(symbol in seen)}\t0\t0\t{origin}")
    print("List processing only. No baseline edit, build, STG comparison or ABI approval.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("bin", type=lambda p: Path(p).resolve(strict=True))
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory() as tmp:
        review(args.root, args.bin, Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
