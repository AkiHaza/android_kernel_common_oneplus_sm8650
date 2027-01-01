#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Try the six outstanding early modules with a private Kbuild output directory."""

import os
import re
from pathlib import Path
import shutil
import subprocess

from core_probe import FINAL, LD, LIB, sched, ufs
from verify_gunyah import require, run


def btf_base(args, out, cache, tools, elf):
    headers = out.parent / "kbuild"
    headers.mkdir()
    (headers / "prebuilts").symlink_to(args.root / "prebuilts", target_is_directory=True)
    for folder in ("include", "arch/arm64/include", "scripts", "tools/bpf/resolve_btfids"):
        shutil.copytree(cache / folder, headers / folder, symlinks=True)
    shutil.copyfile(cache / ".config", headers / ".config")
    for name in ("Module.symvers", "abi_symbollist.raw"):
        shutil.copyfile(out / name, headers / name)
    pahole, = (args.root / "bazel-out").glob("k8-*/bin/common/pahole")
    require(run(pahole, "--version") == "v1.31", "wrong pahole")
    resolver = headers / "tools/bpf/resolve_btfids/resolve_btfids"
    flags = ("-j2 --btf_features=encode_force,var,float,enum64,decl_tag,type_tag,optimized_func,"
             "consistent_func,decl_tag_kfuncs --btf_features=attributes --lang_exclude=rust")
    env = dict(os.environ, objtree=str(headers), PAHOLE=str(pahole), PAHOLE_FLAGS=flags,
               RESOLVE_BTFIDS=str(resolver), RESOLVE_BTFIDS_FLAGS="--fatal_warnings",
               CC=str(tools / "clang"), CLANG_FLAGS="--target=aarch64-linux-gnu",
               OBJCOPY=str(tools / "llvm-objcopy"))
    subprocess.run(["sh", args.root / "common/scripts/gen-btf.sh", elf], env=env, cwd=out, check=True)
    # This ELF is a matching BTF base for module compilation only, not a boot target.
    base = headers / "vmlinux"
    subprocess.run([tools / "ld.lld", "--threads=2", *LD.split(), *FINAL.split(),
                    "--script=" + str(cache / "arch/arm64/kernel/vmlinux.lds"), "-o", base,
                    "--whole-archive", "vmlinux.a", ".vmlinux.export.o",
                    cache / "init/version-timestamp.o", "--no-whole-archive", "--start-group",
                    LIB, "--end-group", cache / ".tmp_vmlinux0.kallsyms.o", str(elf) + ".btf.o"],
                   cwd=out, check=True)
    subprocess.run([resolver, "--patch_btfids", str(elf) + ".BTF_ids", base], check=True)
    require(".BTF" in run("readelf", "-SW", base).split(), "missing candidate BTF")
    return headers, pahole


def ddk_names(power=False):
    from ufs_link_probe import EARLY, FABRIC, IOMMU, PLATFORM, SOURCES, STORAGE
    names = [*SOURCES, *PLATFORM, *EARLY, *STORAGE, *IOMMU, *FABRIC]
    if power:
        from power_ddk import SOURCES as additional
        names.extend(additional)
    require(len(names) == len(set(names)), "duplicate DDK module names")
    return names


def write_kbuild(args, tmp, cache, files):
    sc, host = tmp / "scheduler", tmp / "host"
    device = args.bin / "device/oneplus/sm8650"
    pkg = args.root / "device/oneplus/sm8650"
    soc = args.root / "soc-repo"
    cpu = args.vendor / "vendor/oplus/kernel/cpu"
    enabled, extra = sched.profile(args, cpu, cache)
    require(enabled.get("CONFIG_GUNYAH_QCOM_PLATFORM") == "m", "check Gunyah config")
    require(enabled.get("CONFIG_SCHED_WALT") == "m", "check WALT config")
    shutil.copyfile(soc / "drivers/virt/gunyah/gunyah_qcom.c", tmp / "gunyah_qcom.c")
    files["gunyah_qcom"] = [tmp / "gunyah_qcom.c"]
    defs = [s for s in sched.compile_flags(sc, args, cache, device) if s.startswith("-DCONFIG_")]
    defs.extend(extra)
    extras = set()
    if getattr(args, "waffle_sched", False):
        from waffle_sched import prepare
        additions = prepare(sc, args, cpu, enabled)
        extras = set(additions)
        require(not extras.intersection(files), "overlapping CPU modules")
        files.update(additions)
        defs.extend(["-DCONFIG_ARM_QCOM_CPUFREQ_HW_MODULE=1", "-DCONFIG_UA_KERNEL_CPU_IOCTL_MODULE=1"])
    opts = [s for s in ufs.flags_for(args, host, cache, device,
                                    diagnostic_headers=pkg / "fabric/include") if s.startswith("-DCONFIG_")]
    before = [sc / "ack/include", host / "include", host / ufs.HOST, host / ufs.HOST / "vendor",
              pkg / "io_include", pkg / "overlay", pkg / "fabric/include",
              device / "pineapple_fabric_config/out_dir/include"]
    after = [sc, sc / "include", sc / sched.WALT, args.root / "common", soc / "include",
             soc / "arch/arm64/include", soc]
    symbols = [device / n / (n + "_Module.symvers") for n in
               ddk_names(getattr(args, "power", False))]
    lines = ["NOSTDINC_FLAGS += " + " ".join("-I" + str(d) for d in before),
             "ccflags-y += " + " ".join("-I" + str(d) for d in after),
             "KBUILD_EXTRA_SYMBOLS := " + " ".join(map(str, symbols))]
    for name, srcs in files.items():
        name = "sched-walt" if name == sched.WALT_MODULE else name
        lines.append("obj-m += " + name + ".o")
        objects = [str(p.relative_to(tmp).with_suffix(".o")) for p in srcs]
        if name == "gunyah_qcom":
            lines.append("CFLAGS_gunyah_qcom.o += -DCONFIG_GUNYAH_QCOM_PLATFORM_MODULE=1")
            continue
        lines.append(name + "-y := " + " ".join(objects))
        flags = opts if name == "ufs_qcom" else defs
        if name in (sched.SA, sched.EAS, sched.FB):
            flags = flags + ["-I" + str(srcs[0].parent)]
        for obj in objects:
            if name in extras:
                flags = defs + ["-I" + str((tmp / obj).parent)]
            lines.append(f"CFLAGS_{obj} += " + " ".join(flags))
    if getattr(args, "waffle_perf", False):
        import waffle_performance
        lines.extend(waffle_performance.kbuild(tmp, args.msm61, enabled, defs))
    if getattr(args, "waffle_cooling", False):
        import waffle_cooling
        lines.extend(waffle_cooling.kbuild(tmp, soc, enabled, defs, cache))
    if getattr(args, "waffle_sensors", False):
        import waffle_sensors
        lines.extend(waffle_sensors.kbuild(tmp, soc, args.msm61, enabled, defs, cache))
    (tmp / "Kbuild").write_text("\n".join(lines) + "\n")


def build(args, tmp, tools, headers, pahole):
    env = dict(os.environ, PATH=f"{tools}:/usr/bin:/bin", KBUILD_GENDWARFKSYMS_STABLE="1")
    subprocess.run([args.root / "prebuilts/build-tools/linux-x86/bin/make", "-C", args.root / "common",
                    "O=" + str(headers), "M=" + str(tmp), "MO=" + str(tmp / "modules"),
                    "ARCH=arm64", "LLVM=1", "PAHOLE=" + str(pahole), "KCFLAGS=-D__ANDROID_COMMON_KERNEL__",
                    "-j2", "-k", "modules"], env=env, check=True)


def check_calls(tools, elf, modules):
    from check_callbacks import compare
    # Check actual machine code, including both registrations of place_entity.
    sites = [
        ("__traceiter_android_vh_account_process_tick_gran", sched.SA,
         ["android_vh_account_process_tick_gran_handler"]),
        ("__traceiter_android_rvh_place_entity", sched.SA, ["android_rvh_place_entity_handler"]),
        ("__traceiter_android_rvh_place_entity", sched.EAS, ["android_rvh_place_entity_handler"]),
        ("ufshcd_exec_dev_cmd_traced", "ufs_qcom", ["ufsf_add_query_upiu_trace"] * 2),
        ("ufshcd_variant_ioctl", "ufs_qcom", ["ufs_qcom_ioctl"]),
    ]
    for name in ("pre_mem_share", "post_mem_reclaim", "pre_demand_page", "reclaim_demand_page"):
        fn = "release_demand_page" if name == "reclaim_demand_page" else name
        sites.append(("gunyah_rm_platform_" + name, "gunyah_qcom", ["qcom_scm_gunyah_rm_" + fn]))
    for name, fn in ufs.HOOKS.items():
        sites.append(("__traceiter_android_vh_ufs_" + name, "ufs_qcom", ["ufs_qcom_" + fn]))
    for name in ("prepare_command", "transfer_rsp_status", "update_sdev"):
        sites.append(("__traceiter_android_vh_ufs_" + name, "ufs_qcom", ["ufsf_" + name]))
    for site, module, functions in sites:
        compare(tools / "llvm-objdump", elf, site, modules / (module + ".ko"), functions)
    print(f"Matched {sum(len(row[2]) for row in sites)} candidate callback types.")


def check_protection(text, raw, references, exports):
    # modpost -u marks non-listed imports protected. KSYM_FLAG_PROTECTED
    # is bit 1 in the pinned ACK include/linux/module_symbol.h.
    pairs = re.findall(r"^SYMBOL_FLAGS\((\w+), (0x[0-9a-f]+)\);$", text, re.M)
    flags = {name: int(value, 16) for name, value in pairs}
    blocked = set(re.findall(r"^PROTECT_EXPORT\((\w+)\);$", text, re.M))
    require(len(flags) == len(pairs) and flags and blocked, "incomplete protection metadata")
    missing = references - (flags.keys() & raw)
    require(not missing, f"not an allowlisted vmlinux import: {sorted(missing)}")
    restricted = {n for n in references if flags[n] & 2}
    require(not restricted, f"protected imports: {sorted(restricted)}")
    require(not blocked & exports, f"protected exports: {sorted(blocked & exports)}")


def check_modules(args, tmp, report):
    from graphlib import TopologicalSorter
    from core_probe import kmi
    from verify_gunyah import compare_imports, crc_table, normalize, register

    new = {"sched-walt", sched.SA, sched.FB, sched.EAS, "gunyah_qcom", "ufs_qcom"}
    if getattr(args, "waffle_sched", False):
        from waffle_sched import EXTRA
        new.update(EXTRA)
    if getattr(args, "waffle_perf", False):
        import waffle_performance
        new.add(waffle_performance.NAME)
    if getattr(args, "waffle_cooling", False):
        import waffle_cooling
        new.update(waffle_cooling.NAMES)
    if getattr(args, "waffle_sensors", False):
        import waffle_sensors
        new.update(waffle_sensors.NAMES)
    existing = ddk_names(getattr(args, "power", False))
    device = args.bin / "device/oneplus/sm8650"
    mods = tmp / "modules"
    require({p.stem for p in mods.glob("*.ko")} == new, "incomplete Kbuild output")
    release = run("modinfo", "-F", "vermagic", device / "smem/smem.ko")
    require("modversions" in release, "missing modversions")
    version = release.split()[0]
    base = tmp / "depmod"
    dest = base / "lib/modules" / version
    (dest / "extra").mkdir(parents=True)
    for name in ("modules.builtin", "modules.builtin.modinfo"):
        shutil.copyfile(args.bin / "common/kernel_aarch64" / name, dest / name)
    names = existing + sorted(new)
    (dest / "modules.order").write_text("".join(f"extra/{name}.ko\n" for name in names))
    providers = {}
    register(providers, "vmlinux", crc_table((tmp / "objects/Module.symvers").read_text()))
    all_new = (mods / "Module.symvers").read_text().splitlines()
    imports, deps = {}, {}
    for name in names:
        key = normalize(name)
        ko = (mods if name in new else device / name) / (name + ".ko")
        require(run("modinfo", "-F", "vermagic", ko) == release and
                run("modinfo", "-F", "name", ko) == key, f"vermagic or name mismatch: {name}")
        require("AArch64" in run("readelf", "-h", ko), f"wrong architecture: {name}")
        sections = set(run("readelf", "-SW", ko).split())
        require({"__versions", "__version_ext_crcs", "__version_ext_names"} <= sections,
                f"incomplete version records: {name}")
        if name in new:
            require({".BTF", ".BTF.base"} <= sections and run("modinfo", "-F", "description", ko),
                    f"missing BTF or description: {name}")
            table = "\n".join(row for row in all_new if row.split()[2] == name)
        else:
            table = (device / name / (name + "_Module.symvers")).read_text()
        exports = crc_table(run("modprobe", "--show-exports", ko)) if "__ksymtab" in sections else {}
        require(exports == crc_table(table), f"wrong export CRCs: {name}")
        register(providers, key, exports)
        imports[key] = crc_table(run("modprobe", "--show-modversions", ko))
        undefined = {row.split()[7] for row in run("readelf", "-Ws", ko).splitlines()
                     if len(row.split()) >= 8 and row.split()[4:7] == ["GLOBAL", "DEFAULT", "UND"]}
        require(undefined == imports[key].keys() - {"module_layout"}, f"ELF imports differ: {name}")
        deps[key] = {normalize(n) for n in run("modinfo", "-F", "depends", ko).split(",") if n}
        shutil.copyfile(ko, dest / "extra" / ko.name)
    if getattr(args, "waffle_sched", False):
        from waffle_sched import check_edges
        check_edges(imports)
    if getattr(args, "waffle_perf", False):
        waffle_performance.check(mods / "msm_performance.ko")
    if getattr(args, "waffle_cooling", False):
        for name in waffle_cooling.NAMES:
            waffle_cooling.check(mods / (name + ".ko"))
    if getattr(args, "waffle_sensors", False):
        for name in waffle_sensors.NAMES:
            waffle_sensors.check(mods / (name + ".ko"))
    for name, refs in imports.items():
        compare_imports(name, refs, providers, deps[name])
    require(set(TopologicalSorter(deps).static_order()) == imports.keys(), "unexpected providers")
    kernel_refs = {s for row in imports.values() for s in row if providers[s][0] == "vmlinux"}
    exports = {s for s, (owner, _) in providers.items() if owner != "vmlinux"}
    objects = tmp / "objects"
    check_protection((objects / ".vmlinux.export.c").read_text(),
                     set((objects / "abi_symbollist.raw").read_text().splitlines()), kernel_refs, exports)
    print(f"{len(kernel_refs)} distinct vmlinux imports and {len(exports)} module exports "
          "checked against generated symbol protections.")
    need = kmi.PRESENT.keys() | kmi.CANDIDATE.keys()
    used = set().union(*(imports[normalize(name)].keys() for name in new))
    require(need <= used and providers["sched_set_boost"][0] == sched.WALT_MODULE and
            "sched_set_boost" in imports["ufs_qcom"] and sched.READY in imports[sched.WALT_MODULE],
            "missing candidate imports or boost provider")
    result = subprocess.run(["depmod", "-b", base, "-e", "-E", tmp / "objects/Module.symvers", version],
                            check=True, capture_output=True, text=True)
    require(not result.stderr and not result.stdout and
            len((dest / "modules.dep").read_text().splitlines()) == len(names),
            f"depmod diagnostics: {result.stderr} {result.stdout}")
    count = sum(len(row) for row in imports.values())
    cross = sum(providers[s][0] != "vmlinux" for row in imports.values() for s in row)
    for name in sorted(new):
        print(f"{name}: {len(imports[normalize(name)])} imports, {len(deps[normalize(name)])} modules")
    print(f"{len(names)} modules, {count} matching imports ({cross} cross-module), depmod clean.")
    shutil.copyfile(dest / "modules.dep", report / "modules.dep")
    shutil.copyfile(mods / "Module.symvers", report / "candidate-module.symvers")
    (report / "modules").mkdir()
    for name in new:
        shutil.copyfile(mods / (name + ".ko"), report / "modules" / (name + ".ko"))


def candidates(args, out, cache, tools, elf, files, report):
    tmp = out.parent
    headers, pahole = btf_base(args, out, cache, tools, elf)
    write_kbuild(args, tmp, cache, files)
    build(args, tmp, tools, headers, pahole)
    check_calls(tools, elf, tmp / "modules")
    if getattr(args, "waffle_sched", False):
        import waffle_sched
        waffle_sched.check_calls(tools, elf, tmp / "modules")
    if getattr(args, "waffle_perf", False):
        import waffle_performance
        waffle_performance.check_calls(tools, elf, tmp / "modules", args.bin / "device/oneplus/sm8650")
    if getattr(args, "waffle_cooling", False):
        import waffle_cooling
        waffle_cooling.check_calls(tools, elf, tmp / "modules")
    if getattr(args, "waffle_sensors", False):
        import waffle_sensors
        waffle_sensors.check_calls(tools, elf, tmp / "modules")
    check_modules(args, tmp, report)
