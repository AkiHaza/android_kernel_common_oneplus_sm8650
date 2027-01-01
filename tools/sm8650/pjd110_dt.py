# SPDX-License-Identifier: GPL-2.0-only
"""Check only the matching SoC/revision combinations of the CN01 base and overlay trees."""

from collections import Counter
import struct
import subprocess

from verify_gunyah import require


PARAM = b"android_arch_task_struct_size"
UFS = "/soc/ufshc@1d84000"
PHY = "/soc/ufsphy_mem@1d80000"


def cells(data):
    return struct.unpack(f">{len(data) // 4}I", data)


def props(data, *, complete=False):
    """Read properties by full path. Keep tuples of cells and string lists as bytes."""
    magic, total, pos, st, _, _, _, _, ns, length = cells(data[:40])
    end = pos + length
    require(magic == 0xd00dfeed and total == len(data) and end <= total and st + ns <= total,
            "invalid FDT header")
    require(PARAM not in data.replace(b"-", b"_"), "unexpected task size argument")
    parts, result = [], {}
    while pos < end:
        token, = cells(data[pos:pos + 4])
        pos += 4
        if token == 1:
            stop = data.index(0, pos, end)
            parts.append(data[pos:stop].decode())
            pos = (stop + 4) & ~3
        elif token == 2:
            require(parts, "unbalanced node")
            parts.pop()
        elif token == 3:
            size, offset = cells(data[pos:pos + 8])
            pos += 8
            require(parts and pos + size <= end and offset < ns, "invalid FDT property")
            name = data[st + offset:data.index(0, st + offset, st + ns)].decode()
            path = "/".join(parts) or "/"
            if complete or path in ("/", "/chosen", UFS, PHY):
                node = result.setdefault(path, {})
                require(name not in node, f"duplicate {path}/{name}")
                node[name] = data[pos:pos + size]
            pos = (pos + size + 3) & ~3
        elif token == 9:
            require(not parts and "/" in result, "incomplete FDT")
            return result
        else:
            require(token == 4, "unexpected FDT token")
    raise ValueError("missing FDT end")


def storage(tree):
    host, phy = tree[UFS], tree[PHY]
    for node in (host, phy):
        require(node["status"] in (b"ok\0", b"okay\0") and cells(node["lanes-per-direction"]) == (2,)
                and len(node["clock-names"].rstrip(b"\0").split(b"\0")) == 9
                and len(cells(node["clocks"])) == 18, "review UFS availability, lanes or clocks")
    require(host["compatible"] == b"qcom,ufshc\0" and host["phys"] == phy["phandle"]
            and cells(phy["resets"]) == (*cells(host["phandle"]), 0)
            and phy["compatible"] == b"qcom,ufs-phy-qmp-v4-pineapple\0"
            and cells(phy["reg"]) == (0x1d80000, 0x2000), "wrong UFS PHY")
    require(cells(host["reg"]) == (0x1d84000, 0x3000, 0x1d88000, 0x8000, 0x1d90000, 0x9000,
                                  0x1da5000, 0x2000, 0x1da4000, 0x10)
            and host["reg-names"] == b"ufs_mem\0ufs_ice\0ufs_ice_hwkm\0mcq_sqd\0mcq_vs\0"
            and "qcom,broken-ahit-wa" in host and "shared-ice-cfg" in host, "review UFS windows")
    require(host["interconnect-names"] == b"ufs-ddr\0cpu-ufs\0"
            and host["qcom,iommu-dma"] == b"fastmap\0"
            and cells(host["qcom,iommu-dma-addr-pool"]) == (0x1000, 0xfffff000)
            and cells(host["iommus"])[1:] == (0x60, 0)
            and cells(host["msi-parent"])[1:] == (0x60,), "review UFS DMA or MSI routing")


def cpu_mailbox(cpucp, scmi, shmem, protocol, log):
    """CN01 uses the original two unnamed windows. Do not accept a v2 binding here."""
    require(cpucp["compatible"] == b"qcom,cpucp\0" and "reg-names" not in cpucp and
            cells(cpucp["reg"]) == (0x17400000, 0x10, 0x17d90000, 0x2000) and
            cells(cpucp["#mbox-cells"]) == (1,), "review CPUCP register order")
    channel, = cells(cpucp["phandle"])
    require("arm,max-msg-size" not in scmi and cells(scmi["mboxes"]) == (channel, 0)
            and scmi["mbox-names"] == b"tx\0"
            and cells(log["mboxes"]) == (channel, 1) and cells(protocol["reg"]) == (0x80,)
            and scmi["shmem"] == shmem["phandle"]
            and cells(shmem["reg"]) == (0, 0x17d09400, 0, 0x400), "review CPUCP SCMI transport")


def power(tree):
    """Review enabled controllers, physical resources and cross-node references."""
    def enabled(path):
        while path:
            if tree.get(path, {}).get("status", b"okay\0") not in (b"ok\0", b"okay\0"):
                return False
            path = path.rpartition("/")[0]
        return True

    nodes = {path: n for path, n in tree.items() if enabled(path)}
    counts = Counter(s for n in nodes.values() for s in n.get("compatible", b"").split(b"\0"))
    expected = {
        b"qcom,pdc": 1, b"qcom,spmi-pmic-arb": 1, b"qcom,scmi_plh": 0, b"qcom,cpucp": 1, b"arm,scmi": 1,
        b"qcom,rpmh-vrm-regulator": 61, b"qcom,rpmh-arc-regulator": 11, b"qcom,stub-regulator": 0,
        b"qcom,spmi-pmic": 23, b"qcom,i2c-pmic": 3, b"qcom,spmi-sdam": 14,
        b"qcom,pmk8350-rtc": 1, b"qcom,qpnp-power-on": 1, b"qcom,pmic-pon-log": 1,
        b"qcom,reboot-reason": 1, b"qcom,qmp-mbox": 2, b"qcom,aoss-qmp": 1,
        b"qcom,llcc-pmu-ver2": 1, b"qcom,pmu": 1, b"qcom,dcvs": 1,
        b"qcom,dcvs-fp": 1, b"qcom,dcvs-hw": 4, b"qcom,dcvs-path": 6,
    }
    changed = {s: counts[s] for s in expected if counts[s] != expected[s]}
    require(not changed, f"review enabled power nodes: {changed}")
    cpu_mailbox(nodes["/soc/qcom,cpucp@17400000"], nodes["/soc/qcom,scmi"],
                nodes["/soc/mmio-sram@17D09400/scmi-shmem@0"], nodes["/soc/qcom,scmi/protocol@80"],
                nodes["/soc/qcom,cpucp_log@d8140000"])
    pdc = nodes["/soc/interrupt-controller@b220000"]
    bus = "/soc/qcom,spmi@c42d000"
    arb = nodes[bus]
    require(cells(pdc["qcom,pdc-ranges"]) == (0, 480, 94, 94, 609, 31, 125, 63, 1,
                                             126, 716, 12, 138, 251, 5, 143, 244, 4)
            and cells(arb["interrupts-extended"]) == (*cells(pdc["phandle"]), 1, 4)
            and arb["interrupt-names"] == b"periph_irq\0"
            and arb["reg-names"] == b"cnfg\0core\0chnls\0obsrvr\0intr\0"
            and cells(arb["qcom,ee"]) == cells(arb["qcom,channel"]) == (0,), "review PDC / SPMI")
    pmk = bus + "/qcom,pmk8550@0/"
    restart = nodes[pmk + "sdam@7100/restart@48"]
    reboot = nodes["/soc/reboot_reason"]
    require(reboot["nvmem-cells"] == restart["phandle"] and reboot["nvmem-cell-names"] == b"restart_reason\0"
            and cells(restart["reg"]) == (0x48, 1) and cells(restart["bits"]) == (1, 7)
            and "qcom,system-reset" in nodes[pmk + "pon_pbs@800"]
            and cells(nodes[pmk + "rtc@6100"]["reg"]) == (0x6100, 0x6200), "review reset or RTC")
    log = nodes["/soc/pmic-pon-log"]
    require(log["nvmem-names"] == b"pon_log0\0pon_log1\0" and log["nvmem"] ==
            nodes[pmk + "sdam@7400"]["phandle"] + nodes[pmk + "sdam@7500"]["phandle"], "PON log SDAM")
    ipcc = cells(nodes["/soc/qcom,ipcc@406000"]["phandle"])
    aoss = nodes["/soc/power-controller@c300000"]
    require(cells(aoss["mboxes"]) == (*ipcc, 0, 0) and nodes["/soc/qcom,qmp-aop"]["qcom,qmp"] ==
            aoss["phandle"] and cells(nodes["/soc/qcom,qmp-tme"]["mboxes"]) == (*ipcc, 23, 0),
            "review IPCC / AOSS / TME mailboxes")
    llcc, pmu = nodes["/soc/llcc-pmu@24095000"], nodes["/soc/qcom,pmu"]
    require(llcc["reg-names"] == b"lagg-base\0" and cells(llcc["reg"]) == (0x24095000, 0x300)
            and pmu["reg-names"] == b"pmu-base\0" and cells(pmu["reg"]) == (0x17d09880, 0x380),
            "review LLCC and CPUCP PMU windows")
    voter = nodes["/soc/rsc@17a00000/drv@2/qcom,dcvs-fp"]
    for hw in ("llcc", "ddr"):
        path = nodes[f"/soc/qcom,dcvs/{hw}/fp"]
        require(path["qcom,fp-voter"] == voter["phandle"] and cells(path["qcom,dcvs-path-type"]) == (1,),
                f"review {hw} fast path")


def cpu_domains(tree):
    node = tree["/soc/qcom,cpufreq-hw"]
    require(node["compatible"] == b"qcom,cpufreq-epss\0" and
            node.get("status", b"okay\0") in (b"ok\0", b"okay\0") and
            cells(node["#freq-domain-cells"]) == (1,) and
            cells(node["reg"]) == tuple(v for i in range(4) for v in (0x17d91000 + 4096 * i, 4096)),
            "review PJD110 EPSS resources")
    require("/soc/walt" not in tree and not any(k.startswith("/soc/walt/") for k in tree),
            "review the WALT cycle counter provider")
    require(sum("qcom,freq-domain" in v for v in tree.values()) == 8, "expected eight frequency consumers")
    # CPU topology IDs, sorted scheduler clusters and EPSS window indices are distinct.
    seen = set()
    for cluster, (first, size, index, capacity) in enumerate((
        (0, 2, 0, 1024), (2, 3, 3, 1792), (5, 2, 1, 1792), (7, 1, 2, 1894),
    )):
        for core in range(size):
            cpu = first + core
            entry = tree[f"/cpus/cpu@{cpu << 8:x}"]
            link = tree[f"/cpus/cpu-map/cluster{cluster}/core{core}"]
            require(link["cpu"] == entry["phandle"] and link["cpu"] not in seen and
                    cells(entry["reg"]) == (0, cpu << 8) and
                    cells(entry["qcom,freq-domain"]) == (*cells(node["phandle"]), index) and
                    cells(entry["capacity-dmips-mhz"]) == (capacity,), f"review CPU {cpu} topology")
            seen.add(link["cpu"])


def review(trees, table, tmp, tools, report):
    from pjd110_cooling import cooling, write_report
    from pjd110_sources import source_nodes, bcl_routes
    cooling_rows = None
    bases, combinations = {}, Counter()
    while trees:
        size, = cells(trees[4:8])
        tree = props(trees[:size])
        soc = cells(tree["/"]["qcom,msm-id"])
        require(len(soc) == 2 and soc not in bases and tree["/chosen"]["bootargs"], "unexpected DTB")
        path = tmp / f"base-{len(bases)}"
        path.write_bytes(trees[:size])
        bases[soc] = path
        trees = trees[size:]
    magic, total, head, stride, count, start, page, version = cells(table[:32])
    require(len(bases) == 8 and (magic, head, stride, count, start, page, version)
            == (0xd7b7ab1e, 32, 32, 12, 32, 4096, 0) and total <= len(table), "review DT table")
    rows = ["overlay_index\tproject_id\thw_ids\tsoc_id\trevision\tbase_index"]
    overlay, merged = tmp / "overlay", tmp / "merged"
    for i in range(count):
        pos = start + stride * i
        size, off = cells(table[pos:pos + 8])
        require(off >= start + count * stride and off + size <= total, "DTBO bounds")
        data = table[off:off + size]
        root = props(data)["/"]
        project, = cells(root["oplus,project-id"])
        hw = cells(root["oplus,hw-id"])
        ids = cells(root["qcom,msm-id"])
        require(ids[::2] == (557, 577) and ids[1] == ids[3] and cells(root["qcom,board-id"]) == (8, 0)
                and root["model"].endswith(b",waffle\0"), "unexpected overlay")
        overlay.write_bytes(data)
        for pair in zip(ids[::2], ids[1::2]):
            base = bases[pair]
            subprocess.run([tools / "ufdt_apply_overlay", base, overlay, merged],
                           check=True, stdout=subprocess.DEVNULL)
            tree = props(merged.read_bytes(), complete=True)
            storage(tree)
            power(tree)
            cpu_domains(tree)
            mapping = cooling(tree)
            source_nodes(tree)
            bcl_routes(tree)
            require(cooling_rows is None or mapping == cooling_rows, "cooling differs across overlays")
            cooling_rows = mapping
            merged.unlink()
            combinations[(project, hw, *pair)] += 1
            rows.append(f"{i}\t{project}\t{','.join(map(str, hw))}\t{pair[0]}\t{pair[1]}\t{base.stem[5:]}")
    expected = Counter((p, h, s, r) for p in (22825, 22877) for h in ((24, 16), (40, 25, 32, 33), (8, 9))
                       for s in (557, 577) for r in (65536, 131072))
    require(combinations == expected, "incomplete SoC/revision coverage")
    write_report(report, cooling_rows)
    (report / "pjd110-dt.tsv").write_text("\n".join(rows) + "\n")
    print("8 base DTBs, 12 overlays, 24 matching merges. UFS/PHY, ICE windows, fastmap and MSI checked.")
    print("PDC, CPUCP, SCMI, QMP, SPMI, RTC, PON, RPMh and DCVS topology checked.")
    print("PJD110 CPU map, four EPSS windows, capacity and cycle-counter routing checked.")
