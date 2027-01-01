#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the UFS candidate control paths with mocked host and device operations."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_sched_cases import extract
from ufs_probe import CORE, HERE, HOST, check_inputs, prepare, require


def check(args, tmp):
    args.hooks = True
    prepare(tmp, args)
    vendor = tmp / HOST / "vendor"
    core = (tmp / CORE / "ufshcd.c").read_text()
    adapter = (vendor / "ufsfeature-mimic.c").read_text()
    hid = (vendor / "ufshid.c").read_text()
    constants = []
    for src, name in ((core, "MASK_QUERY_UPIU_FLAG_LOC"), (adapter, "QUERY_REQ_RETRIES"),
                      (adapter, "QUERY_REQ_TIMEOUT"),
                      ((vendor / "ufsfeature.h").read_text(), "UFSFEATURE_SELECTOR")):
        row = re.search(r"^#define\s+" + name + r"\s+.*$", src, re.M)
        require(row, f"missing {name}")
        constants.append(row[0])
    funcs = [extract(core, name) for name in ("ufshcd_init_query", "ufshcd_exec_dev_cmd_traced",
                                             "ufshcd_query_flag_ext", "ufshcd_query_flag")]
    funcs.append(extract(adapter, "ufsf_query_flag_retry"))
    funcs.extend(extract(hid, name) for name in ("ufshid_set_ahit_block", "ufshid_hold_runtime_pm",
                                                "ufshid_release_runtime_pm", "ufshid_finish_trigger",
                                                "ufshid_trigger_off", "ufshid_trigger_on"))
    (tmp / "functions.inc").write_text("\n".join(constants + funcs))
    feature = (vendor / "ufsfeature.c").read_text()
    header = (vendor / "ufsfeature.h").read_text()
    hook = (vendor / "ufs-feature-hooks.h").read_text()
    hook_parts = ["#define READ_10 0x28"]
    for name in ("UFS_UPIU_MAX_GENERAL_LUN", "READ10_DEBUG_LBA", "READ10_DEBUG_LUN",
                 "OS_PAGE_SIZE", "IOCTL_DEV_CTX_MAX_SIZE"):
        row = re.search(r"^#define\s+" + name + r"\s+.*$", header, re.M)
        require(row, f"missing {name}")
        hook_parts.append(row[0])
    hook_parts.extend(extract(feature, name) for name in (
        "ufsf_is_valid_lun", "ufsf_execute_dev_ctx_req", "ufsf_change_lun"))
    hook_parts.extend(extract(hook, name) for name in (
        "ufsf_prepare_command", "ufsf_transfer_rsp_status", "ufsf_update_sdev",
        "ufsf_register_hooks", "ufsf_unregister_hooks"))
    (tmp / "hooks.inc").write_text("\n".join(hook_parts))
    esi = (HERE / "ufs-esi.h").read_text()
    functions = ("ufs_qcom_populate_available_cpus", "ufs_qcom_set_esi_affinity_hint",
                 "ufs_qcom_cpu_online", "ufs_qcom_free_esi_irqs", "ufs_qcom_exit_esi",
                 "ufs_qcom_config_esi")
    (tmp / "esi.inc").write_text("\n".join(extract(esi, name) for name in functions))
    for name in ("ufs_cases", "ufs_hook_cases", "ufs_esi_cases"):
        run_cases(name, tmp)


def run_cases(name, tmp):
    out = tmp / name
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / (name + ".c"), "-o", out],
                   check=True)
    subprocess.run([out], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "msm61"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    args = parser.parse_args()
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="ufs-cases.") as directory:
        check(args, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
