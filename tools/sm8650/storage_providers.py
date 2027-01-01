# SPDX-License-Identifier: GPL-2.0-only
"""Build the Pineapple clock, interconnect and Oplus provider graph in isolation."""

from pathlib import Path
import re
import shutil
import subprocess

from verify_gunyah import require, run
from walt_probe import cached_flags, compile_module
from workspace import HERE

CLK = Path("drivers/clk/qcom")
ICC = Path("drivers/interconnect")
NOC = ICC / "qcom"
SOC = Path("drivers/soc/qcom")
REG = Path("drivers/regulator")
OEM = Path("oplus")
PROJECT = "oplus_bsp_boot_projectinfo"
CLOCKS = ("gcc", "tcsrcc", "camcc", "videocc", "gpucc", "dispcc", "debugcc")
STOCK = {"gcc-pineapple", "tcsrcc-pineapple", "clk-rpmh"}
BOOT = {"oplusboot": "OPLUSBOOT", "buildvariant": "BUILDVARIANT", "cdt_integrity": "CDT"}
UFS_DEPS = {"qcom_clk_set_flags": "clk-qcom", "register_device_proc": "device_info",
            "register_device_proc_for_ufsplus": "device_info"}


def profile(args):
    soc = args.root / "soc-repo"
    auto = (args.bin / "device/oneplus/sm8650/pineapple_ufs_config/out_dir/include/config/auto.conf")
    cfg = set(auto.read_text().splitlines())
    require({"CONFIG_QCOM_GDSC=y", "CONFIG_INTERCONNECT_QCOM=y", "CONFIG_DEBUG_FS=y",
             "CONFIG_QCOM_SOCINFO=m", "CONFIG_QCOM_SMEM=m"} <= cfg and
            not any(x.startswith("CONFIG_KRAIT_CLOCKS=") for x in cfg), "review clock selection")
    fragment = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text()
    settings = set((HERE / "ddk/storage_defconfig").read_text().splitlines())
    direct = settings - {"CONFIG_INTERCONNECT_QCOM_QOS=m"}
    more = {"QCOM_CRM", "QCOM_RPMH", "QCOM_CLK_RPMH", "INTERCONNECT_QCOM_PINEAPPLE",
            "IPC_LOGGING", "QCOM_MINIDUMP", *("SM_" + n.upper() + "_PINEAPPLE" for n in CLOCKS)}
    direct |= {"CONFIG_" + k + "=m" for k in more}
    require(direct <= set(fragment.splitlines()), "unexpected Pineapple selections")
    require("CONFIG_QCOM_RPMH_TIMEOUT=" not in fragment and
            re.search(r"^config QCOM_RPMH_TIMEOUT\n.*\n\s*default 5000$", (soc / SOC / "Kconfig").read_text(),
                      re.M), "review RPMh timeout")
    noc = (soc / NOC / "Kconfig").read_text().split("config INTERCONNECT_QCOM_PINEAPPLE\n")[1]
    selected = set(re.findall(r"select (\w+)", noc.split("help", 1)[0]))
    require(selected == {"INTERCONNECT_QCOM_RPMH", "INTERCONNECT_QCOM_BCM_VOTER",
                         "INTERCONNECT_QCOM_QOS"}, "review interconnect dependencies")
    clock = (soc / CLK / "Kconfig").read_text().split("if COMMON_CLK_QCOM")[0]
    require("select INTERCONNECT_CLK" in clock, "missing ICC clock")
    direct |= {"CONFIG_" + k + "=m" for k in selected | {"INTERCONNECT_CLK"}}
    opts = ["-D" + s.split("=")[0] + ("_MODULE=1" if s.endswith("=m") else "=1")
            for s in sorted(direct | {"CONFIG_QCOM_SOCINFO=m", "CONFIG_QCOM_SMEM=m", "CONFIG_UFSTW_RESTORE_WB=y"})]
    return opts + ["-DCONFIG_QCOM_RPMH_TIMEOUT=5000", '-DOPLUS_VND_BUILD_PLATFORM="SM8650"',
                   '-DOPLUS_VND_BUILD_CHIPSET_COMPANY="QCOM"']


def groups(args):
    soc = args.root / "soc-repo"
    manifest = (soc / CLK / "modules.bzl").read_text().split('name = "drivers/clk/qcom/clk-qcom",')[1]
    base, conditions = manifest.split("deps =", 1)[0].split("conditional_srcs =")
    sources = re.findall(r'"drivers/clk/qcom/([\w-]+)\.c"', base)
    gdsc = re.findall(r'"drivers/clk/qcom/([\w-]+)\.c"', conditions.split('"CONFIG_QCOM_GDSC"')[1])
    mk = (soc / CLK / "Makefile").read_text()
    require(len(set(sources)) == len(sources) == 17 and gdsc == ["gdsc", "gdsc-debug"] and
            "clk-qcom-objs += " + " ".join(s + ".o" for s in sources) in mk.splitlines() and
            "clk-qcom-$(CONFIG_QCOM_GDSC) += gdsc.o gdsc-debug.o" in mk, "clock manifest changed")
    kernel = args.vendor / "vendor/oplus/kernel"
    boot = kernel / "boot"
    make = (boot / "cmdline_parser/Makefile").read_text()
    for name, option in BOOT.items():
        require(f"obj-$(CONFIG_OPLUS_FEATURE_{option}) += {name}.o" in " ".join(make.split()),
                f"boot object changed: {name}")
    project = (boot / "oplus_projectinfo/Makefile").read_text()
    require("ifdef CONFIG_OPLUS_SYSTEM_KERNEL_QCOM" in project and
            "qcom/oplus_project.o" in project and "CONFIG_OPLUS_FEATURE_OPROJECT" in project,
            "unexpected project information variant")
    setup = (args.vendor / "kernel_platform/oplus/build/oplus_setup.sh").read_text()
    require("export OPLUS_VND_BUILD_PLATFORM=SM8650" in setup and "export CHIPSET_COMPANY=QCOM" in setup,
            "review Oplus platform strings")
    require("obj-$(CONFIG_OPLUS_DEVICE_IFNO) += device_info.o" in
            " ".join((kernel / "device_info/device_info/Makefile").read_text().split()),
            "device_info object changed")
    return {
        **{n: (OEM, [n]) for n in BOOT}, PROJECT: (OEM, ["oplus_project"]),
        "device_info": (OEM, ["device_info"]), "cmd-db": (SOC, ["cmd-db"]),
        "debug-regulator": (REG, ["debug-regulator"]), "proxy-consumer": (REG, ["proxy-consumer"]),
        "gdsc-regulator": (CLK, ["gdsc-regulator"]), "icc-clk": (ICC, ["icc-clk"]),
        "qnoc-qos": (NOC, ["qnoc-qos"]), "icc-debug": (NOC, ["icc-debug"]),
        "crm": (SOC, ["crm"]), "qcom_rpmh": (SOC, ["rpmh-rsc", "rpmh"]),
        "icc-bcm-voter": (NOC, ["bcm-voter"]), "icc-rpmh": (NOC, ["icc-rpmh"]),
        "qnoc-pineapple": (NOC, ["pineapple"]), "clk-qcom": (CLK, sources + gdsc),
        **{n: (CLK, [n]) for n in ("clk-dummy", "clk-rpmh", *(c + "-pineapple" for c in CLOCKS))},
    }


def prepare(tmp, args):
    soc = args.root / "soc-repo"
    kernel = args.vendor / "vendor/oplus/kernel"
    modules = {}
    for mod, (folder, names) in groups(args).items():
        dst = tmp / folder
        dst.mkdir(parents=True, exist_ok=True)
        modules[mod] = []
        for name in names:
            source = (args.msm61 if name in STOCK else soc) / folder
            if folder == OEM:
                source = kernel / "boot/cmdline_parser"
                if name == "oplus_project":
                    source = kernel / "boot/oplus_projectinfo/qcom"
                if name == "device_info":
                    source = kernel / "device_info/device_info"
                    for header in ("device_info.h", "device_info_storage.h"):
                        shutil.copyfile(source / header, dst / header)
            out = dst / (name + ".c")
            shutil.copyfile(source / out.name, out)
            modules[mod].append(out)
    for folder in (CLK, NOC, SOC):
        for path in (soc / folder).glob("*.h"):
            shutil.copyfile(path, tmp / folder / path.name)
    for name in ("oplus_project.h", "oplus_project_data_ocdt.h", "oplus_midplat.h"):
        dest = tmp / "include/soc/oplus/boot" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kernel / "boot/include" / name, dest)
    for name in ("dt-bindings/clock/qcom,rpmh.h", "dt-bindings/interconnect/qcom,pineapple.h",
                 "dt-bindings/soc/qcom,rpmh-rsc.h", "soc/qcom/cmd-db.h", "soc/qcom/rpmh.h"):
        path = Path("include") / name
        (tmp / path).parent.mkdir(parents=True, exist_ok=True)
        if name.startswith(("dt-bindings/clock/", "dt-bindings/interconnect/")):
            data = subprocess.check_output(["git", "-C", args.msm61, "show", "HEAD:" + str(path)])
        else:
            data = (soc / path).read_bytes()
        (tmp / path).write_bytes(data)
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/storage-providers.patch"], cwd=tmp, check=True)
    descriptions = {"oplusboot": "Oplus boot parameters", "buildvariant": "Oplus build variant",
                    "cdt_integrity": "Oplus CDT parameter", "device_info": "Oplus device information",
                    "qnoc-qos": "Qualcomm NoC QoS"}
    for name, description in descriptions.items():
        path = modules[name][0]
        require(b"MODULE_DESCRIPTION(" not in path.read_bytes(), f"review description for {name}")
        with path.open("ab") as out:
            out.write(f'\nMODULE_DESCRIPTION("{description}");\n'.encode())
    return modules


def check_provider(name, defined, imports, exports, providers):
    required = {
        PROJECT: {"build_variant", "cdt", "serial_no", "qcom_smem_get"},
        "device_info": {"get_project", "get_Modem_Version", "get_Operator_Version", "proc_create_data"},
        "gdsc-regulator": {"devm_regulator_debug_register", "devm_regulator_proxy_consumer_register",
                           "regulator_proxy_consumer_sync_state"},
        "clk-qcom": {"devm_icc_clk_register", "gdsc_debug_print_regs", "crm_get_device",
                     "crm_write_perf_ol", "crm_write_bw_vote"},
        "clk-rpmh": {"cmd_db_read_addr", "rpmh_write", "rpmh_write_async"},
        "qcom_rpmh": {"cmd_db_is_standalone", "crm_dump_regs", "ipc_log_string"},
        "crm": {"ipc_log_string", "ipc_log_context_create"},
        "icc-bcm-voter": {"crm_write_bw_pt_vote", "rpmh_write_batch", "rpmh_invalidate"},
        "icc-rpmh": {"socinfo_get_part_info", "qcom_icc_debug_register", "qcom_icc_debug_unregister",
                     "qcom_icc_bcm_voter_commit", "cmd_db_read_addr", "qcom_icc_xlate_extended"},
        "qnoc-pineapple": {"qcom_icc_rpmh_probe", "qcom_icc_rpmh_remove", "qcom_qnoc4_ops"},
    }.get(name, set())
    if name in {n + "-pineapple" for n in CLOCKS if n != "debugcc"}:
        required |= {"qcom_cc_really_probe", "qcom_cc_map"}
    expected = {sym for sym, mod in UFS_DEPS.items() if mod == name}
    require(expected <= exports and exports <= defined, f"{name}: invalid exports "
            f"{sorted((expected - exports) | (exports - defined))}")
    require(not exports & providers.keys(), f"{name}: duplicate provider {sorted(exports & providers.keys())}")
    require(required <= imports, f"{name}: missing calls {sorted(required - imports)}")
    require(not imports - providers.keys(), f"{name}: unresolved {sorted(imports - providers.keys())}")
    providers.update(dict.fromkeys(exports, name))


def probe(tmp, args, tools, cache, providers):
    modules = prepare(tmp, args)
    pkg = args.root / "device/oneplus/sm8650"
    soc = args.root / "soc-repo"
    flags = ["-DMODULE", "-I" + str(tmp / "include"), "-I" + str(pkg / "io_include")]
    flags += cached_flags(cache, "init/.main.o.cmd") + profile(args)
    flags += ["-I" + str(p) for p in (soc / "include", soc / "arch/arm64/include", soc, args.root / "common")]
    total = count = supplied = 0
    for name, files in modules.items():
        options = flags + ["-I" + str(files[0].parent)]
        defined, imports, exports = compile_module(tmp, cache, tools, options, name.replace("-", "_"), files)
        if len(files) > 1:
            output = tmp / (name + ".linked.bc")
            subprocess.run([tools / "llvm-link", *[tmp / (f.stem + ".bc") for f in files],
                            "-o", output], check=True)
            nm = run(tools / "llvm-nm", "--format=posix", output)
            linked = {line.split()[0] for line in nm.splitlines() if line.split()[1] in ("T", "D", "R", "B")}
            require(exports <= linked, f"{name}: lost definitions {exports - linked}")
        check_provider(name, defined, imports, exports, providers)
        count += len(files)
        total += len(imports)
        supplied += len(exports)
        print(f"{name}: {len(files)} sources, {len(exports)} IR exports, {len(imports)} imports resolved",
              flush=True)
    print(f"Providers: {len(modules)} candidates, {count} sources, {total} imports, {supplied} exports")


def cases(tmp, args):
    from check_sched_cases import extract
    from check_ufs_cases import run_cases
    device = (tmp / OEM / "device_info.c").read_text()
    header = (tmp / OEM / "device_info.h").read_text()
    qcom = (args.root / "soc-repo/include/linux/clk/qcom.h").read_text()
    parts = []
    for src, tag in ((header, "struct manufacture_info"), (device, "struct ufsplus_snapshot"),
                     (qcom, "enum branch_mem_flags")):
        start = src.index(tag + " {")
        parts.append(src[start:src.index("};", start) + 2])
    for src, key in ((header, "INFO_LEN"), (device, "DDR_MR_SIZE_COUNT"), (device, "DDR_INFO_LEN"),
                     (device, "DDR_MR5"), (device, "DDR_MR6"), (device, "DDR_MR7"),
                     (device, "DDR_MR8_DENSITY"), (device, "DDR_SIZE_CASE")):
        parts.insert(0, re.search(r"^#define " + key + r"\s+.*$", src, re.M)[0])
    (tmp / "storage_types.inc").write_text("\n".join(parts))
    parts = [extract(device, n) for n in ("register_devinfo", "register_device_proc",
                                         "register_device_proc_for_ufsplus")]
    parts.append(extract(device.replace("mr_index) {", "mr_index)\n{"), "get_mr_value"))
    parts.append(extract((tmp / CLK / "clk-branch.c").read_text(), "clk_branch2_set_flags"))
    parts.append(extract((tmp / CLK / "common.c").read_text(), "qcom_clk_set_flags"))
    (tmp / "storage_functions.inc").write_text("\n".join(parts))
    run_cases("storage_cases", tmp)
