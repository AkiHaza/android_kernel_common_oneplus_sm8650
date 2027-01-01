#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the Pineapple SMMUv2 and fastmap candidates against the 4K ACK build."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_callbacks import call_words
from check_sched_cases import extract
from check_ufs_cases import run_cases
from iommu_topology import topology
from ufs_probe import kcfi
from verify_gunyah import crc_table, register, require, run
from walt_probe import PATCH, PATCH_SHA, cached_flags, check_inputs, compile_module
from workspace import HERE

IO = Path("drivers/iommu")
SM = IO / "arm/arm-smmu"
HEADER = Path("include/linux/adreno-smmu-priv.h")
SOURCES = {
    "iommu-logger": [IO / "iommu-logger.c"],
    "msm_dma_iommu_mapping": [IO / "msm_dma_iommu_mapping.c"],
    "qcom_iommu_util": [IO / (name + ".c") for name in (
        "qcom-iommu-util", "qcom-dma-iommu-generic", "io-pgtable-fast", "dma-mapping-fast",
        "qcom-io-pgtable-arm", "qcom-io-pgtable-alloc")],
    "arm_smmu": [SM / ("arm-smmu" + name + ".c") for name in ("-impl", "", "-qcom", "-qcom-pm")],
}
OPTIONS = ("ARM_SMMU=m", "ARM_SMMU_DISABLE_BYPASS_BY_DEFAULT=y", "ARM_SMMU_QCOM=m",
           "IOMMU_IO_PGTABLE_FAST=y", "QCOM_IOMMU_UTIL=m", "QTI_IOMMU_SUPPORT=m",
           "QCOM_LAZY_MAPPING=m", "QCOM_DMABUF_HEAPS=m")
CALLBACKS = [
    ("__traceiter_android_rvh_iommu_setup_dma_ops", "qcom_iommu_util", "__fast_smmu_setup_dma_ops", 1),
    ("iommu_get_resv_regions", "arm_smmu", "arm_smmu_get_resv_regions", 1),
    ("__iommu_paging_domain_alloc_flags", "arm_smmu", "arm_smmu_domain_alloc_paging", 2),
    ("iommu_domain_free", "arm_smmu", "arm_smmu_domain_free", 1),
]


def profile(args):
    auto = args.bin / "device/oneplus/sm8650/pineapple_storage_config/out_dir/include/config/auto.conf"
    config = set(auto.read_text().splitlines())
    needed = {"CONFIG_" + n + "=y" for n in (
        "IOMMU_DMA", "IOMMU_IO_PGTABLE_LPAE", "ARM64_4K_PAGES", "IOMMU_DEFAULT_DMA_STRICT",
        "IRQ_MSI_IOMMU", "ARM_GIC_V3_ITS", "ANDROID_VENDOR_HOOKS", "CFI", "MODVERSIONS")}
    needed.update(("CONFIG_QCOM_SCM=m", "CONFIG_QCOM_SECURE_BUFFER=m"))
    require(needed <= config, f"missing settings {sorted(needed - config)}")
    require(not any(x.startswith(("CONFIG_ARM_SMMU=", "CONFIG_DRM_MSM=", "CONFIG_CFI_PERMISSIVE=",
                                  "CONFIG_IOMMU_IO_PGTABLE_FAST_PROVE_TLB=")) for x in config),
            "unexpected SMMU, GPU, CFI or fastmap settings")
    stock = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text().splitlines()
    require(all("CONFIG_" + opt in stock for opt in OPTIONS), "stock config mismatch")
    require(not any(x.startswith(("CONFIG_ARM_SMMU_QCOM_DEBUG=", "CONFIG_ARM_SMMU_NVIDIA=",
                                  "CONFIG_IOMMU_IO_PGTABLE_FAST_PROVE_TLB=")) for x in stock),
            "review conditional SMMU objects")
    manifest = (args.msm61 / "pineapple.bzl").read_text()
    for name, files in SOURCES.items():
        parent = files[0].parent
        require(f'"{parent}/{name}.ko"' in manifest, f"missing stock module {name}")
        rule = (args.root / "soc-repo" / parent / "modules.bzl").read_text()
        body = rule.split(f'name = "{parent}/{name}",')[-1].split("registry.register(")[0]
        body = re.split(r'"CONFIG_ARM_SMMU_QCOM_DEBUG"', body)[0]
        require(f'out = "{name}.ko"' in body and
                set(re.findall(r'"(drivers/iommu/[^"]+\.c)"', body)) == set(map(str, files)),
                f"unexpected object selection for {name}")
    kgsl = args.vendor / "vendor/qcom/opensource/graphics-kernel"
    require("adreno_smmu->pgtbl_info" in (kgsl / "kgsl_iommu.c").read_text() and
            "struct adreno_smmu_priv" in (kgsl / "kgsl_iommu.h").read_text() and
            "struct qcom_io_pgtable_info pgtbl_info;" in (args.root / "soc-repo" / HEADER).read_text(),
            "review KGSL and Adreno SMMU layout")
    return ["-DCONFIG_ARM_SMMU_MMU_500_CPRE_ERRATA=1"] + [
        "-DCONFIG_" + x[:-2] + ("_MODULE" if x.endswith("=m") else "") + "=1" for x in OPTIONS]


def prepare(args, tmp):
    soc = args.root / "soc-repo"
    shutil.copytree(soc / IO, tmp / IO)
    (tmp / HEADER).parent.mkdir(parents=True)
    shutil.copyfile(soc / HEADER, tmp / HEADER)
    raw = (args.houji / PATCH).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PATCH_SHA, "unexpected houji patch")
    allowed = {str(f) for files in SOURCES.values() for f in files}
    chunks = [s for s in re.split(r"(?=^diff --git )", raw.decode(), flags=re.M)
              if s.startswith("diff --git a/") and s.split()[2][2:] in allowed]
    require(len(chunks) == 8, "unexpected reference selection")
    subprocess.run(["git", "apply", "--no-index", "-"], text=True, input="".join(chunks),
                   cwd=tmp, check=True)
    shutil.copyfile(HERE / "iommu-pool.h", tmp / IO / "iommu-pool.h")
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/iommu-pineapple.patch"], cwd=tmp, check=True)


def verify_calls(tools, kernel, lookup):
    for caller, owner, fn, count in CALLBACKS:
        words = call_words(run(tools / "llvm-objdump", "--disassemble-symbols=" + caller, kernel))
        target = lookup(owner, fn)
        require(len(words) == count and words[0] == target, f"unexpected call type in {caller}")
        print(f"{caller} -> {fn} = {target:#010x}")


def probe(args, tmp):
    topology(args.vendor)
    options = profile(args)
    prepare(args, tmp)
    soc = args.root / "soc-repo"
    cache = (args.root / "out/cache/last_build/common").resolve(strict=True)
    tools = args.root / "prebuilts/clang/host/linux-x86/clang-r596125/bin"
    package = args.root / "device/oneplus/sm8650"
    device = args.bin / "device/oneplus/sm8650"
    kernel = args.bin / "common/kernel_aarch64"
    flags = ["-DMODULE"] + ["-I" + str(p) for p in (
        device / "pineapple_storage_config/out_dir/include", package / "io_include",
        package / "overlay", tmp / "include")]
    flags += cached_flags(cache, "init/.main.o.cmd") + options
    flags.extend("-I" + str(p) for p in (tmp / IO, tmp / SM, tmp, soc / "include",
                                         soc / "arch/arm64/include", soc, args.root / "common"))
    providers, ir, edges = {}, {}, []
    register(providers, "GKI", crc_table((kernel / "Module.symvers").read_text()))
    for mod in ("qcom-scm", "secure_buffer"):
        table = device / mod / (mod + "_Module.symvers")
        register(providers, mod, crc_table(table.read_text()))
    for name, files in SOURCES.items():
        mod = name.replace("-", "_")
        defined, imports, exports = compile_module(tmp, cache, tools, flags, mod, [tmp / f for f in files])
        require(exports <= defined, f"undefined exports in {name}")
        missing = imports - providers.keys()
        require(not missing, f"{name} missing {sorted(missing)}")
        register(providers, name, dict.fromkeys(exports))
        linked = tmp / (mod + ".linked.bc")
        subprocess.run([tools / "llvm-link", *[tmp / (f.stem + ".bc") for f in files],
                        "-o", linked], check=True)
        ir[name] = run(tools / "llvm-dis", linked, "-o", "-")
        for sym in sorted(imports):
            owner = providers[sym][0]
            if owner in ir:
                require(kcfi(ir[name], sym, "declare") == kcfi(ir[owner], sym, "define"),
                        f"cross-module prototype mismatch {sym}")
            if owner != "GKI":
                edges.append((name, owner, sym))
        if name == "qcom_iommu_util":
            require({"iommu_get_msi_cookie", "iommu_alloc_pages_node_sz", "iommu_free_pages",
                     "__tracepoint_android_rvh_iommu_setup_dma_ops", "qcom_scm_assign_mem"} <= imports,
                    "fastmap or secure page tables missing")
        if name == "arm_smmu":
            require({"fast_smmu_init_mapping", "fast_smmu_put_dma_cookie", "iommu_logger_register",
                     "qcom_iommu_get_fast_iova_range", "qcom_scm_qsmmu500_wait_safe_toggle"} <= imports,
                    "incomplete QSMMUv500 dependencies")
        print(f"{name}: {len(files)} objects, {len(exports)} IR exports, {len(imports)} imports resolved")
    for name, owner, sym in edges:
        print(f"{name} <- {owner}: {sym}")
    verify_calls(tools, kernel / "vmlinux", lambda owner, fn: kcfi(ir[owner], fn, "define"))
    if args.cases:
        cases(tmp)
    print("IR only. No DDK, hardware attachment, DMA, interrupts or on-device testing.")


def cases(tmp):
    header = (tmp / IO / "iommu-pool.h").read_text()
    fast = (tmp / IO / "dma-mapping-fast.c").read_text()
    smmu = (tmp / SM / "arm-smmu.c").read_text()
    util = (tmp / IO / "qcom-iommu-util.c").read_text()
    parts = [re.sub(r"^#include .*?$", "", header, flags=re.M)]
    parts.append(util[util.index("struct qcom_iommu_range_prop_cb_data {"):
                      util.index("void qcom_iommu_get_resv_regions(")])
    parts.extend(extract(util, name) for name in ("get_addr_range", "qcom_iommu_get_fast_iova_range",
                                                  "qcom_iommu_get_msi_size"))
    for source, name in ((fast, "FAST_PAGE_SHIFT"), (fast, "FAST_PAGE_SIZE"),
                         (smmu, "MSI_IOVA_BASE"), (smmu, "MSI_IOVA_LENGTH")):
        parts.append(re.search(r"^#define " + name + r"\s+.*$", source, re.M)[0])
    parts.extend(extract(fast, name) for name in ("__fast_smmu_alloc_iova", "__fast_smmu_free_iova",
                                                 "fast_smmu_reserve_gap", "fast_smmu_reserve_msi_iova"))
    (tmp / "iommu.inc").write_text("\n".join(parts))
    run_cases("iommu_cases", tmp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", action="store_true")
    for name in ("root", "bin", "msm61", "vendor", "houji"):
        parser.add_argument(name, type=lambda s: Path(s).resolve(strict=True))
    args = parser.parse_args()
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0")
    check_inputs(args)
    with TemporaryDirectory(dir=args.root / "out", prefix="iommu-probe.") as folder:
        probe(args, Path(folder))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
