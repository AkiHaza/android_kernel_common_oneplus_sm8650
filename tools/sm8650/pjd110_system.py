# SPDX-License-Identifier: GPL-2.0-only
"""Stage only the matching system-side GKI modules on the host. No partition images."""

from graphlib import TopologicalSorter
from pathlib import Path
import shutil
import subprocess

from verify_gunyah import compare_imports, crc_table, normalize, register, require, run


TARGET = "6.18.70-android17-6-g9a2b741e3933-4k"
TIPC = "net-pf-16-proto-4-type-30"
EXTRA = {"crc-ccitt.ko", "pwrseq-core.ko"}


def targets(stock):
    require(stock.count("diag.ko") == 1 and "tipc_diag.ko" not in stock, "review TIPC rename")
    names = ["tipc_diag.ko" if n == "diag.ko" else n for n in stock]
    require(len(set(names)) == len(names) and not ({"zram.ko", "zsmalloc.ko"} & set(names)),
            "system request duplicate or zram provider conflict")
    return names


def check_graph(ordered, files, deps):
    require(len(ordered) == len(set(ordered)) and set(ordered) <= files.keys(), "missing system request")
    reached = set(ordered)
    while True:
        expanded = reached | {d for n in reached for d in deps[n]}
        require(expanded <= files.keys(), "missing system dependency")
        if expanded == reached:
            break
        reached = expanded
    require(reached == files.keys() and reached - set(ordered) == EXTRA and
            "crc-ccitt.ko" in deps.get("mac802154.ko", set()) and
            "pwrseq-core.ko" in deps.get("hci_uart.ko", set()), "review additional system dependencies")
    tuple(TopologicalSorter(deps).static_order())


def depmod(base, symvers):
    result = subprocess.run(["depmod", "-b", base, "-e", "-E", symvers, TARGET], capture_output=True,
                            text=True, check=True)
    require(not result.stdout and not result.stderr, f"depmod: {result.stderr} {result.stdout}")


def check_union(base, symvers, devices, previous, report):
    # Prove the two independent depmod graphs stay unchanged when placed together.
    dest = base / "lib/modules" / TARGET
    before = (dest / "modules.dep").read_text().splitlines() + previous.read_text().splitlines()
    all_names = {normalize(Path(line.split(":")[0]).stem) for line in before}
    require(len(all_names) == len(before), "duplicate GKI and device module names")
    (dest / "extra").mkdir()
    with (dest / "modules.order").open("a") as out:
        for name, path in sorted(devices.items()):
            shutil.copyfile(path, dest / "extra" / name)
            out.write(f"extra/{name}\n")
    depmod(base, symvers)
    after = (dest / "modules.dep").read_text().splitlines()

    def graph(rows):
        return {key: sorted(rest.split()) for key, rest in (line.split(":", 1) for line in rows)}

    require(len(after) == len(before) and graph(after) == graph(before), "changed joint dependency graph")
    shutil.copyfile(dest / "modules.dep", report / "combined-modules.dep")
    print(f"Combined depmod clean for {len(after)} modules. Both dependency sets preserved.")


def stage(gki, symvers, stock_system, sd, tmp, report, devices, previous):
    require((gki / "kernel.release").read_text().strip() == TARGET, "wrong target kernel release")
    ordered = targets(sd)
    files = {}
    wanted = set(ordered) | EXTRA
    for folder in ("arch", "drivers", "fs", "kernel", "lib", "mm", "net", "sound", "crypto"):
        for path in (gki / folder).rglob("*.ko"):
            if path.name in wanted:
                require(path.name not in files and path.read_bytes() == (gki / path.name).read_bytes(),
                        f"ambiguous or different GKI file: {path.name}")
                files[path.name] = path
    require(files.keys() == wanted, "incomplete GKI files")
    old = stock_system / "kernel/net/tipc/diag.ko"
    for path in (old, files["tipc_diag.ko"]):
        require(run("modinfo", "-F", "alias", path) == TIPC and run("modinfo", "-F", "depends", path) == "tipc",
                "review TIPC alias and provider")

    base = tmp / "system-stage"
    dest = base / "lib/modules" / TARGET
    dest.mkdir(parents=True)
    for name in ("modules.builtin", "modules.builtin.modinfo"):
        shutil.copyfile(gki / name, dest / name)
    names = ordered + sorted(EXTRA)
    relative = {name: Path("kernel") / files[name].relative_to(gki) for name in names}
    keys = {normalize(Path(n).stem): n for n in names}
    require(len(keys) == len(names), "ambiguous normalized system names")
    providers, graph, imports, keys_seen = {}, {}, {}, set()
    symbols = symvers.read_text().splitlines()
    kernel = crc_table("\n".join(s for s in symbols if s.split()[2] == "vmlinux"))
    register(providers, "vmlinux", kernel)
    for key, name in keys.items():
        path = files[name]
        output = dest / relative[name]
        output.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(path, output)
        magic = run("modinfo", "-F", "vermagic", path).split()
        require(magic and magic[0] == TARGET and "modversions" in magic and run("modinfo", "-F", "name", path) == key
                and run("modinfo", "-F", "sig_id", path) == "PKCS#7" and "AArch64" in run("readelf", "-h", path),
                f"review system module metadata: {name}")
        keys_seen.add(run("modinfo", "-F", "sig_key", path))
        sections = set(run("readelf", "-SW", path).split())
        require({"__versions", "__version_ext_names", "__version_ext_crcs"} <= sections, f"versions: {name}")
        exports = crc_table(run("modprobe", "--show-exports", path)) if "__ksymtab" in sections else {}
        owner = str(path.relative_to(gki).with_suffix(""))
        require(exports == crc_table("\n".join(s for s in symbols if s.split()[2] == owner)),
                f"system export mismatch: {name}")
        register(providers, key, exports)
        imports[key] = crc_table(run("modprobe", "--show-modversions", path))
        undefined = {s.split()[7] for s in run("readelf", "-Ws", path).splitlines()
                     if len(s.split()) >= 8 and s.split()[4:7] == ["GLOBAL", "DEFAULT", "UND"]}
        require(undefined == imports[key].keys() - {"module_layout"}, f"system import mismatch: {name}")
        graph[key] = {normalize(s) for s in run("modinfo", "-F", "depends", path).split(",") if s}
    require(len(keys_seen) == 1 and "" not in keys_seen, "mixed or missing GKI signature identifiers")
    for key in keys:
        compare_imports(key, imports[key], providers, graph[key])
    deps = {keys[k]: {keys[d] for d in group} for k, group in graph.items()}
    check_graph(ordered, files, deps)
    for name, entries in (("modules.order", names), ("modules.load", ordered)):
        (dest / name).write_text("".join(str(relative[n]) + "\n" for n in entries))
    depmod(base, symvers)
    rows = (dest / "modules.dep").read_text().splitlines()
    by_path = {str(rel): key for key, rel in relative.items()}
    require(len(rows) == len(files) and {r.split(":")[0] for r in rows} == by_path.keys(),
            "incomplete system dependency index")
    for line in rows:
        lhs, rhs = line.split(":", 1)
        full = {by_path[n] for n in rhs.split()}
        root = by_path[lhs]
        expected = set(deps[root])
        while expected:
            more = set().union(*(deps[n] for n in expected)) - expected
            if not more:
                break
            expected.update(more)
        require(full == expected, f"system dependency index mismatch: {root}")
    require(list((base / "lib/modules").glob("*/modules.load")) == [dest / "modules.load"],
            "ambiguous versioned modules.load")
    rows = ["stock_request\ttarget_path\timports\tdirect_dependencies"]
    for stock, name in zip(sd + ["-"] * len(EXTRA), names):
        key = normalize(Path(name).stem)
        rows.append(f"{stock}\t{relative[name]}\t{len(imports[key])}\t{','.join(sorted(deps[name])) or '-'}")
    (report / "pjd110-system.tsv").write_text("\n".join(rows) + "\n")
    for name in ("modules.load", "modules.dep"):
        shutil.copyfile(dest / name, report / ("system-" + name))
    count = sum(map(len, imports.values()))
    cross = sum(providers[s][0] != "vmlinux" for table in imports.values() for s in table)
    print(f"Host-only system GKI: {len(ordered)} requests, {len(files)} files, {count} CRCs, {cross} cross-module.")
    print("System depmod clean. PKCS#7 metadata only, no signature trust or Android loader test.")
    check_union(base, symvers, devices, previous, report)
    return files
