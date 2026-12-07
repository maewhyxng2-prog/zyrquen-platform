"""Tests for: delta sandbox policy, targeted missing-colon repair, unbound-name typo repair."""
import ast
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tool_center.sandbox import inspect_patch_delta_policy
from tool_center.software_engineering import (
    _repair_missing_colon_at_reported_lines,
    _replace_unbound_name_on_line,
)


class DeltaPolicyTests(unittest.TestCase):
    def test_preexisting_violation_is_tolerated(self):
        before = "import pathlib\n\ndef f(x):\n    return x\n"
        after = "import pathlib\n\ndef f(x):\n    return x + 1\n"
        self.assertTrue(inspect_patch_delta_policy(before, after)["ok"])

    def test_new_banned_import_is_refused(self):
        before = "def f(x):\n    return x\n"
        after = "import subprocess\n\ndef f(x):\n    return x\n"
        self.assertFalse(inspect_patch_delta_policy(before, after)["ok"])

    def test_new_banned_call_is_refused_even_with_preexisting_ones(self):
        before = "import pathlib\nx = getattr(a, 'b')\n"
        after = "import pathlib\nx = getattr(a, 'b')\ny = eval('1')\n"
        self.assertFalse(inspect_patch_delta_policy(before, after)["ok"])

    def test_unparseable_original_only_accepts_colon_only_edit(self):
        before = "if x\n    pass\n"
        self.assertTrue(inspect_patch_delta_policy(before, "if x:\n    pass\n")["ok"])
        self.assertFalse(inspect_patch_delta_policy(before, "import os\nif x:\n    pass\n")["ok"])

    def test_colon_repair_that_activates_hidden_banned_statement_is_refused(self):
        # A restricted statement under a header that lacked its colon is activated by the repair.
        before = "if True\n    import subprocess\n"
        self.assertFalse(inspect_patch_delta_policy(before, "if True:\n    import subprocess\n")["ok"])
        before = "if eval(x)\n    pass\n"
        self.assertFalse(inspect_patch_delta_policy(before, "if eval(x):\n    pass\n")["ok"])
        before = "def f(a):\n    if a\n        for i in a:\n            import os\n"
        after = "def f(a):\n    if a:\n        for i in a:\n            import os\n"
        self.assertFalse(inspect_patch_delta_policy(before, after)["ok"])

    def test_colon_repair_tolerates_violations_outside_the_repaired_block(self):
        before = "import pathlib\n\ndef f(a):\n    if a\n        return a\n"
        after = "import pathlib\n\ndef f(a):\n    if a:\n        return a\n"
        self.assertTrue(inspect_patch_delta_policy(before, after)["ok"])


class ColonRepairTests(unittest.TestCase):
    def test_only_reported_line_is_changed(self):
        src = "def f(\n    a,\n    b,\n):\n    if a\n        return b\n"
        out = _repair_missing_colon_at_reported_lines(src)
        self.assertEqual(out, "def f(\n    a,\n    b,\n):\n    if a:\n        return b\n")

    def test_returns_none_for_other_syntax_errors(self):
        self.assertIsNone(_repair_missing_colon_at_reported_lines("x = (1,\n"))


class UnboundNameTests(unittest.TestCase):
    def test_renames_unbound_not_comprehension_bound(self):
        line = "    ok = any(part in D or part.startswith('.') for part in part)\n"
        src = "def g(parts, D):\n" + line
        tree = ast.parse(src)
        out = _replace_unbound_name_on_line(tree, line, 2, "part", "parts")
        self.assertEqual(out, "    ok = any(part in D or part.startswith('.') for part in parts)\n")


if __name__ == "__main__":
    unittest.main()
