#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the pinned Pineapple source tables and owner DT, without a device."""

import argparse
from pathlib import Path
import re
import sys

from verify_gunyah import require


def capture(text, pattern):
    match = re.search(pattern, text, re.S)
    require(match, f"missing source pattern {pattern}")
    return match.group(1)


def table(source, name):
    body = capture(source, rf"\b{name}(?:\[\])?\s*=\s*\{{(.*?)\n\}};")
    return re.sub(r"\s+", "", body).replace("MSM_PIN_FUNCTION(", "FUNCTION(")


def check_pins(old, new, dts):
    for name in ("pineapple_pins", "pineapple_functions", "pineapple_groups",
                 "pineapple_qup_regs", "pineapple_pdc_map", "pineapple_pinctrl",
                 "pineapple_vm_pinctrl"):
        require(table(old, name) == table(new, name), f"changed Pineapple table: {name}")
    pins = table(new, "pineapple_pins")
    groups = table(new, "pineapple_groups")
    numbered = [int(n) for n in re.findall(r"PINCTRL_PIN\((\d+),", pins)]
    require(numbered == list(range(214)), "pin numbering changed")
    require('[210]=UFS_RESET(ufs_reset,0x1DE004,0x1DF000)' in groups, "UFS reset mapping")
    for name in ("pineapple_pinctrl", "pineapple_vm_pinctrl"):
        data = table(new, name)
        require(".ngpios=211," in data and ".egpio_func=10," in data, f"{name} layout")

    controller = capture(dts, r"tlmm:\s*pinctrl@f000000\s*\{([^{}]+)\};")
    require('"qcom,pineapple-pinctrl"' in controller, "wrong TLMM compatible")
    reserved = set(map(int, capture(controller, r"qcom,gpios-reserved\s*=\s*<([^>]+)>").split()))
    owner = capture(dts, r"\btlmm-vm-mem-access\s*\{([^{}]+)\};")
    require("qcom,master;" in owner and '"qcom,tlmm-vm-mem-access"' in owner, "owner node")
    cells = capture(owner, r"tlmm-vm-gpio-list\s*=\s*<([^>]+)>")
    require(re.fullmatch(r"(?:\s*&tlmm\s+\d+\s+0\s*)+", cells), "unexpected GPIO cells")
    gpios = [int(i) for i in re.findall(r"&tlmm\s+(\d+)", cells)]
    require(len(set(gpios)) == len(gpios) == 16, "unexpected owner GPIO count or duplicates")
    require(not reserved.intersection(gpios), "owner list contains reserved pins")
    for i in gpios:
        require(f"[{i}]=PINGROUP({i}," in groups, f"GPIO {i} has no matching group")
    print(f"Matched seven tables, {len(numbered)} pins, UFS reset and {len(gpios)} owner GPIOs.")


def check_ids(old, new, definitions):
    ids = {key: int(value) for key, value in
           re.findall(r"^#define\s+QCOM_ID_(\w+)\s+(\d+)\s*$", definitions, re.M)}
    names = {}
    for key in re.findall(r"\bqcom_board_id\((\w+)\)", table(new, "soc_id")):
        if key in ids:
            names.setdefault(ids[key], key)
    for number, name in ((557, "PINEAPPLE"), (577, "PINEAPPLEP")):
        require(f'{{{number},"{name}"}}' in table(old, "soc_id"), f"stock ID {number}")
        require(names.get(number) == name, f"unexpected first matching name for ID {number}")
    print("Matched stock SoC names for 557 and 577.")


def check_ufs(package, msm61, dt):
    name = "phy-qcom-ufs-qmp-v4-pineapple"
    original = msm61 / "drivers/phy/qualcomm"
    adapted = package / "adapt/phy"
    header = (adapted / (name + ".h")).read_bytes()
    require(header == (original / (name + ".h")).read_bytes(), "stock UFS calibration changed")
    old = (original / (name + ".c")).read_text()
    new = (adapted / (name + ".c")).read_text()
    for key in ("phy_v4_ops", "ufs_qcom_phy_qmp_v4_of_match"):
        require(table(old, key) == table(new, key), f"UFS {key} changed")
    for key in ("phy_calibrate", "get_tx_hs_equalizer"):
        pattern = rf"\bufs_qcom_phy_qmp_v4_{key}\([^;]+?\n\{{(.*?)\n\}}"
        require(capture(old, pattern) == capture(new, pattern), f"UFS {key} changed")

    base = (dt / "qcom/pineapple.dtsi").read_text()
    phy = capture(base, r"ufsphy_mem:\s*ufsphy_mem@1d80000\s*\{([^{}]*)\};")
    host = capture(base, r"ufshc_mem:\s*ufshc@1d84000\s*\{(.*?)\n\t\};")
    for node in (phy, host):
        require("lanes-per-direction = <2>;" in node, "expected a two-lane UFS link")
    require("resets = <&ufshc_mem 0>;" in phy and "phys = <&ufsphy_mem>;" in host,
            "UFS host / PHY references changed")
    for project in ("22825", "22877"):
        board = (dt / f"oplus/waffle-{project}-pineapple-overlay.dts").read_text()
        require('#include "../qcom/pineapple-mtp-overlay.dts"' in board, f"{project} base overlay")
    mtp = (dt / "qcom/pineapple-mtp-overlay.dts").read_text()
    require('#include "pineapple-mtp.dtsi"' in mtp, "unexpected MTP include")
    config = (dt / "qcom/pineapple-mtp.dtsi").read_text()
    phy = capture(config, r"&ufsphy_mem\s*\{([^{}]*)\};")
    host = capture(config, r"&ufshc_mem\s*\{([^{}]*)\};")
    compat = "qcom,ufs-phy-qmp-v4-pineapple"
    require(f'compatible = "{compat}";' in phy and f'"{compat}"' in new, "UFS compatible")
    require("vdd-phy-gdsc-supply = <&gcc_ufs_mem_phy_gdsc>;" in phy, "UFS domain")
    require("reset-gpios = <&tlmm 210 GPIO_ACTIVE_LOW>;" in host, "UFS reset GPIO")
    require(all('status = "ok";' in s for s in (phy, host)), "UFS disabled in MTP")
    print("Matched the stock UFS calibration header, callbacks and aliases.")
    print("Matched waffle 22825/22877 MTP includes, two lanes, PHY domain and host reset.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("msm61", type=Path)
    parser.add_argument("vendor", type=Path)
    parser.add_argument("--ufs", action="store_true", help="include UFS PHY and waffle MTP checks")
    args = parser.parse_args()
    pkg = args.workspace / "device/oneplus/sm8650"
    dts = args.vendor / "kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi"
    check_pins((args.msm61 / "drivers/pinctrl/qcom/pinctrl-pineapple.c").read_text(),
               (pkg / "adapt/pin/pinctrl-pineapple.c").read_text(), dts.read_text())
    check_ids((args.msm61 / "drivers/soc/qcom/socinfo.c").read_text(),
              (pkg / "adapt/soc/socinfo.c").read_text(),
              (pkg / "io_include/dt-bindings/arm/qcom,ids.h").read_text())
    if args.ufs:
        check_ufs(pkg, args.msm61, dts.parent.parent)
    print("Source-level checks only. DT overlays, pin ownership and hardware remain untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
