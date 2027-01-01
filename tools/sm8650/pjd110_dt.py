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


def props(data):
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
            if path in ("/", "/chosen", UFS, PHY):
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


def review(trees, table, tmp, tools, report):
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
            storage(props(merged.read_bytes()))
            merged.unlink()
            combinations[(project, hw, *pair)] += 1
            rows.append(f"{i}\t{project}\t{','.join(map(str, hw))}\t{pair[0]}\t{pair[1]}\t{base.stem[5:]}")
    expected = Counter((p, h, s, r) for p in (22825, 22877) for h in ((24, 16), (40, 25, 32, 33), (8, 9))
                       for s in (557, 577) for r in (65536, 131072))
    require(combinations == expected, "incomplete SoC/revision coverage")
    (report / "pjd110-dt.tsv").write_text("\n".join(rows) + "\n")
    print("8 base DTBs, 12 overlays, 24 matching merges. UFS/PHY, ICE windows, fastmap and MSI checked.")
