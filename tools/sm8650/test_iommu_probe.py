# SPDX-License-Identifier: GPL-2.0-only
"""Regression cases for waffle project selection, SID matching and UFS properties."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from iommu_topology import check_host, included, node, prop, route

HOST = """
iommus = <&apps_smmu 0x60 0x0>;
qcom,iommu-dma = "fastmap";
qcom,iommu-dma-addr-pool = <0x1000 0xFFFFF000>;
qcom,iommu-msi-size = <0x1000>;
msi-parent = <&gic_its 0x60>;
dma-coherent;
phys = <&ufsphy_mem>;
shared-ice-cfg = <&ice_cfg>;
"""
TBU = """
a: qtb@10 {
    qcom,stream-id-range = <0x0 0x400>;
    qcom,iova-width = <36>;
};
b: qtb@20 {
    qcom,stream-id-range = <0x400 0x400>;
    qcom,iova-width = <32>;
};
"""


class PineappleTests(unittest.TestCase):
    def test_ufs(self):
        self.assertEqual(check_host(HOST), 96)

    def test_stream_ids(self):
        for original, replacement in (("0x60 0x0", "0x60 0x1"), ("its 0x60", "its 0x61"),
                                      ("apps_smmu", "gpu_smmu")):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                check_host(HOST.replace(original, replacement))

    def test_pool_and_msi(self):
        for original, replacement in (("fastmap", "default"), ("0xFFFFF000", "0xFFFFFFFF"),
                                      ("<0x1000>;", "<0>;"), ("dma-coherent;", ""),
                                      ("ice_cfg", "other"), ("ufsphy_mem", "other")):
            with self.subTest(original=original), self.assertRaises(ValueError):
                check_host(HOST.replace(original, replacement))

    def test_group_override(self):
        with self.assertRaises(ValueError):
            check_host(HOST + "qcom,iommu-group = <&other>;\n")

    def test_sid_boundary(self):
        self.assertEqual(route(TBU, 0x3ff), ("a", (36,)))
        self.assertEqual(route(TBU, 0x400), ("b", (32,)))
        with self.assertRaises(ValueError):
            route(TBU, 0x800)

    def test_ambiguous_route(self):
        with self.assertRaises(ValueError):
            route(TBU.replace("<0x400 0x400>", "<0x20 0x400>"), 0x60)

    def test_nested_status(self):
        body = node('&controller {\nstatus = "ok";\nchild {\nstatus = "disabled";\n};\n};', "&controller")
        self.assertEqual(prop(body, "status"), '"ok"')
        with self.assertRaises(ValueError):
            prop(body + '\nstatus = "disabled";', "status")

    def test_conflicting_overlays(self):
        with self.assertRaises(ValueError):
            node("&controller {};\n&controller {};", "&controller")

    def test_include_chain(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "board.dts").write_text('#include "common.dtsi"\n/* #include "missing" */\n')
            (root / "common.dtsi").write_text('//&controller {};\n&controller { };\n')
            files = {}
            included(root, root / "board.dts", files)
            self.assertEqual(len(files), 2)
            self.assertEqual(node(files[root / "common.dtsi"], "&controller").strip(), "")
