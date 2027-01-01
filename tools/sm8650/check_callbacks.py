#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare selected ARM64 kCFI checks with the target words in actual modules.

Only accept the call sequences emitted by the pinned r596125 toolchain.
The caller -> callback mapping is from the pinned ACK and QMP ops tables.
"""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys

from verify_gunyah import require, run


def callback_word(module, name):
    rows = [s.split() for s in run("readelf", "-Ws", module).splitlines()]
    funcs = [r for r in rows if len(r) == 8 and r[3] == "FUNC" and r[7] == name]
    require(len(funcs) == 1, f"{module}: ambiguous or missing {name}")
    offset = int(funcs[0][1], 16)
    section = int(funcs[0][6])
    data = module.read_bytes()
    require(data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (1, 183),
            f"{module}: expected arm64 ELF relocatable")
    shoff, = struct.unpack_from("<Q", data, 40)
    size, count = struct.unpack_from("<HH", data, 58)
    require(size == 64 and 0 < section < count, f"{module}: invalid section index")
    flags, _, start, length = struct.unpack_from("<QQQQ", data, shoff + section * size + 8)
    require(flags & 4 and 4 <= offset < length and start + length <= len(data),
            f"{module}: bad function location for {name}")
    return struct.unpack_from("<I", data, start + offset - 4)[0]


def call_words(disassembly):
    # The ARM64 check loads the word just before the indirect target and
    # compares it with a type ID built from two 16-bit immediates.
    insns = re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+([^\n]+)", disassembly, re.M)
    words = []
    for i, insn in enumerate(insns):
        if not re.fullmatch(r"blr\s+x\d+", insn):
            continue
        block = " ".join(" ".join(s.split()) for s in insns[max(0, i - 6):i + 1])
        match = re.fullmatch(
            r"ldur w16, \[(x\d+), #-0x4\] movk w17, #(0x[0-9a-f]+) "
            r"movk w17, #(0x[0-9a-f]+), lsl #16 cmp w16, w17 "
            r"b\.eq 0x[0-9a-f]+(?: <[^>]*>)? brk #0x[0-9a-f]+ blr \1", block)
        require(match, f"unsupported indirect call sequence: {block}")
        words.append(int(match[2], 16) | int(match[3], 16) << 16)
    require(words, "no guarded indirect call found")
    return words


def compare(tool, caller, function, target, callbacks):
    output = run(tool, "--disassemble-symbols=" + function, caller)
    require(f"<{function}>:" in output, f"missing caller {function}")
    words = call_words(output)
    require(len(words) == len(callbacks), f"{function}: changed number of calls")
    for expected, name in zip(words, callbacks):
        actual = callback_word(target, name)
        require(actual == expected, f"{function} -> {name}: {expected:#010x} != {actual:#010x}")
        print(f"{function} -> {name} {actual:#010x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("bazel_bin", type=Path)
    args = parser.parse_args()
    tool = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin/llvm-objdump"
    device = args.bazel_bin / "device/oneplus/sm8650"
    compare(tool, args.bazel_bin / "common/kernel_aarch64/vmlinux",
            "__traceiter_android_rvh_before_do_sched_yield",
            device / "sched-penalty/sched-penalty.ko", ["penalty_before_yield"])

    phy = device / "phy-qcom-ufs/phy-qcom-ufs.ko"
    name = "phy-qcom-ufs-qmp-v4-pineapple"
    qmp = device / name / (name + ".ko")
    sites = {
        "calibrate": ["start_serdes", "is_pcs_ready"],
        "set_tx_lane_enable": ["set_tx_lane_enable"],
        "power_on": ["power_control", "power_control"],
        "power_off": ["power_control"],
        "ctrl_rx_linecfg": ["ctrl_rx_linecfg"],
        "get_tx_hs_equalizer": ["get_tx_hs_equalizer"],
        "dbg_register_dump": ["dbg_register_dump"],
        "dbg_register_save": ["dbg_register_save"],
    }
    for function, handlers in sites.items():
        compare(tool, phy, "ufs_qcom_phy_" + function, qmp,
                ["ufs_qcom_phy_qmp_v4_" + cb for cb in handlers])
    print("Selected call-site type IDs only. Runtime dispatch and behavior are untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
