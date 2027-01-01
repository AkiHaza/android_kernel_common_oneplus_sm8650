#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Identify one representative public translation unit per remaining early name."""

import argparse
import csv
from pathlib import Path
import subprocess
import sys

from pjd110_inventory import reference
from verify_gunyah import require
from workspace import git


# Non-literal and composite targets in the pinned Kbuild and DDK declarations.
SOURCES = {
    "oplus_bsp_mm_osvelte": "proc-memstat",
    "olc": "olc_main",
    "oplus_storage_log": "storage_log",
    "oplus_bsp_dfr_shutdown_speed": "shutdown_speed",
    "oplus_bsp_dfr_reboot_speed": "phoenix_reboot_speed",
    "mem_buf": "mem-buf", "mem_buf_msgq": "mem-buf-msgq", "mem_buf_dev": "mem-buf-dev",
    "qcom_dma_heaps": "qcom_dma_heap", "cqhci": "cqhci-core",
    "qnoc-cliffs": "cliffs", "qnoc-volcano": "volcano", "icc-test": "debugfs-test",
    "qrtr": "af_qrtr", "qrtr-gunyah": "gunyah",
}


def candidate(stem, location):
    parent = Path(location.split("#")[0]).parent
    if stem == "oplus_mdmrst" and parent.name == "bazel":
        parent = parent.parent / "common"
    unit = SOURCES.get(stem, stem)
    path = parent / (unit + ".c")
    require(not path.is_absolute() and ".." not in path.parts, "bad reference path")
    return str(path)


def review(early, repos):
    table = reference("early", "module")
    with early.open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    require(len(rows) == len(table) == 144 and {r["module"] for r in rows} == table.keys(),
            "review CN01 closure")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["module", "tree", "representative_c", "git_blob"])
    for row in rows:
        if row["build_6_18"] != "pending":
            continue
        name = row["module"]
        decl = table[name]
        require(decl["evidence"] in {"msm61-only", "qcom-ddk"} or decl["evidence"].startswith("oplus-"),
                "review build declaration for " + name)
        tag = {"msm61-only": "msm61", "qcom-ddk": "soc"}.get(decl["evidence"], "vendor")
        path = candidate(name.removesuffix(".ko"), decl["locations"].split(",")[0])
        repo = repos[tag]
        oid = git(repo, "rev-parse", "HEAD:" + path)
        data = subprocess.check_output(["git", "cat-file", "blob", oid], cwd=repo)
        require(data.strip() and b"\0" not in data and
                subprocess.check_output(["git", "hash-object", "--stdin"], input=data,
                                        cwd=repo).decode().strip() == oid, "review C input " + path)
        writer.writerow([name, tag, path, oid])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("early", "soc", "msm61", "vendor"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    review(args.early, vars(args))
