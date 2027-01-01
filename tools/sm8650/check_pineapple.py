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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("msm61", type=Path)
    parser.add_argument("vendor", type=Path)
    args = parser.parse_args()
    pkg = args.workspace / "device/oneplus/sm8650"
    dts = args.vendor / "kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi"
    check_pins((args.msm61 / "drivers/pinctrl/qcom/pinctrl-pineapple.c").read_text(),
               (pkg / "adapt/pin/pinctrl-pineapple.c").read_text(), dts.read_text())
    check_ids((args.msm61 / "drivers/soc/qcom/socinfo.c").read_text(),
              (pkg / "adapt/soc/socinfo.c").read_text(),
              (pkg / "io_include/dt-bindings/arm/qcom,ids.h").read_text())
    print("Source-level checks only. DT overlays, pin ownership and hardware remain untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
