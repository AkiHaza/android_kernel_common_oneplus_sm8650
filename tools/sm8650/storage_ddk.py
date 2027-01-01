#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Materialize only the storage providers whose complete dependency chains are available."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from storage_providers import BOOT, CLK, ICC, NOC, OEM, PROJECT, REG, SOC, prepare, profile
from ufs_host_probe import HOST, TME, stage
from verify_gunyah import require
from walt_probe import check_inputs
from workspace import HERE, link


SOURCES = {
    **{name: [OEM / (name + ".c")] for name in BOOT},
    PROJECT: [OEM / "oplus_project.c"],
    "device_info": [OEM / "device_info.c"],
    "cmd-db": [SOC / "cmd-db.c"],
    "debug-regulator": [REG / "debug-regulator.c"],
    "proxy-consumer": [REG / "proxy-consumer.c"],
    "gdsc-regulator": [CLK / "gdsc-regulator.c"],
    "icc-clk": [ICC / "icc-clk.c"],
    "qnoc-qos": [NOC / "qnoc-qos.c"],
    "icc-debug": [NOC / "icc-debug.c"],
    "tmecom-intf": [TME / n for n in ("tmecom.c", "tme_hwkm_master.c", "tmelog.c")],
    "hwkm": [SOC / "hwkm.c"],
    "crypto-qti": [SOC / "crypto-qti-common.c", SOC / "crypto-qti-hwkm.c"],
    "ufshcd-crypto-qti": [HOST / "ufshcd-crypto-qti.c"],
}
HEADERS = [
    OEM / "device_info.h", OEM / "device_info_storage.h",
    NOC / "qnoc-qos.h", NOC / "icc-rpmh.h", NOC / "icc-debug.h",
    CLK / "gdsc-debug.h", CLK / "trace-gdsc.h", Path("include/soc/qcom/cmd-db.h"),
    *(Path("include/soc/oplus/boot") / n for n in
      ("oplus_project.h", "oplus_project_data_ocdt.h", "oplus_midplat.h")),
]
ICE_HEADERS = [
    TME / "tmecom.h", TME / "tme_hwkm_master_intf.h",
    *(SOC / n for n in ("hwkmregs.h", "hwkm_serialize.h", "crypto-qti-ice-regs.h",
                        "crypto-qti-platform.h")),
    *(Path("include/linux") / n for n in
      ("crypto-qti-common.h", "hwkm.h", "tme_hwkm_master.h", "tme_hwkm_master_defs.h", "tmelog.h")),
    Path("include/ufs/ufshcd-crypto.h"), Path("include/ufs/ufshcd-crypto-qti.h"),
    HOST / "ufs-qcom.h",
    *(HOST / "vendor" / n for n in ("ufsfeature.h", "ufstw.h", "ufshid.h")),
]


def install(args, tmp):
    check_inputs(args)
    profile(args)
    package = args.root / "device/oneplus/sm8650"
    require(package.resolve(strict=True) == package, "unexpected package symlink")
    data = {}
    for folder in ("interconnect", "regulator"):
        rel = Path("drivers") / folder / "internal.h"
        data[Path("ack") / rel] = (args.root / "common" / rel).read_bytes()
    power = prepare(tmp / "power", args)
    crypto = stage(tmp / "ice", args)
    for name, expected in SOURCES.items():
        directory = tmp / ("power" if name in power else "ice")
        files = power[name] if name in power else crypto[name.replace("-", "_")]
        require([f.relative_to(directory) for f in files] == expected, f"object mismatch: {name}")
        data.update({Path("storage") / f.relative_to(directory): f.read_bytes() for f in files})
    for directory, headers in (("power", HEADERS), ("ice", ICE_HEADERS)):
        data.update({Path("storage") / f: (tmp / directory / f).read_bytes() for f in headers})
    for rel, content in data.items():
        path = package / rel
        require(path.resolve() == path and not path.is_symlink(), f"refusing symlink: {path}")
        require(not path.exists() or path.read_bytes() == content, f"conflicting source: {path}")
    for name in ("Kconfig.storage", "storage_defconfig"):
        link(package / name, HERE / "ddk" / name, True)
    for rel, content in data.items():
        path = package / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as file:
                file.write(content)
    print(f"Prepared {len(SOURCES)} DDK targets, {len(data)} pinned source/header files.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda value: Path(value).resolve(strict=True))
    args = parser.parse_args()
    args.hooks = args.esi = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory(dir=args.root / "out", prefix="storage-ddk.") as tmp:
        install(args, Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
