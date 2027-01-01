# SPDX-License-Identifier: GPL-2.0-only

import unittest

from verify_gunyah import check_fabric_config, compare_imports, crc_table, normalize, register


class ModuleGraphTest(unittest.TestCase):
    def setUp(self):
        self.providers = {"module_layout": ("vmlinux", 1)}
        register(self.providers, normalize("drivers/firmware/qcom/qcom-scm"), {"assign": 2})
        self.imports = {"module_layout": 1, "assign": 2}

    def check(self, deps):
        return compare_imports("client", self.imports, self.providers, deps)

    def test_provider(self):
        self.assertEqual(self.check({"qcom_scm"}), {"qcom_scm"})

    def test_missing_layout(self):
        del self.imports["module_layout"]
        with self.assertRaisesRegex(ValueError, "missing version table"):
            self.check({"qcom_scm"})

    def test_wrong_crc(self):
        self.imports["assign"] = 3
        with self.assertRaisesRegex(ValueError, "CRC mismatch"):
            self.check({"qcom_scm"})

    def test_unknown(self):
        del self.providers["assign"]
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.check({"qcom_scm"})

    def test_dependency_set(self):
        for deps in (set(), {"qcom_scm", "unused"}):
            with self.subTest(deps=deps), self.assertRaisesRegex(ValueError, "expected dependencies"):
                self.check(deps)

    def test_conflicting_owners(self):
        with self.assertRaisesRegex(ValueError, "duplicate providers"):
            register(self.providers, "second", {"assign": 2})

    def test_self_import(self):
        self.providers["assign"] = ("client", 2)
        with self.assertRaisesRegex(ValueError, "imports its own"):
            self.check({"client"})

    def test_duplicate_row(self):
        with self.assertRaisesRegex(ValueError, "duplicate CRC"):
            crc_table("0x1 name\n0x1 name\n")


class FabricConfigTest(unittest.TestCase):
    def setUp(self):
        self.parent = {"CONFIG_CFI=y", "# CONFIG_QCOM_RPMH is not set"}
        self.requested = {"CONFIG_QCOM_RPMH=m", "CONFIG_QCOM_MINIDUMP_PANIC_KTASK_STACK=y"}
        self.active = self.requested | {"CONFIG_CFI=y"}

    def test_select(self):
        check_fabric_config(self.parent, self.active, self.requested)

    def test_inheritance_and_defaults(self):
        for setting in self.active:
            with self.subTest(setting=setting), self.assertRaisesRegex(ValueError, "missing"):
                check_fabric_config(self.parent, self.active - {setting}, self.requested)

    def test_incompatible_profiles(self):
        for option in ("CFI_PERMISSIVE", "QCOM_MINIDUMP_CLK", "QCOM_MINIDUMP_RM",
                       "IPC_LOGGING_CDEV", "QCOM_MINIDUMP_VIRTIO", "SCHED_WALT_DEBUG"):
            with self.subTest(option=option), self.assertRaisesRegex(ValueError, "unexpected"):
                check_fabric_config(self.parent, self.active | {"CONFIG_" + option + "=y"}, self.requested)


if __name__ == "__main__":
    unittest.main()
