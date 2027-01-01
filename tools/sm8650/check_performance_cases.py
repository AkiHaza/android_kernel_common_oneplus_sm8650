#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the pinned MSM performance and Qualcomm vendor SCMI implementations on the host."""

import argparse
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_sched_cases import extract
from waffle_performance import HERE, prepare


def cases(root, msm, tmp):
    dst = tmp / "performance"
    prepare(dst, msm)
    src = (dst / "msm_performance.c").read_text()
    hdr = (dst / "include/soc/qcom/msm_performance.h").read_text()
    vendor = (root / "device/oneplus/sm8650/power/drivers/firmware/arm_scmi/qcom_scmi_vendor.c").read_text()
    start = vendor.index("#define\tEXTENDED_MSG_ID")
    (tmp / "vendor-ops.h").write_text(vendor[start:vendor.index("static struct qcom_scmi_vendor_ops", start)])
    text = [hdr[hdr.index("#define SCMI_SPLH_ALGO_STR"):hdr.index("#endif", hdr.index("#define SCMI_SPLH"))]]
    for name in ("INIT", "PLH_MAX_WORDS", "PLH_MAX_ROWS", "PLH_MAX_PAIRS", "CPUCP_MIN_LOG_LEVEL",
                 "CPUCP_MAX_LOG_LEVEL", "POLL_INT"):
        text.append(re.search(r"^#define\s+" + name + r"\s+.+$", src, re.M)[0])
    for tag in ("enum cpu_clusters", "struct plh_state"):
        text.append(re.search("^" + tag + r" \{.*?^\};", src, re.M | re.S)[0])
    text.extend(extract(src, fn) for fn in ("plh_encode", "plh_update", "msm_perf_core_ctl_notify"))
    (tmp / "perf.inc").write_text("\n".join(text))
    exe = tmp / "perf"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / "performance_cases.c", "-o", exe], check=True)
    subprocess.run([exe], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "msm61"):
        parser.add_argument(key, type=lambda p: Path(p).resolve(strict=True))
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory() as tmp:
        cases(args.root, args.msm61, Path(tmp))
