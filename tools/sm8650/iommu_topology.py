# SPDX-License-Identifier: GPL-2.0-only
"""Check literal Pineapple bindings and waffle's quoted DTS include chains."""

import re

from verify_gunyah import require


def source(path):
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", path.read_text(), flags=re.S)


def node(text, label):
    match = list(re.finditer(r"^\s*" + re.escape(label) + r"(?:\s*:\s*[\w,@.-]+)?\s*\{", text, re.M))
    require(len(match) == 1, f"expected exactly one node {label}")
    start = match[0].end()
    depth = 1
    for m in re.finditer(r"[{}]", text[start:]):
        depth += 1 if m[0] == "{" else -1
        if not depth:
            return text[start:start + m.start()]
    raise ValueError(f"unfinished node {label}")


def prop(text, name):
    while "{" in text:
        reduced = re.sub(r"\{[^{}]*\}", "", text)
        require(reduced != text, "unfinished DTS child")
        text = reduced
    hits = re.findall(r"^\s*" + re.escape(name) + r"\s*=\s*([^;]*);", text, re.M)
    require(len(hits) == 1, f"expected one {name}")
    return " ".join(hits[0].split())


def cells(body, name, phandle=None):
    raw = prop(body, name)
    require(raw.startswith("<") and raw.endswith(">"), f"unexpected {name} cells")
    values = raw[1:-1].split()
    if phandle:
        require(values and values.pop(0) == "&" + phandle, f"unexpected {name} provider")
    return tuple(int(s, 0) for s in values)


def route(text, sid):
    ranges = []
    for name in re.findall(r"^\s*(\w+):\s*[-\w]+@[\da-f]+\s*\{", text, re.M):
        child = node(text, name)
        if "qcom,stream-id-range" not in child:
            continue
        base, count = cells(child, "qcom,stream-id-range")
        require(count and base + count <= 65536, f"invalid stream range {name}")
        if base <= sid < base + count:
            ranges.append((name, cells(child, "qcom,iova-width")))
    require(len(ranges) == 1, f"ambiguous or missing TBU for SID {sid:#x}")
    return ranges[0]


def check_host(host):
    sid, mask = cells(host, "iommus", "apps_smmu")
    require((sid, mask) == (0x60, 0) and cells(host, "msi-parent", "gic_its") == (sid,),
            "review UFS stream ID and ITS device ID")
    require(prop(host, "qcom,iommu-dma") == '"fastmap"' and
            cells(host, "qcom,iommu-dma-addr-pool") == (4096, 0xfffff000) and
            cells(host, "qcom,iommu-msi-size") == (4096,), "review UFS DMA or MSI window")
    require(prop(host, "shared-ice-cfg") == "<&ice_cfg>" and
            prop(host, "phys") == "<&ufsphy_mem>" and re.search(r"^\s*dma-coherent\s*;", host, re.M),
            "review ICE, PHY or DMA coherency")
    require("qcom,iommu-group" not in host and "qcom,iommu-geometry" not in host,
            "review group or geometry overrides")
    return sid


def included(root, path, files):
    path = path.resolve(strict=True)
    require(path.is_relative_to(root), "DTS include outside vendor device tree")
    if path in files:
        return
    files[path] = source(path)
    for name in re.findall(r'^\s*#include\s+"([^"]+)"', files[path], re.M):
        included(root, path.parent / name, files)


def topology(vendor):
    root = (vendor / "kernel_platform/qcom/proprietary/devicetree").resolve(strict=True)
    qcom = root / "qcom"
    base = source(qcom / "pineapple.dtsi")
    require('#include "msm-arm-smmu-pineapple.dtsi"' in base, "missing SMMU tree")
    host = node(base, "ufshc_mem")
    phy = node(base, "ufsphy_mem")
    require(prop(host, "status") == prop(phy, "status") == '"disabled"', "base status changed")
    sid = check_host(host)
    smmu = node(source(qcom / "msm-arm-smmu-pineapple.dtsi"), "apps_smmu")
    require(prop(smmu, "compatible") == '"qcom,qsmmu-v500"' and
            cells(smmu, "#iommu-cells") == (2,), "review SMMU binding")
    require(route(smmu, sid) == ("anoc_1_qtb", (36,)), "UFS TBU changed")
    all_files = set()
    for project in (22825, 22877):
        for variant in ("-EVB", "-EVT1", ""):
            overlay = root / "oplus" / f"waffle-{project}-pineapple-overlay{variant}.dts"
            files = {}
            included(root, overlay, files)
            require(cells(node(files[overlay], "/"), "oplus,project-id") == (project,), "wrong project")
            require(qcom / "pineapple-mtp-overlay.dts" in files and qcom / "pineapple-mtp.dtsi" in files,
                    "missing MTP overlay")
            text = "\n".join(files.values())
            for name in ("&ufshc_mem", "&ufsphy_mem"):
                require(prop(node(text, name), "status") in ('"ok"', '"okay"'), f"{name} disabled")
            require(not re.search(r"&apps_smmu\s*\{|qcom,iommu-dma-addr-pool", text),
                    "review SMMU or pool overrides")
            all_files.update(files)
    print(f"waffle 22825/22877: 6 overlay chains, {len(all_files)} files, MTP enables UFS and PHY")
    print("UFS SID 0x60 -> apps_smmu/anoc_1_qtb (36 bits), fastmap 4K..4G-1, ITS 0x60, MSI 4K")
