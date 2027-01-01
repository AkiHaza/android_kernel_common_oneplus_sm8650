#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Recompute the CN01 inventory and compare it with the EX01 tables and local 6.18 outputs."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from pjd110_images import DOCS, RELEASE, extract
from verify_gunyah import crc_table, normalize, require, run


def index(paths):
    result = {}
    for path in paths:
        require(path.is_file() and not path.is_symlink() and path.name not in result,
                f"unexpected module: {path}")
        result[path.name] = path
    return result


def copies(left, right):
    common = left.keys() & right.keys()
    for name in common:
        require(left[name].read_bytes() == right[name].read_bytes(), f"copies differ: {name}")
    return len(common)


def load(path):
    return [Path(s.strip()).name for s in path.read_text().splitlines()
            if s.strip() and not s.lstrip().startswith("#")]


def dependencies(path):
    graph = {}
    for line in path.read_text().splitlines():
        name, refs = line.split(":", 1)
        key = Path(name).name
        require(key.endswith(".ko") and key not in graph, f"invalid dependency: {key}")
        graph[key] = {Path(r).name for r in refs.split()}
    return graph


def closure(start, graph):
    selected = set(start)
    while True:
        missing = selected - graph.keys()
        require(not missing, f"missing modules.dep entries: {sorted(missing)}")
        more = set().union(*(graph[n] for n in selected)) - selected
        if not more:
            return selected
        selected |= more


def soft_dependencies(rd, hard, graph):
    files = {normalize(Path(n).stem): n for n in graph}
    require(len(files) == len(graph), "ambiguous normalized module name")
    extra = defaultdict(set)
    for line in (rd / "modules.softdep").read_text().splitlines():
        if line.startswith("softdep "):
            name, items = line.split(maxsplit=2)[1:]
            for dep in re.sub(r"(?:pre|post):", " ", items).split():
                extra[normalize(name)].add(normalize(dep))
    selected = set(hard)
    while True:
        requests = set().union(*(extra[normalize(Path(n).stem)] for n in selected))
        expanded = closure(selected | {files[n] for n in requests if n in files}, graph)
        if expanded == selected:
            break
        selected = expanded
    unresolved = requests - files.keys()
    aliases = [line.split()[1] for line in (rd / "modules.alias").read_text().splitlines()
               if line.startswith("alias ")]
    blocked = {normalize(line.split()[1]) for line in (rd / "modules.blocklist").read_text().splitlines()
               if line.startswith("blocklist ")}
    require(not any(fnmatchcase(n, alias) for n in unresolved for alias in aliases), "review aliases")
    require(not blocked & {normalize(Path(n).stem) for n in selected}, "review early blocklist")
    require(selected - hard == {"msm_performance.ko"} and unresolved == {"qcom_tlmm_vm_irqchip"},
            "review soft dependency selection")
    print("Stock softdeps add msm_performance.ko. No ramdisk file or alias for qcom_tlmm_vm_irqchip.")


def reference(table, key):
    with (DOCS / f"cph2573-{table}.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), f"duplicate {table} reference")
    return result


def compare_layout(groups, orders, hard):
    ref = reference("modules", "module")
    modules = groups[0] | groups[1] | groups[2]
    require(ref.keys() == modules.keys(), "module sets differ")
    for field, inventory in zip(("ramdisk", "vendor_dlkm", "system_dlkm", "hard_closure"), (*groups, hard)):
        require({n for n in ref if ref[n][field] == "1"} == set(inventory), f"{field} set differs")
    for field, order in zip(("first_index", "vendor_indices", "recovery_indices", "system_index"), orders):
        positions = defaultdict(list)
        for i, n in enumerate(order, 1):
            positions[n].append(str(i))
        require(positions.keys() <= ref.keys() and
                all((",".join(positions[n]) or "-") == ref[n][field] for n in ref), f"{field} differs")
    delta = {n: (int(ref[n]["bytes"]), p.stat().st_size) for n, p in modules.items()
             if int(ref[n]["bytes"]) != p.stat().st_size}
    require(delta == {"kheaders.ko": (4029849, 4030105)}, f"unexpected size delta: {delta}")
    print("636 basenames, locations, four ordered lists including duplicates and hard closure match EX01.")
    print("Size difference EX01 -> CN01:", delta, "No cross-region binary identity assumed.")


def inspect(path):
    imports = crc_table(run("modprobe", "--show-modversions", path))
    require("module_layout" in imports, f"missing stock versions: {path.name}")
    exports = {}
    if {"__ksymtab", "__ksymtab_gpl"} & set(run("readelf", "-SW", path).split()):
        exports = crc_table(run("modprobe", "--show-exports", path))
    return path.name, (imports, exports, run("modinfo", "-F", "vermagic", path).split()[0])


def compare_symbols(args, modules, hard, system):
    table = reference("symbols", "symbol")
    layout = reference("modules", "module")
    kernel = args.bin / "common/kernel_aarch64_raw_kmi_symbol_list/abi_symbollist.raw"
    allowed = set(kernel.read_text().splitlines())
    require(len(allowed) == 10113, "review baseline ACK symbol list")
    with ThreadPoolExecutor(2) as pool:
        records = dict(pool.map(inspect, modules.values()))
    providers = defaultdict(set)
    for _, exports, _ in records.values():
        for symbol, crc in exports.items():
            providers[symbol].add(crc)
    review = {}
    for n, (imports, _, _) in records.items():
        require(all(imports[s] in providers[s] for s in imports.keys() & providers.keys()),
                f"no matching stock provider CRC for {n}")
        review[n] = imports.keys() - providers.keys() - allowed
        require(len(review[n]) == int(layout[n]["review_count"]), f"review count differs: {n}")
    require(set().union(*review.values()) == table.keys() and
            all(s in review[row["example_module"]] for s, row in table.items()), "symbol set differs")
    for key, group in (("early", hard), ("vendor", modules.keys() - system.keys()), ("system", system)):
        users = Counter(s for n in group for s in review[n])
        require(all(users[s] == int(row[key + "_users"]) for s, row in table.items()),
                f"{key}: symbol user counts differ")
        versions = Counter(records[n][2] for n in group)
        print(key, len(group), "symbols for review", len(users), "vermagic", sorted(versions.items()))
        if key == "system":
            require(versions == {RELEASE: 60}, "unexpected system release")
    print(len(table), "review symbols match EX01 including all user counts and example consumers.")
    return layout, records


def size_check(lz4, tmp, label, files, selected):
    path = tmp / (label + ".lz4")
    total = sum(files[n].stat().st_size for n in selected)
    with path.open("xb") as out, subprocess.Popen([lz4, "-1", "-c"], stdin=subprocess.PIPE,
                                                   stdout=out) as proc:
        with proc.stdin:
            for name in sorted(selected):
                with files[name].open("rb") as src:
                    shutil.copyfileobj(src, proc.stdin)
        require(proc.wait() == 0, f"{label}: compression failed")
    print(label, len(selected), "raw", total, "LZ4 -1", path.stat().st_size)
    path.unlink()


def ddk_selection(deps, candidates):
    from core_modules import ddk_names
    expect = {"sched-walt.ko", "gunyah_qcom.ko", "ufs_qcom.ko", "oplus_bsp_sched_assist.ko",
              "oplus_bsp_frame_boost.ko", "oplus_bsp_eas_opt.ko"}
    if len(candidates) > len(expect):
        from waffle_sched import EXTRA
        expect.update(n + ".ko" for n in EXTRA)
        if "msm_performance.ko" in candidates:
            expect.add("msm_performance.ko")
            if "thermal_pause.ko" in candidates:
                from waffle_cooling import NAMES
                expect.update(n + ".ko" for n in NAMES)
                if "qcom_tsens.ko" in candidates:
                    import waffle_sensors
                    expect.update(n + ".ko" for n in waffle_sensors.NAMES)
        require(len(deps) == 82 + len(expect), "extended CPU candidates require waffle_power")
    require(set(candidates) == expect, "review isolated Kbuild outputs")
    for power in (False, True):
        names = ddk_names(power)
        if {n + ".ko" for n in names} | expect == set(deps):
            return names, power
    raise ValueError("unrecognized candidate dependency graph")


def compare_build(args, tmp, report, order, hard, graph):
    device = args.bin / "device/oneplus/sm8650"
    candidates = index((args.candidate / "modules").glob("*.ko"))
    deps = dependencies(args.candidate / "modules.dep")
    names, power = ddk_selection(deps, candidates)
    ddk = index(device / n / (n + ".ko") for n in names)
    built = ddk | candidates
    require(len(built) == len(names) + len(candidates), "overlapping DDK and candidate modules")
    if power:
        from power_checks import compare_stock
        compare_stock(tmp / "ramdisk0", built)
    if len(candidates) > 6:
        import waffle_sched
        waffle_sched.compare_stock(tmp / "ramdisk0", candidates)
    if "thermal_pause.ko" in candidates:
        import waffle_cooling
        for name in waffle_cooling.NAMES:
            key = name + ".ko"
            waffle_cooling.check(tmp / "ramdisk0" / key, stock=True)
            waffle_cooling.check(candidates[key])
        print("CN01 CPU cooling exports, WALT and hotplug providers and the statistics hook checked.")
    if "qcom_tsens.ko" in candidates:
        import waffle_sensors
        for name in waffle_sensors.NAMES:
            key = name + ".ko"
            waffle_sensors.check(tmp / "ramdisk0" / key, stock=True)
            waffle_sensors.check(candidates[key])
        print("CN01 TSENS, BCL and thermal history exports and direct providers checked.")
    matched = hard & built.keys()
    needed = closure(matched, deps)
    soft = candidates.keys() & {"msm_performance.ko"}
    if soft:
        from waffle_performance import check
        check(tmp / "ramdisk0/msm_performance.ko")
        check(candidates["msm_performance.ko"])
        require(not soft & hard and "post: msm_performance" in
                run("modinfo", "-F", "softdep", ddk["sched-penalty.ko"]).splitlines(),
                "check sched_penalty soft dependency")
    require(len(ddk.keys() & hard) == (74 if power else 54) and candidates.keys() - soft <= hard
            and needed - hard == {"icc-clk.ko"} and "icc-clk.ko" in deps["ufs_qcom.ko"],
            "early 6.18 dependencies changed")
    require("icc_clk" in {normalize(n) for n in run("modinfo", "-F", "depends", ddk["clk-qcom.ko"]).split(",")},
            "review clock provider")
    for n in needed:
        require({normalize(s) for s in run("modinfo", "-F", "depends", built[n]).split(",") if s}
                <= {normalize(Path(s).stem) for s in deps[n]}, f"unlisted provider for {n}")
    rows = ["index\tmodule\tbuild_6_18\tstock_dep_count\tcandidate_dep_count"]
    for n in [*order, *sorted(hard - set(order))]:
        pos = str(order.index(n) + 1) if n in order else "-"
        kind = "ddk" if n in ddk else "candidate" if n in candidates else "pending"
        count = str(len(deps[n])) if n in deps else "-"
        rows.append(f"{pos}\t{n}\t{kind}\t{len(graph[n])}\t{count}")
    (report / "pjd110-early.tsv").write_text("\n".join(rows) + "\n")
    (report / "matched-closure.txt").write_text("".join(n + "\n" for n in sorted(needed)))
    print(f"{len(hard)} stock hard closure: {len(ddk.keys() & hard)} DDK, {len(candidates.keys() & hard)} candidates, "
          f"{len(hard - matched)} pending.")
    print(f"The {len(matched)} matching names need {len(needed)} local modules including icc-clk.ko. "
          "Not a load order.")
    size_check(args.lz4, tmp, "partial-6.18", built, needed)
    if soft:
        expanded = closure(matched | soft, deps)
        require(expanded - needed == soft, "review additional providers for msm_performance")
        (report / "matched-with-performance.txt").write_text("".join(n + "\n" for n in sorted(expanded)))
        print("Stock and candidate MSM performance exports, WALT, PMU and SCMI dependencies checked.")
        size_check(args.lz4, tmp, "partial-with-performance", built, expanded)
    return built


def inventory(args, tmp, report):
    rd = tmp / "ramdisk0"
    vd = tmp / "vendor_dlkm/lib/modules"
    sd = tmp / "system_dlkm/flatten/lib/modules"
    versioned = tmp / "system_dlkm/lib/modules" / RELEASE
    r, v, s = (index(path.glob("*.ko")) for path in (rd, vd, sd))
    other = index(versioned.rglob("*.ko"))
    require((len(r), len(v), len(s), len(other)) == (484, 433, 60, 60)
            and copies(r, v) == 341 and copies(s, other) == 60
            and not (r.keys() | v.keys()) & s.keys(), "review stock copies")
    print("341 ramdisk/vendor and 60 flat/versioned system pairs byte-identical within CN01.")
    orders = [load(p) for p in (rd / "modules.load", vd / "modules.load",
                                rd / "modules.load.recovery", sd / "modules.load")]
    first, vendor, recovery, system = orders
    require(len(first) == len(set(first)) == 143 and set(first + recovery) <= r.keys()
            and set(vendor) == v.keys() and set(system) == s.keys() and
            load(versioned / "modules.load") == system, "wrong list membership")
    graph = dependencies(rd / "modules.dep")
    require(graph.keys() == r.keys(), "incomplete ramdisk dependency table")
    hard = closure(first, graph)
    require(hard - set(first) == graph["oplus_bsp_dfr_reboot_speed.ko"] ==
            {"oplus_bsp_dfr_shutdown_speed.ko"}, "review DFR dependency")
    soft_dependencies(rd, hard, graph)
    modules = r | v | s
    compare_layout((r, v, s), orders, hard)
    from pjd110_sources import report_sources
    layout, records = compare_symbols(args, modules, hard, s)
    report_sources(report, layout, modules, hard, records)
    for label, group in (("stock-early", hard), ("stock-vendor", r | v), ("stock-all", modules)):
        size_check(args.lz4, tmp, label, modules, group)
    built = compare_build(args, tmp, report, first, hard, graph)
    if args.baseline:
        from pjd110_boot import audit
        gki = audit(args, tmp, report, modules, hard, records, built, dependencies(vd / "modules.dep"))
        size_check(args.lz4, tmp, "system-6.18", gki, gki.keys())
        size_check(args.lz4, tmp, "combined-6.18", built | gki, built.keys() | gki.keys())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "bin", "firmware", "candidate"):
        parser.add_argument(name, type=lambda p: Path(p).resolve(strict=True))
    parser.add_argument("--lz4", default="lz4")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--baseline", type=Path, help="private CN01 text from pjd110_live.sh")
    parser.add_argument("--target-symvers", type=Path, help="target 6.18 kernel Module.symvers")
    args = parser.parse_args()
    if bool(args.baseline) != bool(args.target_symvers):
        parser.error("--baseline and --target-symvers must be supplied together")
    os.environ["LC_ALL"] = "C"
    report = args.report.resolve()
    require(not report.is_relative_to(args.firmware), "report must be outside the firmware directory")
    report.mkdir()
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        extract(args, tmp, report)
        inventory(args, tmp, report)
    print("Static checks only. No phone access, kernel load or firmware scripts executed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
