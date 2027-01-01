# SPDX-License-Identifier: GPL-2.0-only
"""Isolated ESI and IPC checks used by ufs_probe.py --esi."""

import re
import shutil
import subprocess

from verify_gunyah import require
from walt_probe import cached_flags, compile_module
from workspace import HERE, git, projects


def prepare_esi(tmp, args, host):
    soc = args.root / "soc-repo"
    rev = next(rev for name, rev, _, _ in projects() if name == "soc-repo")
    require(git(soc, "rev-parse", "HEAD") == rev and
            not git(soc, "status", "--porcelain", "--untracked-files=no"), "changed SoC input")
    shutil.copyfile(HERE / "ufs-esi.h", host / "ufs-esi.h")
    subprocess.run(["git", "apply", "--no-index", "--unidiff-zero",
                    HERE / "patches/ufs-esi-probe.patch"], cwd=tmp, check=True)
    source = (host / "ufs-qcom.c").read_text()
    for token in ("ufs_qcom_msi_lock_descs", "ufs_qcom_msi_unlock_descs",
                  "platform_msi_domain_", "ufs_qcom_override_pa_h8time"):
        require(token not in source, f"obsolete host path {token}")
    require(source.count("ufs_qcom_exit_esi(host);") == 1 and
            re.search(r"\.config_esi\s*=\s*ufs_qcom_config_esi,", source) and
            source.count('#include "ufs-esi.h"') == 1, "unexpected host ESI integration")
    log = source[source.index("#define ufs_qcom_log_str("):source.index("atomic_t ufs_init_done;")]
    # Function addresses keep the real private functions live in the IR. The
    # variant interface type is from the pinned GKI, with no synthetic host.
    (host / "esi-check.c").write_text('''#include <linux/ipc_logging.h>
#include "ufs-qcom.h"
''' + log + '''
#include "ufs-esi.h"
static_assert(__same_type(&ufs_qcom_config_esi,
                          ((struct ufs_hba_variant_ops *)0)->config_esi));
static typeof(&ufs_qcom_config_esi) const __used check_esi = ufs_qcom_config_esi;
static typeof(&ufs_qcom_exit_esi) const __used check_exit = ufs_qcom_exit_esi;
static typeof(&ufs_qcom_populate_available_cpus) const __used check_cpus = ufs_qcom_populate_available_cpus;
static typeof(&ufs_iostack_init) const __used check_stats = ufs_iostack_init;
''')


def probe_esi(tmp, args, host, tools, cache, options, providers):
    soc = args.root / "soc-repo"
    cfg = (args.msm61 / "arch/arm64/configs/vendor/pineapple_GKI.config").read_text().splitlines()
    gki = (cache / ".config").read_text().splitlines()
    require({"CONFIG_DEBUG_FS=y", "CONFIG_FTRACE=y"} <= set(gki), "missing IPC prerequisites")
    for option in ("IPC_LOGGING=m", "QCOM_MINIDUMP=m", "IPC_LOG_MINIDUMP_BUFFERS=16"):
        require("CONFIG_" + option in cfg, f"unexpected option {option}")
    require(not any(line.startswith("CONFIG_IPC_LOGGING_CDEV=") for line in cfg),
            "recheck IPC character device selection")
    flags = ["-DMODULE", *cached_flags(cache, "init/.main.o.cmd"), *options,
             "-I" + str(soc / "include"), "-DCONFIG_IPC_LOGGING_MODULE=1",
             "-DCONFIG_QCOM_MINIDUMP_MODULE=1", "-DCONFIG_IPC_LOG_MINIDUMP_BUFFERS=16"]
    _, imports, _ = compile_module(tmp, cache, tools, flags, "ufs_qcom", [host / "esi-check.c"])
    require({"ipc_log_string", "platform_device_msi_init_and_alloc_irqs",
             "platform_device_msi_free_irqs_all", "msi_domain_get_virq", "devm_free_irq",
             "ufshcd_mcq_poll_cqe_lock", "kstat_irqs_usr", "__cpuhp_state_add_instance",
             "__cpuhp_state_remove_instance"} <= imports, "missing ESI paths")
    print(f"ESI subset: {len(imports)} imports, outside GKI: {sorted(imports - providers)}", flush=True)
    src = soc / "kernel/trace"
    files = [src / "ipc_logging.c", src / "ipc_logging_debug.c"]
    manifest = (src / "modules.bzl").read_text().split("conditional_srcs")[0]
    require(re.findall(r'"kernel/trace/(\w+\.c)"', manifest) == [p.name for p in files],
            "IPC object list changed")
    defined, ipc, exports = compile_module(tmp, cache, tools, flags, "qcom_ipc_logging", files)
    require("ipc_log_string" in defined & exports, "IPC provider absent")
    require(not imports - providers - exports, f"unknown ESI imports {sorted(imports - providers - exports)}")
    print(f"IPC: {len(ipc)} imports, {len(exports)} exports, outside GKI: {sorted(ipc - providers)}")
    return ipc - providers
