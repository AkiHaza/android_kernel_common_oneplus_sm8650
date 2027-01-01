#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Link pinned Qualcomm sources into a standalone Kleaf package."""

import json
from pathlib import Path
import subprocess
import sys

from workspace import HERE, git, link, prepare, projects

PACKAGE = "device/oneplus/sm8650"


def install(root):
    dst = root / PACKAGE
    if dst.resolve() != dst:
        raise ValueError(f"Refusing symlinked package {dst}")
    soc = root / "soc-repo"
    _, rev, url, sparse = next(row for row in projects() if row[0] == "soc-repo")
    prepare(soc, rev, url, sparse, False)
    for name in ("BUILD.bazel", "pineapple_defconfig"):
        link(dst / name, HERE / "ddk" / name, True)
    for name, path in {
        "arm64": "arch/arm64/gunyah",
        "virt": "drivers/virt/gunyah",
        "include": "include",
        "arch_include": "arch/arm64/include",
    }.items():
        link(dst / name, soc / path, True)

    # Keep the one-file adaptation outside the upstream checkout.
    src = soc / "drivers/virt/gunyah"
    local = dst / "msgq"
    if local.is_symlink():
        raise ValueError(f"Refusing symlinked patch directory {local}")
    local.mkdir(exist_ok=True)
    link(local / "hcall_msgq.h", src / "hcall_msgq.h", True)
    source = local / "gh_msgq.c"
    patched = subprocess.check_output([
        "patch", "--batch", "--fuzz=0", "--output=-", "--silent",
        str(src / "gh_msgq.c"), str(HERE / "patches/gh-msgq-local.patch"),
    ])
    if source.is_symlink() or (source.exists() and source.read_bytes() != patched):
        raise ValueError(f"Conflicting source in {source}")
    if not source.exists():
        with source.open("xb") as f:
            f.write(patched)

    # Record the upstream revision plus the local adaptation.
    status = dst / "workspace_status.json"
    data = {
        "SCMVERSION": "-g" + rev[:12] + "-op12",
        "SOURCE_DATE_EPOCH": int(git(soc, "show", "-s", "--format=%ct", "HEAD")),
    }
    if status.is_symlink() or (status.exists() and json.loads(status.read_text()) != data):
        raise ValueError(f"Conflicting package metadata in {status}")
    if not status.exists():
        with status.open("x") as f:
            print(json.dumps(data, sort_keys=True), file=f)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 -B ddk.py WORKSPACE")
    try:
        install(Path(sys.argv[1]).resolve())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
