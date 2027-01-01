#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Link pinned Qualcomm sources into a standalone Kleaf package."""

import json
from pathlib import Path
import subprocess
import sys

from workspace import HERE, git, link, prepare, projects

PACKAGE = "device/oneplus/sm8650"


PATCHED = {
    "overlay/linux/gunyah/gh_rm_drv.h": "include/linux/gunyah/gh_rm_drv.h",
    "adapt/virt/gh_rm_core.c": "drivers/virt/gunyah/gh_rm_core.c",
    "adapt/virt/gh_main.c": "drivers/virt/gunyah/gh_main.c",
    "adapt/virt/gh_proxy_sched.c": "drivers/virt/gunyah/gh_proxy_sched.c",
    "adapt/virt/gh_secure_vm_loader.c": "drivers/virt/gunyah/gh_secure_vm_loader.c",
    "msgq/gh_msgq.c": "drivers/virt/gunyah/gh_msgq.c",
    "adapt/firmware/qcom_scm.c": "drivers/firmware/qcom/qcom_scm.c",
    "adapt/soc/secure_buffer.c": "drivers/soc/qcom/secure_buffer.c",
    "adapt/soc/trace_secure_buffer.h": "drivers/soc/qcom/trace_secure_buffer.h",
}


def materialize(dst, name, source):
    output = dst / name
    if output.parent.resolve() != output.parent or output.is_symlink():
        raise ValueError(f"Refusing symlinked patch destination {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    patch = source.stem.replace("_", "-")
    if patch == "gh-msgq":
        patch += "-local"
    data = subprocess.check_output([
        "patch", "--batch", "--fuzz=0", "--output=-", "--silent",
        str(source), str(HERE / "patches" / (patch + ".patch")),
    ])
    if output.exists():
        if output.read_bytes() != data:
            raise ValueError(f"Conflicting source in {output}")
        return
    with output.open("xb") as f:
        f.write(data)


def install(root):
    dst = root / PACKAGE
    if dst.resolve() != dst:
        raise ValueError(f"Refusing symlinked package {dst}")
    soc = root / "soc-repo"
    _, rev, url, sparse = next(row for row in projects() if row[0] == "soc-repo")
    prepare(soc, rev, url, sparse, False)
    for name in ("BUILD.bazel", "pineapple_defconfig", "Kconfig.pineapple"):
        link(dst / name, HERE / "ddk" / name, True)
    link(dst / "cpusys", HERE / "ddk/cpusys", True)
    for name, path in {
        "arm64": "arch/arm64/gunyah",
        "firmware": "drivers/firmware/qcom",
        "soc": "drivers/soc/qcom",
        "virt": "drivers/virt/gunyah",
        "include": "include",
        "arch_include": "arch/arm64/include",
    }.items():
        link(dst / name, soc / path, True)

    link(dst / "msgq/hcall_msgq.h", soc / "drivers/virt/gunyah/hcall_msgq.h", True)
    for output, source in PATCHED.items():
        materialize(dst, output, soc / source)

    # Only these vendor-specific interfaces take precedence over ACK headers.
    for header in (
        "linux/gunyah/gh_common.h",
        "linux/firmware/qcom/qcom_scm.h",
        "linux/firmware/qcom/qcom_tzmem.h",
        "linux/soc/qcom/mdt_loader.h",
    ):
        link(dst / "overlay" / header, soc / "include" / header, True)

    # Include the private declarations from the exact kernel providing RM.
    rm_header = "drivers/virt/gunyah/rsc_mgr.h"
    link(dst / "ack" / rm_header, root / "common" / rm_header, True)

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
