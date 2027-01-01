# SPDX-License-Identifier: GPL-2.0-only
from graphlib import CycleError
from contextlib import redirect_stdout
import io
import unittest

from sched_probe import dependencies, objects


class ScheduleProbeTest(unittest.TestCase):
    def graph(self, results, providers=()):
        with redirect_stdout(io.StringIO()):
            return dependencies(results, set(providers))

    def test_selected_objects(self):
        mk = """mod-y := main.o
mod-$(CONFIG_A) += group.o task.o
mod-$(CONFIG_B) += skip.o
mod-$(CONFIG_C) += extra.o
other-y := other.o"""
        self.assertEqual([p.name for p in objects(mk, "mod", {"CONFIG_A": "y", "CONFIG_C": "m"})],
                         ["main.c", "group.c", "task.c", "extra.c"])

    def test_duplicate_object(self):
        with self.assertRaisesRegex(ValueError, "bad object"):
            objects("mod-y := main.o main.o", "mod", {})

    def test_unknown_make_syntax(self):
        with self.assertRaisesRegex(ValueError, "unexpected Makefile"):
            objects("mod-conditional = wildcard.o", "mod", {})

    def test_unexported_definition_is_not_a_provider(self):
        order, gaps = self.graph({"caller": (set(), {"gki", "private", "public"}, set()),
                                  "owner": ({"private", "public"}, set(), {"public"})}, {"gki"})
        self.assertEqual(order, ("owner", "caller"))
        self.assertEqual(gaps, {"private"})

    def test_undefined_export(self):
        with self.assertRaisesRegex(ValueError, "exports undefined"):
            self.graph({"module": (set(), set(), {"missing"})})

    def test_collision(self):
        module = ({"value"}, set(), {"value"})
        with self.assertRaisesRegex(ValueError, "duplicate export"):
            self.graph({"a": module, "b": module})
        with self.assertRaisesRegex(ValueError, "duplicate export"):
            self.graph({"a": module}, {"value"})

    def test_cycle(self):
        with self.assertRaises(CycleError):
            self.graph({"a": ({"x"}, {"y"}, {"x"}), "b": ({"y"}, {"x"}, {"y"})})


if __name__ == "__main__":
    unittest.main()
