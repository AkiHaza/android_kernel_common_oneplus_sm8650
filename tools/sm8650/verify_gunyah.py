#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the first three Gunyah modules offline. Never load a module."""

import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys

from workspace import projects

SOURCES = {
    "gh_arm_drv": ("arch/arm64/gunyah/irq.c", "arch/arm64/gunyah/reset.c"),
    "gh_dbl": ("drivers/virt/gunyah/gh_dbl.c",),
    "gh_msgq": ("drivers/virt/gunyah/gh_msgq.c",),
}


def run(*cmd):
    return subprocess.check_output(cmd, text=True).strip()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def crc_table(text):
    result = {}
    for line in text.splitlines():
        if line.strip():
            value, symbol, *_ = line.split()
            crc = int(value, 16)
            require(symbol not in result or result[symbol] == crc, f"conflicting CRCs for {symbol}")
            result[symbol] = crc
    return result


def compare_imports(name, imports, kernel):
    require(imports and "module_layout" in imports, f"{name}: missing version table")
    errors = sorted(sym for sym, crc in imports.items() if kernel.get(sym) != crc)
    require(not errors, f"{name}: missing or mismatched imports {errors}")


def check_module(path, soc, kernel, release, scm):
    name = path.stem
    with path.open("rb") as f:
        header = f.read(20)
    require(header[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", header, 16) == (1, 183),
            f"{path}: expected an AArch64 relocatable object")
    require(run("modinfo", "-F", "name", path) == name, f"{name}: internal name mismatch")
    version = run("modinfo", "-F", "vermagic", path).split()
    require(version and version[0] == release and "modversions" in version, f"{name}: {version}")
    require(not run("modinfo", "-F", "depends", path), f"{name}: unexpected module dependencies")
    imports = crc_table(run("modprobe", "--show-modversions", path))
    compare_imports(name, imports, kernel)
    exports = crc_table(run("modprobe", "--show-exports", path))
    expected = set()
    for source in SOURCES[name]:
        expected.update(re.findall(r"^EXPORT_SYMBOL_GPL\((\w+)\);", (soc / source).read_text(), re.M))
    require(expected and set(exports) == expected, f"{name}: export difference {set(exports) ^ expected}")
    require(not set(exports).intersection(kernel), f"{name}: already exported by GKI")
    actual = run("modinfo", "-F", "scmversion", path)
    signer = run("modinfo", "-F", "signer", path) or "unsigned"
    print(f"{name}: {len(imports)} imports matched, {len(exports)} exports, "
          f"scmversion={actual or 'missing'}, signer={signer}")
    return actual == scm


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("bazel_bin", type=Path, help="Kleaf bazel-bin output directory")
    args = parser.parse_args()
    revisions = {name: rev for name, rev, _, _ in projects()}
    release = "6.18.70-android17-6-g" + revisions["common"][:12] + "-4k"
    # Kleaf gen_makefiles.py removes the leading hyphen in .modinfo.
    scm = "g" + revisions["soc-repo"][:12] + "-op12"
    base = args.bazel_bin.resolve()
    gki = base / "common/kernel_aarch64"
    device = base / "device/oneplus/sm8650"
    kernel = crc_table((gki / "Module.symvers").read_text())
    config = (device / "pineapple_config/out_dir/.config").read_text().splitlines()
    for key in ("ARM64_4K_PAGES", "CFI", "MODVERSIONS", "GENDWARFKSYMS", "GUNYAH_DRIVERS"):
        require("CONFIG_" + key + "=y" in config, f"CONFIG_{key} missing")
    for key in ("GH_ARM64_DRV", "GH_DBL", "GH_MSGQ"):
        require("CONFIG_" + key + "=m" in config, f"CONFIG_{key} missing")
    stamps = [check_module(device / name / (name + ".ko"), args.root / "soc-repo",
                           kernel, release, scm) for name in SOURCES]
    require(all(stamps), f"expected module scmversion {scm}")
    print(f"Verified {release} and {len(stamps)} Gunyah modules. Runtime behavior remains untested.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
