#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare the Pineapple power drivers and waffle restart policy without changing ACK."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from verify_gunyah import require
from workspace import HERE, git, link, projects


SOC = Path("drivers/soc/qcom")
DCVS = SOC / "dcvs"
SOURCES = {
    "qcom-pdc": [Path("drivers/irqchip/qcom-pdc.c")],
    "qcom_aoss": [SOC / "qcom_aoss.c"],
    "msm_qmp": [Path("drivers/mailbox/msm_qmp.c")],
    "qcom_cpucp": [SOC / "qcom_cpucp.c"],
    "qcom_scmi_vendor": [Path("drivers/firmware/arm_scmi/qcom_scmi_vendor.c")],
    "qcom_scmi_client": [DCVS / "qcom_scmi_client.c"],
    "qcom_llcc_pmu": [Path("drivers/perf/qcom_llcc_pmu.c")],
    "qcom-pmu-lib": [DCVS / "pmu_lib.c"],
    "dcvs_fp": [DCVS / "dcvs_fp.c"],
    "qcom-dcvs": [DCVS / (n + ".c") for n in ("dcvs", "dcvs_epss", "dcvs_icc", "trace-dcvs")],
    "rpmh-regulator": [Path("drivers/regulator/rpmh-regulator.c")],
    "qti-regmap-debugfs": [Path("drivers/base/regmap/qti-regmap-debugfs.c")],
    "qcom-i2c-pmic": [Path("drivers/mfd/qcom-i2c-pmic.c")],
    "qcom-spmi-pmic": [Path("drivers/mfd/qcom-spmi-pmic.c")],
    "spmi-pmic-arb": [Path("drivers/spmi/spmi-pmic-arb.c")],
    "rtc-pm8xxx": [Path("drivers/rtc/rtc-pm8xxx.c")],
    "nvmem_qcom-spmi-sdam": [Path("drivers/nvmem/qcom-spmi-sdam.c")],
    "pmic-pon-log": [SOC / "pmic-pon-log.c"],
    "qpnp-power-on": [Path("drivers/input/misc/qpnp-power-on.c")],
    "qcom-reboot-reason": [Path("drivers/power/reset/qcom-reboot-reason.c")],
}
HEADERS = [SOC / "trace-aoss.h", DCVS / "dcvs_private.h", DCVS / "trace-dcvs.h",
           Path("include/linux/input/qpnp-power-on.h")]
ACK = [Path("drivers/base/regmap/internal.h"),
       *(Path("drivers/firmware/arm_scmi") / (h + ".h") for h in ("common", "notify", "protocols"))]
MSM = "b2696d4a2bda11cb74de35f839ef0cf6ccc1b9cb"
# Keep the single-client bwprof event format, legacy PON API and OEM restart codes.
BLOBS = {
    DCVS / "trace-dcvs.c": "743f1dd4bef28bc390be088467b43f92fbf4de29",
    DCVS / "trace-dcvs.h": "2c5f1670550ddf2daeeec0c7a60cfd2f8a61ba96",
    Path("drivers/input/misc/qpnp-power-on.c"): "7fb1f7946c60fd031ff7c9c4b7ed086a49ced2e2",
    Path("include/linux/input/qpnp-power-on.h"): "14052fecd7c56e0c117461d63f459e5fc786cdf7",
    Path("drivers/power/reset/qcom-reboot-reason.c"): "670c54d70b4125fe79df566ecd2184961dedad1f",
}


def materialize(root, msm, tmp):
    pins = {name: rev for name, rev, _, _ in projects()}
    for src, rev in ((root / "common", pins["common"]), (root / "soc-repo", pins["soc-repo"]),
                     (msm, MSM)):
        require(git(src, "rev-parse", "HEAD") == rev and
                not git(src, "status", "--porcelain", "--untracked-files=no"), f"review {src}")
    requested = set((HERE / "ddk/power_defconfig").read_text().splitlines())
    config = (msm / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text().splitlines()
    require(len(requested) == len(SOURCES) and requested <= set(config) and
            "# CONFIG_REGMAP_QTI_DEBUGFS_ALLOW_WRITE is not set" in config, "review Pineapple config")
    files = [*HEADERS, *(f for group in SOURCES.values() for f in group)]
    require(BLOBS.keys() <= set(files), "missing MSM source")
    for f in files:
        dest = tmp / f
        dest.parent.mkdir(parents=True, exist_ok=True)
        if f in BLOBS:
            require(git(msm, "rev-parse", f"HEAD:{f}") == BLOBS[f], f"unexpected MSM blob: {f}")
            data = subprocess.check_output(["git", "cat-file", "blob", BLOBS[f]], cwd=msm)
        else:
            data = (root / "soc-repo" / f).read_bytes()
        dest.write_bytes(data)
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero", HERE / "patches/pineapple-power.patch"],
                   cwd=tmp, check=True)
    return {**{Path("power") / f: (tmp / f).read_bytes() for f in files},
            **{Path("ack") / f: (root / "common" / f).read_bytes() for f in ACK}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "msm61"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    package = args.root / "device/oneplus/sm8650"
    require(package.resolve(strict=True) == package, "unexpected package symlink")
    with TemporaryDirectory(dir=args.root / "out", prefix="power-ddk.") as folder:
        files = materialize(args.root, args.msm61, Path(folder))
    for rel, data in files.items():
        path = package / rel
        require(path.resolve() == path and not path.is_symlink(), f"unexpected link: {path}")
        require(not path.exists() or path.read_bytes() == data, f"conflicting source: {path}")
    for name in ("Kconfig.power", "power_defconfig"):
        link(package / name, HERE / "ddk" / name, True)
    for rel, data in files.items():
        path = package / rel
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as fp:
                fp.write(data)
    print(f"Prepared {len(SOURCES)} power DDK targets and {len(files)} source/header files.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
