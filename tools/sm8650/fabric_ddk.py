#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare the SMEM diagnostics, RPMh, interconnect and Pineapple clocks for Kleaf."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from minidump_probe import MD, options, prepare_md
from storage_ddk import SOURCES as STORAGE
from storage_providers import CLK, CLOCKS, NOC, SOC, prepare, profile
from verify_gunyah import require
from walt_probe import check_inputs
from workspace import HERE, link


TRACE = Path("kernel/trace")
CLK_OBJECTS = (
    "clk-alpha-pll", "clk-branch", "clk-debug", "clk-hfpll", "clk-opp", "clk-pll", "clk-pm",
    "clk-rcg", "clk-rcg2", "clk-regmap-divider", "clk-regmap-mux-div", "clk-regmap-mux",
    "clk-regmap-phy-mux", "clk-regmap", "common", "reset", "vdd-class", "gdsc", "gdsc-debug",
)
DIAGNOSTICS = {
    "debug_symbol": [SOC / "debug_symbol.c"],
    "minidump": [SOC / (name + ".c") for name in MD],
    "qcom_ipc_logging": [TRACE / "ipc_logging.c", TRACE / "ipc_logging_debug.c"],
}
POWER = {
    "crm": [SOC / "crm.c"],
    "qcom_rpmh": [SOC / "rpmh-rsc.c", SOC / "rpmh.c"],
    "icc-bcm-voter": [NOC / "bcm-voter.c"],
    "icc-rpmh": [NOC / "icc-rpmh.c"],
    "qnoc-pineapple": [NOC / "pineapple.c"],
    "clk-qcom": [CLK / (name + ".c") for name in CLK_OBJECTS],
    **{name: [CLK / (name + ".c")]
       for name in ("clk-dummy", "clk-rpmh", *(n + "-pineapple" for n in CLOCKS))},
}
SOURCES = {**DIAGNOSTICS, **POWER}
CORE_HEADERS = [
    Path("drivers/android/debug_kinfo.h"), Path("drivers/clk/clk.h"), NOC / "icc-common.h",
    Path("kernel/workqueue_internal.h"),
    *(Path("kernel/sched") / (name + ".h") for name in
      ("cpudeadline", "cpupri", "ext", "features", "sched", "stats")),
    *(Path("kernel/time") / (name + ".h") for name in ("tick-internal", "tick-sched", "timekeeping")),
    *(Path("mm") / (name + ".h") for name in ("internal", "slab", "vma")),
]
SOC_HEADERS = [TRACE / "ipc_logging_private.h", *(SOC / (n + ".h") for n in
               ("debug_symbol", "elf", "minidump_memory", "minidump_private"))]
POWER_HEADERS = [
    *(CLK / (n + ".h") for n in (*CLK_OBJECTS, "vdd-level") if n != "clk-rcg2"),
    CLK / "trace.h",
    *(NOC / (n + ".h") for n in ("bcm-voter", "icc-debug", "icc-rpmh", "qnoc-qos", "trace")),
    *(SOC / (n + ".h") for n in ("rpmh-internal", "trace-crm", "trace-rpmh")),
    *(Path("include") / n for n in ("dt-bindings/clock/qcom,rpmh.h",
                                   "dt-bindings/interconnect/qcom,pineapple.h",
                                   "dt-bindings/soc/qcom,rpmh-rsc.h",
                                   "soc/qcom/cmd-db.h", "soc/qcom/rpmh.h")),
]
DEFAULTS = {"CONFIG_QCOM_MINIDUMP_SMEM=y", "CONFIG_QCOM_MINIDUMP_PANIC_KTASK_STACK=y",
            "CONFIG_QCOM_RPMH_TIMEOUT=5000", "CONFIG_INTERCONNECT_QCOM_BCM_VOTER=m",
            "CONFIG_INTERCONNECT_QCOM_RPMH=m", "CONFIG_INTERCONNECT_QCOM_RPMH_POSSIBLE=m"}


def materialize(args, tmp):
    check_inputs(args)
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    options(args, cache)
    profile(args)
    diag, power = tmp / "diag", tmp / "power"
    prepare_md(args, diag, cache)
    modules = prepare(power, args)
    require(modules.keys() - STORAGE.keys() == POWER.keys(), "review clock and NoC selection")
    soc = args.root / "soc-repo"
    data = {Path("ack") / f: (args.root / "common" / f).read_bytes() for f in CORE_HEADERS}
    for name, files in SOURCES.items():
        if name in POWER:
            require([f.relative_to(power) for f in modules[name]] == files, f"object mismatch: {name}")
            directory = power
        else:
            directory = diag if name == "minidump" else soc
        data.update({Path("fabric") / f: (directory / f).read_bytes() for f in files})
    # Never install the scheduler probe's modified ACK task.h or any candidate ACK implementation.
    interfaces = [Path("include/linux") / n for n in ("sched/walt.h", "walt-minidump.h")]
    for directory, headers in ((diag, interfaces), (soc, SOC_HEADERS), (power, POWER_HEADERS)):
        data.update({Path("fabric") / f: (directory / f).read_bytes() for f in headers})
    return data


def install(args, tmp):
    package = args.root / "device/oneplus/sm8650"
    require(package.resolve(strict=True) == package, "unexpected package symlink")
    data = materialize(args, tmp)
    for rel, content in data.items():
        path = package / rel
        require(path.resolve() == path and not path.is_symlink(), f"refusing symlink: {path}")
        require(not path.exists() or path.read_bytes() == content, f"conflicting source: {path}")
    for name in ("Kconfig.fabric", "fabric_defconfig"):
        link(package / name, HERE / "ddk" / name, True)
    for rel, content in data.items():
        path = package / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(content)
    print(f"Prepared {len(SOURCES)} fabric DDK targets, {len(data)} pinned source/header files.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    args.frame_boost = True
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    with TemporaryDirectory(dir=args.root / "out", prefix="fabric-ddk.") as folder:
        install(args, Path(folder))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
