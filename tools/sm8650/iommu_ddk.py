#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare the pinned SMMUv2, fastmap, mapping and logging sources for Kleaf."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from iommu_probe import HEADER, IO, SM, SOURCES, check_inputs, prepare, profile
from verify_gunyah import require
from workspace import HERE, link


HEADERS = [
    HEADER, IO / "iommu-logger.h", IO / "iommu-pool.h", IO / "qcom-dma-iommu-generic.h",
    IO / "qcom-io-pgtable-alloc.h", SM / "arm-smmu.h", SM / "arm-smmu-qcom.h",
    SM / "arm-smmu-trace.h",
]
CORE = [IO / f for f in ("dma-iommu.h", "iommu-pages.h", "iommu-priv.h")]


def install(args, tmp):
    check_inputs(args)
    profile(args)
    prepare(args, tmp)
    package = args.root / "device/oneplus/sm8650"
    require(package.resolve(strict=True) == package, "unexpected package symlink")
    files = HEADERS + [f for files in SOURCES.values() for f in files]
    data = {Path("iommu") / f: (tmp / f).read_bytes() for f in files}
    data.update({Path("ack") / f: (args.root / "common" / f).read_bytes() for f in CORE})
    for rel, content in data.items():
        path = package / rel
        require(path.resolve() == path and not path.is_symlink(), f"refusing symlink: {path}")
        require(not path.exists() or path.read_bytes() == content, f"conflicting source: {path}")
    for name in ("Kconfig.iommu", "iommu_defconfig"):
        link(package / name, HERE / "ddk" / name, True)
    for rel, content in data.items():
        path = package / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(content)
    print(f"Prepared {len(SOURCES)} IOMMU DDK targets, {len(data)} pinned source/header files.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory(dir=args.root / "out", prefix="iommu-ddk.") as folder:
        install(args, Path(folder))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
