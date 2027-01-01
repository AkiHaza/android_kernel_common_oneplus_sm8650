#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the candidate functions in an isolated host harness, without loading modules."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from sched_probe import HERE, WALT, check_inputs, prepare, profile, require


def extract(text, name):
    hits = re.findall(r"^(?:static )?[\w ]+ " + name + r"\([^;{}]*\)\n\{\n.*?^\}\n",
                      text, re.S | re.M)
    require(len(hits) == 1, f"expected one definition of {name}")
    return hits[0]


def check(args, tmp):
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    enabled, _ = profile(args, cpu, cache)
    prepare(tmp, args, cpu, enabled)
    flags = (args.root / "common/kernel/sched/sched.h").read_text()
    cap = (tmp / "eas_opt/oplus_cap.c").read_text()
    sa = (tmp / "sched_assist/sa_common.c").read_text()
    walt = (tmp / WALT / "walt.c").read_text()
    fork = (tmp / "ack/kernel/fork.c").read_text()
    fair = (tmp / "sched_assist/sa_fair.c").read_text()
    tick = (tmp / "ack/kernel/sched/cputime.c").read_text()
    constants = []
    for src, names in ((flags, ("ENQUEUE_INITIAL", "ENQUEUE_WAKEUP_SYNC", "ENQUEUE_WAKEUP")),
                       (sa, ("TICK_GRAN_NUM",)), (cap, ("MIDDLE_BUFFER_SIZE",)),
                       ((tmp / "eas_opt/oplus_cap.h").read_text(), ("OPLUS_CLUSTERS", "OPLUS_CPUS")),
                       ((tmp / "sched_assist/sa_common.h").read_text(), ("DEBUG_SYSTRACE", "DEBUG_DYNAMIC_HZ"))):
        for name in names:
            constants.append(re.search(r"^#define\s+" + name + r"\s+.*$", src, re.M)[0])
    (tmp / "constants.inc").write_text("\n".join(constants) + "\n")
    funcs = [
        extract(fork, "android_task_vendor_data_size"),
        extract(walt, "walt_module_init"),
        extract(sa, "sa_set_cpu_capacity"), extract(sa, "sa_cpu_capacity"),
        extract(cap, "oplus_scale_capacity"), extract(cap, "proc_oplus_cap_write"),
        extract(walt, "update_cpu_capacity_helper"), extract(walt, "android_rvh_update_cpu_capacity"),
        extract(cap, "android_rvh_place_entity_handler"),
        extract(fair, "android_rvh_place_entity_handler").replace("android_rvh_place_entity_handler",
                                                                  "place_group"),
        extract(sa, "android_vh_account_process_tick_gran_handler"),
        extract(tick, "account_process_tick"),
    ]
    (tmp / "functions.inc").write_text("\n".join(funcs))
    out = tmp / "cases"
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Werror", "-fsanitize=undefined",
                    "-fno-sanitize-recover=all", "-I", tmp, HERE / "sched_cases.c", "-o", out],
                   check=True)
    subprocess.run([out], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda path: Path(path).resolve(strict=True))
    args = parser.parse_args()
    args.frame_boost = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="sched-cases.") as directory:
        check(args, Path(directory))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
