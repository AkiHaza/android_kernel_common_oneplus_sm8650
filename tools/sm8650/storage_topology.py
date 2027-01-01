# SPDX-License-Identifier: GPL-2.0-only
"""Check stock clock IDs, fabric owners and the two Pineapple UFS interconnect paths."""

from collections import deque
import re
import subprocess

from check_pineapple import capture, table
from storage_providers import CLK, NOC
from verify_gunyah import require


def ids(text):
    pairs = re.findall(r"^#define\s+(\w+)\s+(\d+)\s*$", text, re.M)
    result = {k: int(v) for k, v in pairs}
    require(len(result) == len(pairs) and result, "duplicate or empty bindings")
    return result


def graph(code, bindings):
    routes, owners = {}, {}
    for var, body in re.findall(r"static struct qcom_icc_node (\w+) = \{(.*?)\n\};", code, re.S):
        key = capture(body, r"\.id\s*=\s*(\w+),")
        n = re.search(r"\.num_links\s*=\s*(\d+)", body)
        cells = re.search(r"\.links\s*=\s*\{([^}]*)\}", body)
        edges = re.findall(r"\w+", cells[1]) if cells else []
        require(len(edges) == (int(n[1]) if n else 0) and set(edges) <= bindings.keys(),
                f"{key}: bad link count or target")
        require(key not in routes and key in bindings, f"unexpected node {key}")
        routes[key] = edges
        owners[key] = var
    require(routes.keys() == bindings.keys() and len(set(bindings.values())) == len(bindings),
            f"non-unique or missing node IDs {routes.keys() ^ bindings.keys()}")
    fabrics = {}
    for label, data in re.findall(r'\.compatible\s*=\s*"qcom,pineapple-(\w+)",\s*\.data\s*=\s*&(\w+)', code):
        source = capture(table(code, data), r"\.nodes=(\w+),")
        for key, name in re.findall(r"\[(\w+)\]=&(\w+)", table(code, source)):
            require(key not in fabrics and owners.get(key) == name, f"incorrect owner: {key}")
            fabrics[key] = label
    require(fabrics.keys() == routes.keys(), "missing NoC fabric")
    return routes, fabrics


def path(routes, start, end):
    queue = deque([[start]])
    seen = {start}
    while queue:
        current = queue.popleft()
        if current[-1] == end:
            return current
        for target in routes[current[-1]]:
            if target not in seen:
                seen.add(target)
                queue.append(current + [target])
    raise ValueError(f"unreachable: {start} -> {end}")


def topology(args, tmp):
    soc = args.root / "soc-repo"
    dt = (args.vendor / "kernel_platform/qcom/proprietary/devicetree/qcom/pineapple.dtsi").read_text()
    host = capture(dt, r"ufshc_mem:\s*ufshc@1d84000\s*\{(.*?)\n\t\};")
    phy = capture(dt, r"ufsphy_mem:\s*ufsphy_mem@1d80000\s*\{(.*?)\n\t\};")

    def stock(name):
        return subprocess.check_output(["git", "-C", args.msm61, "show",
                                        "HEAD:include/dt-bindings/" + name], text=True)

    icc = "interconnect/qcom,pineapple.h"
    ids61 = ids(stock(icc))
    modern = ids((soc / "include/dt-bindings" / icc).read_text())
    require((tmp / "include/dt-bindings" / icc).read_text() == stock(icc) and
            ids61.get("MASTER_UFS_MEM") == 53 and modern.get("MASTER_UFS_MEM") == 52 and
            ids61.keys() - modern.keys() == {"MASTER_APSS_NOC"}, "unexpected Pineapple NoC numbering")
    routes, owners = graph((tmp / NOC / "pineapple.c").read_text(), ids61)
    require(len(routes) == 188 and (routes, owners) ==
            graph((args.msm61 / NOC / "pineapple.c").read_text(), ids61), "stock connectivity changed")
    enabled = {}
    for label, body in re.findall(r"(\w+):\s+interconnect@\w+\s*\{(.*?)\n\t\};", dt, re.S):
        if "qcom,stub;" not in body and 'status = "disabled"' not in body:
            enabled[label] = capture(body, r'compatible\s*=\s*"qcom,pineapple-(\w+)"')
    pairs = re.findall(r"<&(\w+)\s+(\w+)\s+&(\w+)\s+(\w+)>",
                       capture(host, r"interconnects\s*=\s*([^;]+);"))
    require(pairs == [("aggre1_noc", "MASTER_UFS_MEM", "mc_virt", "SLAVE_EBI1"),
                      ("gem_noc", "MASTER_APPSS_PROC", "config_noc", "SLAVE_UFS_MEM_CFG")] and
            'interconnect-names = "ufs-ddr", "cpu-ufs";' in host, "unexpected UFS interconnects")
    for src, start, dst, end in pairs:
        nodes = path(routes, start, end)
        require(enabled.get(src) == owners[start] and enabled.get(dst) == owners[end] and
                all(owners[key] in enabled.values() for key in nodes), "missing active provider")
        print("NoC:", " -> ".join(f"{key}({ids61[key]})" for key in nodes))
    clocks = {}
    for label, name, header, array in (
            ("gcc", "gcc-pineapple", "gcc-pineapple", "gcc_pineapple_clocks"),
            ("tcsrcc", "tcsrcc-pineapple", "tcsrcc-pineapple", "tcsr_cc_pineapple_clocks"),
            ("rpmhcc", "clk-rpmh", "rpmh", "pineapple_rpmh_clocks")):
        code = (tmp / CLK / (name + ".c")).read_text()
        binding = f"clock/qcom,{header}.h"
        headers = tmp if label == "rpmhcc" else soc
        numbers = ids((headers / "include/dt-bindings" / binding).read_text())
        require(numbers == ids(stock(binding)), f"{label}: clock IDs changed")
        original = (args.msm61 / CLK / (name + ".c")).read_text()
        mapping = table(code, array)
        require(mapping == table(original, array), f"{label}: clock mapping changed")
        clocks[label] = set(re.findall(r"\[(\w+)\]=&", mapping)) & numbers.keys()
    for label, node in (("host", host), ("PHY", phy)):
        names = re.findall(r'"([^"]+)"', capture(node, r"clock-names\s*=\s*([^;]+);"))
        refs = re.findall(r"<&(\w+)\s+(\w+)>", capture(node, r"\bclocks\s*=\s*([^;]+);"))
        require(len(set(names)) == len(names) == len(refs) == 9, f"{label}: clock list changed")
        for provider, key in refs:
            require(key in clocks.get(provider, ()), f"{label}: unbound {provider} clock {key}")
        if label == "host":
            require(dict(zip(names, refs))["core_clk_ice"] == ("gcc", "GCC_UFS_PHY_ICE_CORE_CLK"),
                    "wrong ICE clock")
    print("Stock IDs, 188 NoC nodes, directed links, provider ownership and 18 UFS clock references matched.")
