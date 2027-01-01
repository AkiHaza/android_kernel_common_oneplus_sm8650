# SPDX-License-Identifier: GPL-2.0-only
"""Negative and positive checks for UFS IR metadata and the vendor profile."""

from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from ufs_probe import HOST, check_types, kcfi, profile


CORE = """define i32 @ufshcd_query_flag_ext() !kcfi_type !1 {
}
define internal i32 @ufshcd_exec_dev_cmd_traced(ptr %3) {
  call void %3() [ "kcfi"(i32 -7) ]
  call void %3() [ "kcfi"(i32 -7) ]
}
!1 = !{i32 42}
"""
ADAPTER = """declare !kcfi_type !1 i32 @ufshcd_query_flag_ext()
define internal void @ufsf_add_query_upiu_trace() !kcfi_type !2 {
}
!1 = !{i32 42}
!2 = !{i32 -7}
"""


class UfsProbeTest(unittest.TestCase):
    def test_signed_metadata(self):
        with redirect_stdout(StringIO()):
            check_types(CORE, ADAPTER)
        self.assertEqual(kcfi(ADAPTER, "ufsf_add_query_upiu_trace", "define"), 0xfffffff9)

    def test_wrong_callback(self):
        with self.assertRaisesRegex(ValueError, "UPIU callbacks"):
            check_types(CORE.replace("i32 -7", "i32 -6", 1), ADAPTER)

    def test_missing_callback(self):
        with self.assertRaisesRegex(ValueError, "UPIU callbacks"):
            check_types(CORE.replace('"kcfi"', '"other"', 1), ADAPTER)

    def test_changed_declaration(self):
        with self.assertRaisesRegex(ValueError, "declaration mismatch"):
            check_types(CORE, ADAPTER.replace("i32 42", "i32 1"))

    def test_missing_metadata(self):
        with self.assertRaisesRegex(ValueError, "missing kCFI"):
            check_types(CORE, ADAPTER.replace("!kcfi_type !2", ""))

    def test_profile(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = SimpleNamespace(msm61=root)
            (root / ".config").write_text("".join(f"CONFIG_{k}=y\n" for k in (
                "SCSI_UFSHCD", "SCSI_UFS_CRYPTO", "SCSI_UFSHCD_PLATFORM", "CFI",
                "CFI_ICALL_NORMALIZE_INTEGERS", "MODVERSIONS", "TRIM_UNUSED_KSYMS")))
            config = root / "arch/arm64/configs/vendor/pineapple_GKI.config"
            config.parent.mkdir(parents=True)
            config.write_text("""CONFIG_UFSFEATURE=y
CONFIG_UFSTW=y
CONFIG_UFSTW_IGNORE_GUARANTEE_BIT=y
CONFIG_UFSTW_BOOT_ENABLED=y
CONFIG_UFSHID=y
CONFIG_UFSHID_POC=y
CONFIG_UFSHID_DEBUG=y
CONFIG_SCSI_UFS_QCOM=m
CONFIG_SCSI_UFS_CRYPTO_QTI=m
CONFIG_QTI_HW_KEY_MANAGER=m
""")
            host = root / HOST
            (host / "vendor").mkdir(parents=True)
            (host / "Kconfig").write_text('source "drivers/ufs/host/vendor/Kconfig"\n')
            defaults = host / "vendor/Kconfig"
            defaults.write_text("\nconfig UFSTW_RESTORE_WB\n\tdefault y\n")
            mk = host / "Makefile"
            mk.write_text("""ufs_qcom-y += ufs-qcom.o
ufs_qcom-$(CONFIG_SCSI_UFS_CRYPTO) += ufs-qcom-ice.o
ufs_qcom-$(CONFIG_UFSFEATURE) += vendor/ufsfeature.o vendor/ufsfeature-mimic.o
ufs_qcom-$(CONFIG_UFSTW) += vendor/ufstw.o
ufs_qcom-$(CONFIG_UFSHID) += vendor/ufshid.o
""")
            self.assertIn("-DCONFIG_UFSTW_RESTORE_WB=1", profile(args, root))
            mk.write_text(mk.read_text() + "ufs_qcom-y += unexpected.o\n")
            with self.assertRaisesRegex(ValueError, "host objects changed"):
                profile(args, root)
            defaults.write_text("\nconfig UFSTW_RESTORE_WB\n\tdefault n\n")
            with self.assertRaisesRegex(ValueError, "Write Booster default"):
                profile(args, root)


if __name__ == "__main__":
    unittest.main()
