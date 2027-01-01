# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the same isolated ACK and host functions as the ARM64 probe."""

from check_sched_cases import extract
from check_ufs_cases import run_cases
from ufs_probe import CORE, HOST


def check(tmp):
    core = (tmp / CORE / "ufshcd.c").read_text()
    priv = (tmp / CORE / "ufshcd-priv.h").read_text()
    host = (tmp / HOST / "ufs-qcom.c").read_text()
    parts = [priv[priv.index("#define UFSHCD_ANDROID_QUIRK_AHIT_IN_FLIGHT"):
                  priv.index("typedef int (*ufshcd_ioctl_fn)")],
             host[host.index("#define MCQ_QCFGPTR_MASK"):host.index("#define UFS_DDR")]]
    parts += [extract(core, name) for name in (
        "ufshcd_ahit_blocked", "ufshcd_ahit_xfer", "ufshcd_configure_auto_hibern8",
        "ufshcd_ahit_disable", "ufshcd_ahit_enable", "ufshcd_hba_stop", "ufshcd_notify_hce",
        "ufshcd_set_variant_ioctl", "ufshcd_variant_ioctl")]
    parts.append((tmp / HOST / "ufs-host-hooks.h").read_text())
    parts.append((tmp / HOST / "ufs-mcq.h").read_text())
    (tmp / "controller.inc").write_text("\n".join(parts))
    run_cases("ufs_host_cases", tmp)
    tme = tmp / "drivers/soc/qcom/tmecom"
    request = (tme / "tmecom.c").read_text()
    limit = next(line for line in (tme / "tmecom.h").read_text().splitlines()
                 if line.startswith("#define MBOX_MAX_MSG_LEN"))
    header = request[request.index("struct tmecom_msg_hdr {"):request.index("/*\n * CBOR encode")]
    names = ("tmecom_encode", "tmecom_decode", "tmecom_check_rx_done",
             "tmecom_receive_message", "tmecom_process_request")
    (tmp / "mailbox_size.inc").write_text(limit + "\n" + header)
    (tmp / "mailbox.inc").write_text("\n".join(extract(request, name) for name in names))
    run_cases("ufs_mailbox_cases", tmp)
