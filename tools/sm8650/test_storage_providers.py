# SPDX-License-Identifier: GPL-2.0-only
"""Negative controls for the device_info and Pineapple provider checks."""

import unittest

from storage_providers import check_provider
from storage_topology import graph, ids, path


class ProvidersTest(unittest.TestCase):
    def setUp(self):
        self.needs = {"get_project", "get_Modem_Version", "get_Operator_Version", "proc_create_data"}
        self.gives = {"register_device_proc", "register_device_proc_for_ufsplus"}
        self.known = dict.fromkeys(self.needs, "provider")

    def test_exports_registered(self):
        check_provider("device_info", self.gives, self.needs, self.gives, self.known)
        self.assertTrue(all(self.known[k] == "device_info" for k in self.gives))

    def test_missing_definition_or_export(self):
        for symbol in self.gives:
            for defined, exported in ((self.gives - {symbol}, self.gives),
                                      (self.gives, self.gives - {symbol})):
                with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError, symbol):
                    check_provider("device_info", defined, self.needs, exported, self.known)
        self.assertEqual(set(self.known), self.needs)

    def test_missing_oproject(self):
        with self.assertRaisesRegex(ValueError, "get_project"):
            check_provider("device_info", self.gives, self.needs - {"get_project"}, self.gives, self.known)

    def test_missing_cmd_db(self):
        with self.assertRaisesRegex(ValueError, "cmd_db_read_addr"):
            check_provider("clk-rpmh", set(), {"rpmh_write", "rpmh_write_async"}, set(), self.known)

    def test_unresolved(self):
        with self.assertRaisesRegex(ValueError, "missing_symbol"):
            check_provider("device_info", self.gives, self.needs | {"missing_symbol"}, self.gives, self.known)

    def test_duplicate_provider(self):
        self.known["register_device_proc"] = "other"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check_provider("device_info", self.gives, self.needs, self.gives, self.known)


FABRIC = """
static struct qcom_icc_node input = {
    .id = A,
    .num_links = 1,
    .links = { B },
};
static struct qcom_icc_node output = {
    .id = B,
};
static struct qcom_icc_node *test_nodes[] = {
    [A] = &input,
    [B] = &output,
};
static struct qcom_icc_desc pineapple_test = {
    .nodes = test_nodes,
};
{ .compatible = "qcom,pineapple-test", .data = &pineapple_test },
"""


class TopologyTest(unittest.TestCase):
    def test_link_direction(self):
        edges, owners = graph(FABRIC, {"A": 53, "B": 512})
        self.assertEqual(path(edges, "A", "B"), ["A", "B"])
        self.assertEqual(owners, {"A": "test", "B": "test"})
        with self.assertRaisesRegex(ValueError, "unreachable"):
            path(edges, "B", "A")

    def test_loop(self):
        with self.assertRaisesRegex(ValueError, "unreachable"):
            path({"A": ["B"], "B": ["A"]}, "A", "C")

    def test_invalid_numbering(self):
        with self.assertRaisesRegex(ValueError, "non-unique"):
            graph(FABRIC, {"A": 52, "B": 52})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            ids("#define A 52\n#define A 53\n")

    def test_bad_graph(self):
        for text in ("[A] = &input", ".num_links = 1", ".links = { B }"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                graph(FABRIC.replace(text, ""), {"A": 53, "B": 512})


if __name__ == "__main__":
    unittest.main()
