#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the patched PJD110 scheduler functions with synthetic host inputs."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_sched_cases import extract
from sched_probe import HERE, WALT, check_inputs, prepare, profile, require
import waffle_sched


def check(args, tmp):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    enabled, _ = profile(args, cpu, cache)
    prepare(tmp, args, cpu, enabled)
    files = waffle_sched.prepare(tmp, args, cpu, enabled)
    require(all(p.is_file() for rows in files.values() for p in rows), "missing CPU source")
    config = (cache / ".config").read_text().splitlines()
    for name in ("CFS_BANDWIDTH", "FAIR_GROUP_SCHED", "SCHED_CLASS_EXT"):
        require(f"CONFIG_{name}=y" in config, f"review {name} cases")
    gov = tmp / "kernel/oplus_cpu/uad"
    em = (gov / "nonlinear_opp_cap.c").read_text()
    constants = (tmp / "include/linux/sched/walt.h").read_text()
    functions = [
        re.search(r"^#define MAX_CLUSTERS \d+$", constants, re.M)[0],
        re.search(r"^struct pd_capacity_info \{.*?^\};", em, re.M | re.S)[0],
        "static struct pd_capacity_info *pd_capacity_tbl;",
    ]
    # The host provides only the environment. Exercise the candidate algorithms.
    for path, names in (
        (tmp / "sched_assist/sa_oemdata.c", ("register_oemdata_hooks", "sa_oemdata_init")),
        (tmp / "sched_assist/sa_common.c", ("sa_boost_write", "sa_boost_read",
                                            "schedtune_task_boost", "sa_boost_util")),
        (tmp / "sched_assist/sched_assist.c", ("waffle_sa_status", "oplus_sched_assist_init")),
        (tmp / "frame_boost/frame_boost.c", ("waffle_fbg_status", "oplus_frame_boost_init")),
        (tmp / WALT / "walt.h", ("walt_fair_task",)),
        (tmp / WALT / "walt_cfs.c", ("waffle_can_pick",)),
        (tmp / WALT / "walt.c", ("walt_module_init", "walt_uag_ready", "walt_uag_limit",
                                  "update_cpu_capacity_helper", "walt_uag_soft_limit")),
        (gov / "nonlinear_opp_cap.c", ("free_capacity_table", "alloc_capacity_table",
                                        "init_capacity_table", "pd_get_cpu_freq",
                                        "pd_get_nr_caps", "pd_get_opp_capacity", "nlopp_arch_set_freq_scale",
                                        "nlopp_map_util_freq")),
        (gov / "cpufreq_uag_main.c", ("uag_opp_index", "get_next_freq")),
    ):
        text = path.read_text()
        functions.extend(extract(text, name) for name in names)
    (tmp / "functions.inc").write_text("\n".join(functions))
    out = tmp / "cases"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / "waffle_sched_cases.c", "-o", out],
                   check=True)
    subprocess.run([out], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    args.frame_boost = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="waffle-cases.") as tmp:
        check(args, Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
