# SPDX-License-Identifier: GPL-2.0-only
"""Compare a private, read-only PJD110 snapshot with the pinned CN01 inputs.

Only firmware basenames, counts and classification flags enter the report.
No module is inserted and no vendor script is executed.
"""

from collections import Counter, defaultdict
import csv
from hashlib import sha256
from pathlib import Path
import re
import struct

from pjd110_images import BUILD, DOCS, RELEASE
from pjd110_system import stage
from verify_gunyah import crc_table, normalize, require, run


SECTIONS = ("identity", "partitions", "loader", "modules", "notes", "drivers", "policies", "cooling", "end")
RELOAD = {"rmnet_shs.ko", "rmnet_perf.ko", "rmnet_offload.ko"}
SCRIPTS = {
    "/vendor/bin/vendor_modprobe.sh": "vendor.sh",
    "/vendor/bin/system_dlkm_modprobe.sh": "system.sh",
    "/vendor/etc/init/hw/init.qti.kernel.rc": "kernel.rc",
    "/vendor/etc/init/nicmd.rc": "nic.rc",
}


def sections(text):
    result = {}
    current = None
    for line in text.splitlines():
        if line.startswith("# "):
            current = line[2:]
            require(current not in result, "duplicate snapshot section")
            result[current] = []
        else:
            require(current is not None and line, "malformed snapshot")
            result[current].append(line)
    require(tuple(result) == SECTIONS and not result["end"], "truncated or reordered snapshot")
    return result


def unique(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, "duplicate key in baseline")
        out[key] = value
    return out


def identity(parts, report):
    props = unique(line.split("=", 1) for line in parts["identity"])
    expected = {"ro.build.display.id": BUILD, "kernel": RELEASE, "page_size": "4096",
                "mode": "Enforcing", "ro.soc.model": "SM8650", "project": "22825", "ftm": "0",
                "ro.boot.audio": "", "ro.boot.load_modules_parallel": "true",
                "ro.vendor.qti.load_dlkm.service": "", "init.svc.gki.modprobe": "stopped",
                "init.svc.vendor.modprobe": "stopped", "init.svc.load_dlkm": "",
                "vendor.all.modules.ready": "1", "sys.boot_completed": "1"}
    require(expected.items() <= props.items(), "review CN01 identity or loader branch")
    major, minor = map(int, props["revision"].split("."))
    with (report / "pjd110-dt.tsv").open() as f:
        selected = [r for r in csv.DictReader(f, delimiter="\t")
                    if r["base_index"] == props["ro.boot.dtb_idx"]
                    and r["overlay_index"] == props["ro.boot.dtbo_idx"]
                    and r["project_id"] == props["project"] and r["soc_id"] == props["soc"]
                    and r["revision"] == str((major << 16) | minor)
                    and props["pcb"] in r["hw_ids"].split(",")]
    require(len(selected) == 1, "review active DTB/DTBO pairing")
    print("Selected DTB/DTBO", selected[0]["base_index"], selected[0]["overlay_index"])
    policies = unique((key, fields) for key, *fields in (s.split("\t") for s in parts["policies"]))
    groups = {"policy0": "0 1", "policy2": "2 3 4", "policy5": "5 6", "policy7": "7"}
    require(policies == {k: [v, "qcom-cpufreq-hw", "uag"] for k, v in groups.items()},
            "review cpufreq domains or active governor")
    with (report / "pjd110-cooling.tsv").open() as f:
        expected = Counter((r["zone"], r["cooling_device"], r["trip_raw"], r["hysteresis_raw"])
                           for r in csv.DictReader(f, delimiter="\t"))
    observed = Counter(tuple(s.split()) for s in parts["cooling"])
    require(not expected - observed, "missing or changed CPU cooling route")
    extra = observed - expected
    require(not extra or extra == {("pm8550vs_e_tz", "thermal-pause-1C", "95000", "0"): 1},
            "review extra CPU cooling bindings")
    print("Four UAG domains. CPU cooling bindings", observed.total(), "distinct", len(observed))


def check_partitions(lines, firmware):
    pinned = {Path(p).stem: (firmware / p, digest) for digest, p in
              (s.split() for s in (DOCS / "pjd110-inputs.sha256").read_text().splitlines())}
    actual = unique((name, (int(size), digest)) for name, size, digest in map(str.split, lines))
    require(actual.keys() == {"boot", "init_boot", "vendor_boot", "dtbo", "vendor_dlkm", "system_dlkm"},
            "incomplete partition evidence")
    delta = set()
    for name, (size, digest) in actual.items():
        path, reference = pinned[name]
        require(size == path.stat().st_size and re.fullmatch("[0-9a-f]{64}", digest),
                f"review size or hash of {name}")
        if digest != reference:
            delta.add(name)
    require(delta <= {"init_boot"}, "non-stock boot, DT or DLKM baseline")
    print("All six sizes match. init_boot", "differs, retain current partition" if delta else "matches CN01")


def loader_inputs(lines, tmp, vendor, system):
    require(lines[:2] == ["/vendor_dlkm/lib/modules", "/system_dlkm/lib/modules"], "review module links")
    files = {path: tmp / name for path, name in SCRIPTS.items()}
    files["/vendor_dlkm/lib/modules/modules.load"] = vendor / "modules.load"
    files[f"/system_dlkm/lib/modules/{RELEASE}/modules.load"] = system / "modules.load"
    actual = unique((name, digest) for digest, name in map(str.split, lines[2:]))
    require(actual == {"/proc/1/root" + k: sha256(v.read_bytes()).hexdigest() for k, v in files.items()},
            "review init namespace, scripts or multiple version trees")


def blocklist(path):
    return [s.split()[1] for s in path.read_text().splitlines() if s.startswith("blocklist ")]


def requests(order, blocked, system=False):
    # Mirror grep -w on the script's original path, including hyphen handling.
    require(all(re.fullmatch(r"[\w-]+", n) for n in blocked), "review blocklist syntax")
    patterns = [n.replace("-", "[-_]" if system else "_") for n in blocked]
    pattern = re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.ASCII) if blocked else None
    return [Path(name).name for name in dict.fromkeys(order) if not pattern or not pattern.search(name)]


def stages(vendor, system):
    require(not (vendor / "modules.audio.legacy.blocklist").exists(), "review audio selection")
    raw = (vendor / "modules.load").read_text().splitlines()
    require(all(re.fullmatch(r"[\w.-]+\.ko", n) for n in raw), "review vendor module paths")
    vd = requests(raw, blocklist(vendor / "modules.blocklist") + ["qca_cld3_qca6750"])
    sd = requests((system / "modules.load").read_text().splitlines(),
                  blocklist(vendor / "system_dlkm.modules.blocklist") + ["zram", "zsmalloc"], system=True)
    require(len(vd) == 430 and vd[0] == "msm_sysstats.ko" and len(sd) == 54 and sd[0] == "gzvm.ko"
            and RELOAD <= set(vd) and not set(sd) & set(vd), "review stock requests or first modules")
    return vd, sd


def note_hash(build_id):
    # CN01 ELF64 little-endian NT_GNU_BUILD_ID, 4-byte GNU name and 20-byte descriptor.
    require(re.fullmatch("[0-9a-f]{40}", build_id), "unexpected GNU build ID")
    return sha256(struct.pack("<III", 4, 20, 3) + b"GNU\0" + bytes.fromhex(build_id)).hexdigest()


def check_notes(parts, modules):
    keys = unique((normalize(path.stem), name) for name, path in modules.items())
    states = unique(map(str.split, parts["modules"]))
    require(set(states.values()) == {"Live"}, "module list changed during sampling")
    notes = unique((path, digest) for digest, path in map(str.split, parts["notes"]))
    drivers = unique((key, (int(n), int(bound))) for key, n, bound in map(str.split, parts["drivers"]))
    # Extra modules outside CN01 are counted only and may have no sysfs entry.
    stock = keys.keys() & states.keys()
    require(stock and stock <= drivers.keys() and "qcom_tlmm_vm_irqchip" not in drivers,
            "review sysfs inventory or TLMM")
    result = {}
    for key in sorted(stock):
        name = keys[key]
        build_id, = re.findall(r"Build ID: ([0-9a-f]+)", run("readelf", "-n", modules[name]))
        require(notes.get(f"/sys/module/{key}/notes/.note.gnu.build-id") == note_hash(build_id),
                f"review missing or different build ID for {name}")
        result[name] = drivers[key]
    print("Matched stock module notes", len(result), "other live modules", len(states) - len(result))
    return result


def check_crc(records, symvers):
    target = crc_table("\n".join(s for s in symvers.read_text().splitlines() if s.split()[2] == "vmlinux"))
    layout = {imports["module_layout"] for imports, _, _ in records.values()}
    require(len(layout) == 1 and "module_layout" in target, "missing or mixed module_layout evidence")
    old, = layout
    require(old != target["module_layout"], "reassess target CRC and full ABI before any compatibility claim")
    counts = {name: sum(imports[k] != target[k] for k in imports.keys() & target.keys() if k != "module_layout")
              for name, (imports, _, _) in records.items()}
    print(f"module_layout 0x{old:08x} -> 0x{target['module_layout']:08x} differs for {len(records)} files.",
          sum(v > 0 for v in counts.values()), "also differ on other common kernel imports.")
    return counts


def external_edges(records, hard, vd, sd, dep):
    """Use all copies of a symbol, then resolve against filtered requests and CRC."""
    owners = defaultdict(set)
    for name, (_, exports, _) in records.items():
        for symbol, crc in exports.items():
            owners[symbol, crc].add(name)
    selected = hard | set(vd) | set(sd)
    edges = defaultdict(set)
    for name in vd:
        for symbol, crc in records[name][0].items():
            matches = owners.get((symbol, crc))
            if not matches:
                continue  # No module export in this set. Core imports are checked separately.
            active = selected & matches
            require(len(active) == 1, f"review stock providers for {name} {symbol}")
            provider, = active
            if provider not in dep[name]:
                require(provider in hard or provider in sd, f"missing vendor dependency for {name} {symbol}")
                edges[name, provider].add(symbol)
    return edges


def report_edges(report, edges, hard, live):
    require(edges.get(("msm_sysstats.ko", "qcom_dma_heaps.ko")) == {"qcom_is_dma_buf_file"}
            and edges.get(("rmnet_shs.ko", "sched-walt.ko")) == {"walt_get_cpus_taken", "walt_get_cpus_in_state1"},
            "review first vendor request or rmnet reload")
    rows = ["vendor_request\tprovider\tstage\timports\tconsumer_live\tprovider_live"]
    for (name, provider), symbols in sorted(edges.items()):
        stage_name = "early" if provider in hard else "system"
        rows.append("\t".join((name, provider, stage_name, ",".join(sorted(symbols)),
                              str(int(name in live)), str(int(provider in live)))))
    (report / "pjd110-cross-stage.tsv").write_text("\n".join(rows) + "\n")
    print("Vendor dependencies outside vendor index:", len({key[0] for key in edges}), "consumers,",
          len(edges), "edges,", sum(map(len, edges.values())), "imports.")


def audit(args, tmp, report, modules, hard, records, candidates, vendor_deps):
    parts = sections(args.baseline.read_text())
    identity(parts, report)
    check_partitions(parts["partitions"], args.firmware)
    vendor = tmp / "vendor_dlkm/lib/modules"
    system = tmp / "system_dlkm/lib/modules" / RELEASE
    loader_inputs(parts["loader"], tmp, vendor, system)
    vd, sd = stages(vendor, system)
    live = check_notes(parts, modules)
    report_edges(report, external_edges(records, hard, vd, sd, vendor_deps), hard, live)
    conflicts = check_crc(records, args.target_symvers)
    request = hard | set(vd + sd)
    require(request <= modules.keys(), "unexpected names in load requests")
    print("Stock early hard closure and filtered late requests: early", len(hard), "vendor", len(vd),
          "system", len(sd), "unique", len(request))
    print("Requested but not live:", sorted(request - live.keys()))
    print("Live outside requests:", sorted(live.keys() - request))
    for label, names in (("early", hard), ("vendor", set(vd)), ("system", set(sd)), ("all", set(modules))):
        print(label, "resident", len(names & live.keys()), "with device candidate basename",
              len(names & live.keys() & candidates.keys()))
    rows = ["module\tearly_hard\tvendor_request\tsystem_request\treload\tlive_build_id_match"
            "\tdrivers\tbound_links\tdevice_candidate_name\tother_kernel_crc_differences"]
    for name in sorted(modules):
        flags = [int(name in group) for group in (hard, vd, sd, RELOAD, live)]
        rows.append("\t".join(map(str, (name, *flags, *live.get(name, ("-", "-")),
                                        int(name in candidates), conflicts[name]))))
    (report / "pjd110-boot.tsv").write_text("\n".join(rows) + "\n")
    files = stage(args.bin / "common/kernel_aarch64", args.target_symvers, system, sd, tmp, report,
                  candidates, args.candidate / "modules.dep")
    return files
