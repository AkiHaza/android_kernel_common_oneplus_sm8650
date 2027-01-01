#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Match an offline boot inventory against literal build declarations, without executing them."""

import argparse
import ast
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re
import subprocess
import sys


def declarations(path, root, call, key):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or ast.unparse(node.func) != call:
            continue
        args = {kw.arg: kw.value for kw in node.keywords}
        name = ast.literal_eval(args[key])
        cfg = getattr(args.get("config"), "value", "-")
        yield name, f"{path.relative_to(root)}#{node.lineno}", cfg


def kbuild(path, root, kind):
    obj = re.compile(r"^\s*obj-\$\((CONFIG_\w+)\)\s*[:+]?=\s*([\w-]+)\.o(?:\s|$)")
    for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
        match = obj.match(line)
        if match:
            cfg, name = match.groups()
            yield name + ".ko", (kind, f"{path.relative_to(root)}#{n}", cfg)


def index_sources(soc, vendor):
    result = defaultdict(list)
    for path in sorted(soc.rglob("modules.bzl")):
        for name, loc, cfg in declarations(path, soc, "registry.register", "out"):
            result[name].append(("qcom-ddk", loc, cfg))

    paths = subprocess.check_output(
        ["git", "-C", str(vendor), "ls-files", "-z", "vendor/oplus"]
    ).decode().split("\0")
    for rel in paths:
        path = vendor / rel
        if path.is_symlink():
            continue
        if path.name == "oplus_local_modules.bzl":
            for name, loc, cfg in declarations(path, vendor, "define_oplus_ddk_module", "name"):
                result[name + ".ko"].append(("oplus-ddk", loc, cfg))
        elif path.name in ("Makefile", "Kbuild"):
            for name, hit in kbuild(path, vendor, "oplus-kbuild"):
                result[name].append(hit)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("soc", type=Path)
    parser.add_argument("vendor", type=Path)
    parser.add_argument("--msm61", type=Path, help="optional stock OnePlus MSM reference")
    args = parser.parse_args()
    if not (args.soc / "modules.bzl").is_file() or not (args.vendor / "vendor/oplus").is_dir():
        parser.error("expected Qualcomm SoC and OnePlus vendor checkouts")
    index = index_sources(args.soc, args.vendor)
    with args.inventory.open() as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["hard_closure"] == "1"]
    if not rows or len(rows) != len({r["module"] for r in rows}):
        parser.error("expected distinct, nonempty early module inventory")
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    out.writerow(["module", "evidence", "locations", "config"])
    counts = Counter()
    for row in rows:
        name = row["module"]
        hits = index.get(name, [])
        if not hits:
            stem = name.removesuffix(".ko")
            if stem == "qnoc-pineapple":
                stem = "pineapple"
            hint = Path(row["source_hint"])
            if hint.is_absolute() or ".." in hint.parts or Path(stem).name != stem:
                parser.error("invalid inventory path")
            candidate = hint.parent / (stem + ".c")
            if (args.soc / candidate).is_file():
                hits = [("qcom-source", str(candidate), "-")]
            if not hits and args.msm61:
                makefile = args.msm61 / hint.parent / "Makefile"
                if makefile.is_file():
                    hits = [hit for out_name, hit in kbuild(makefile, args.msm61, "msm61-only")
                            if out_name == name]
        kinds = sorted({hit[0] for hit in hits})
        status = "+".join(kinds) if hits else "review"
        counts[status] += 1
        out.writerow([name, status, ",".join(x[1] for x in hits) or "-",
                      ",".join(x[2] for x in hits) or "-"])
    print(f"{len(rows)} early modules: {dict(sorted(counts.items()))}", file=sys.stderr)


if __name__ == "__main__":
    main()
