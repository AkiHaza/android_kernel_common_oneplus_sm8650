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
    parser.add_argument("--storage", action="store_true", help="also check pineapple_storage")
    parser.add_argument("--iommu", action="store_true", help="also check pineapple_iommu")
    parser.add_argument("--fabric", action="store_true", help="also check pineapple_fabric")
    parser.add_argument("--power", action="store_true", help="check waffle_power")
    args = parser.parse_args()
    if args.power:
        args.fabric = True
    if args.fabric:
        args.iommu = True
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
    if args.storage or args.iommu:
        kernel = args.bazel_bin / "common/kernel_aarch64/vmlinux"
        for name, site, fn in (
                ("device_info", "platform_probe", "devinfo_probe"),
                ("device_info", "platform_remove", "devinfo_remove"),
                ("cmd-db", "platform_probe", "cmd_db_dev_probe"),
                ("gdsc-regulator", "platform_probe", "gdsc_probe"),
                ("tmecom-intf", "platform_probe", "tmecom_probe"),
                ("tmecom-intf", "platform_remove", "tmecom_remove"),
                ("tmecom-intf", "mbox_chan_received_data", "tmecom_receive_message"),
                ("icc-debug", "__traceiter_suspend_resume", "icc_debug_suspend_trace_probe"),
                ("debug-regulator", "__traceiter_suspend_resume", "regulator_debug_suspend_trace_probe")):
            compare(tool, kernel, site, device / name / (name + ".ko"), [fn])
        qti = device / "ufshcd-crypto-qti/ufshcd-crypto-qti.ko"
        for site, fn, count in (("blk_crypto_get_keyslot", "keyslot_program", 1),
                                ("blk_crypto_reprogram_all_keys", "keyslot_program", 1),
                                ("__blk_crypto_evict_key", "keyslot_evict", 2),
                                ("blk_crypto_derive_sw_secret", "derive_raw_secret", 1)):
            compare(tool, kernel, site, qti, ["ufshcd_crypto_qti_" + fn] * count)
    if args.iommu:
        from iommu_probe import verify_calls
        verify_calls(tool.parent, kernel, lambda mod, fn: callback_word(device / mod / (mod + ".ko"), fn))
    if args.fabric:
        for name, fn in (
                ("minidump", "minidump_smem_driver_probe"),
                ("crm", "crm_probe"),
                ("qcom_rpmh", "rpmh_rsc_probe"),
                ("icc-bcm-voter", "qcom_icc_bcm_voter_probe"),
                ("qnoc-pineapple", "qnoc_probe"),
                ("clk-dummy", "dummy_clk_probe"),
                ("clk-rpmh", "clk_rpmh_probe"),
                ("gcc-pineapple", "gcc_pineapple_probe"),
                ("tcsrcc-pineapple", "tcsr_cc_pineapple_probe"),
                ("camcc-pineapple", "cam_cc_pineapple_probe"),
                ("videocc-pineapple", "video_cc_pineapple_probe"),
                ("gpucc-pineapple", "gpu_cc_pineapple_probe"),
                ("dispcc-pineapple", "disp_cc_pineapple_probe"),
                ("debugcc-pineapple", "clk_debug_pineapple_probe")):
            compare(tool, kernel, "platform_probe", device / name / (name + ".ko"), [fn])
        # qnoc-pineapple takes its remove callback directly from icc-rpmh.
        for name, fn in (("icc-bcm-voter", "qcom_icc_bcm_voter_remove"),
                         ("icc-rpmh", "qcom_icc_rpmh_remove"), ("clk-dummy", "dummy_clk_remove")):
            compare(tool, kernel, "platform_remove", device / name / (name + ".ko"), [fn])
        for site, fn in (
                ("sched_switch", "md_current_stack_notifer"),
                ("android_vh_ipi_stop", "md_ipi_stop"),
                ("android_vh_ftrace_oops_enter", "md_trace_oops_enter"),
                ("android_vh_ftrace_oops_exit", "md_trace_oops_exit"),
                ("android_vh_ftrace_format_check", "md_update_trace_fmt"),
                ("android_vh_ftrace_dump_buffer", "md_dump_trace_buf")):
            compare(tool, kernel, "__traceiter_" + site, device / "minidump/minidump.ko", [fn])
    if args.power:
        from power_checks import check_callbacks
        check_callbacks(tool, kernel, device)
    print("Selected call-site type IDs only. Runtime dispatch and behavior are untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
