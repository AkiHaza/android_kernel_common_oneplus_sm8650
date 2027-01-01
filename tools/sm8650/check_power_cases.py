#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the selected SCMI driver functions on the host, without loading a module."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from verify_gunyah import require
from workspace import HERE


def check(root):
    package = root / "device/oneplus/sm8650/power/drivers"
    core = root / "common/drivers/firmware/arm_scmi"
    header = (core / "common.h").read_text()
    bus = (core / "transports/mailbox.c").read_text()
    driver = (core / "driver.c").read_text()
    require(re.search(r"^#define\s+SCMI_SHMEM_MAX_PAYLOAD_SIZE\s+104$", header, re.M) and
            ".max_msg_size = SCMI_SHMEM_MAX_PAYLOAD_SIZE," in bus and
            "rx_size > info->desc->max_msg_size" in driver and
            "tx_size > info->desc->max_msg_size" in driver and
            "xfer->rx.len = rx_size ? : info->desc->max_msg_size;" in driver,
            "review ACK mailbox sizing")
    text = (package / "firmware/arm_scmi/qcom_scmi_vendor.c").read_text()
    start = text.index("#define\tEXTENDED_MSG_ID")
    stop = text.index("static struct qcom_scmi_vendor_ops", start)
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        (tmp / "vendor-ops.h").write_text(text[start:stop])
        exe = tmp / "scmi-cases"
        subprocess.run([root / "prebuilts/clang/host/linux-x86/clang-r596125/bin/clang",
                        "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-I", tmp,
                        HERE / "scmi_cases.c", "-o", exe], check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    try:
        check(parser.parse_args().root.resolve(strict=True))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
