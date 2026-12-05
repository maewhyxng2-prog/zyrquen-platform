"""Tests for R1/R3 Cross-File AST Repository Graph & Unseen Bug Localization."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bug_localization import (  # noqa: E402
    build_repository_graph,
    evaluate_bug_localization,
    localize_bug,
)
from tool_center import get_tool_center_registry, run_autonomous_repair_loop  # noqa: E402


class BugLocalizationTests(unittest.TestCase):
    def _build_multifile_repo(self, root: Path) -> None:
        (root / "shop").mkdir(parents=True)
        (root / "shop" / "__init__.py").write_text("", encoding="utf-8")
        (root / "shop" / "tax.py").write_text(
            "def compute_vat(amount: float, rate: float) -> float:\n"
            "    if rate < 0:\n"
            "        raise ValueError('negative rate')\n"
            "    return amount / rate  # bug: should multiply\n",
            encoding="utf-8",
        )
        (root / "shop" / "pricing.py").write_text(
            "from shop.tax import compute_vat\n\n"
            "def calculate_invoice_total(subtotal: float, tax_rate: float) -> float:\n"
            "    tax = compute_vat(subtotal, tax_rate)\n"
            "    return round(subtotal + tax, 2)\n",
            encoding="utf-8",
        )
        (root / "shop" / "inventory.py").write_text(
            "def reserve_stock(stock: dict[str, int], sku: str, qty: int) -> int:\n"
            "    available = stock[sku]  # bug: missing KeyError guard\n"
            "    return available - qty\n",
            encoding="utf-8",
        )
        (root / "tests").mkdir(parents=True)
        (root / "tests" / "test_shop.py").write_text(
            "from shop.pricing import calculate_invoice_total\n"
            "from shop.inventory import reserve_stock\n\n"
            "def test_zero_tax():\n"
            "    assert calculate_invoice_total(100.0, 0.0) == 100.0\n\n"
            "def test_missing_sku():\n"
            "    assert reserve_stock({}, 'SKU-99', 1) == 0\n",
            encoding="utf-8",
        )

    def test_cross_file_graph_never_invents_files_or_symbols(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_loc_graph_") as tmp:
            repo = Path(tmp)
            self._build_multifile_repo(repo)
            graph = build_repository_graph(repo)
            self.assertEqual(graph["summary"]["file_count"], 5)
            self.assertIn("shop/tax.py", graph["files"])
            self.assertIn("shop/pricing.py", graph["reverse_dependencies"]["shop/tax.py"])

            no_match = localize_bug(
                repo,
                stderr="",
                query="Completely unrelated nonexistent_unicorn_service_xyz handler",
                top_k=3,
            )
            self.assertEqual(no_match["status"], "NO_MATCH")
            self.assertEqual(no_match["candidates"], [])

    def test_unseen_multifile_localization_benchmark(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_loc_eval_") as tmp:
            base = Path(tmp)
            # Case 1: Deep 2-hop traceback to shop/tax.py:compute_vat
            r1 = base / "repo1"
            self._build_multifile_repo(r1)
            # Case 2: Failing test without traceback frame inside implementation (2-hop call propagation)
            r2 = base / "repo2"
            self._build_multifile_repo(r2)
            # Case 3: SyntaxError in module
            r3 = base / "repo3"
            (r3 / "core").mkdir(parents=True)
            (r3 / "core" / "parser.py").write_text("def parse_tokens(text)\n    return text.split()\n", encoding="utf-8")
            (r3 / "core" / "helper.py").write_text("def noop():\n    return None\n", encoding="utf-8")
            # Case 4: NameError missing symbol in specific module
            r4 = base / "repo4"
            (r4 / "app").mkdir(parents=True)
            (r4 / "app" / "digest.py").write_text("def make_digest(raw: str) -> str:\n    return hashlib.sha256(raw.encode()).hexdigest()\n", encoding="utf-8")
            (r4 / "app" / "config.py").write_text("def get_mode() -> str:\n    return 'strict'\n", encoding="utf-8")

            cases = [
                {
                    "id": "unseen-deep-trace",
                    "split": "unseen",
                    "repo_root": str(r1),
                    "stderr": (
                        'Traceback (most recent call last):\n'
                        f'  File "{r1}/tests/test_shop.py", line 5, in test_zero_tax\n'
                        f'  File "{r1}/shop/pricing.py", line 4, in calculate_invoice_total\n'
                        f'  File "{r1}/shop/tax.py", line 4, in compute_vat\n'
                        "ZeroDivisionError: float division by zero\n"
                    ),
                    "query": "Fix zero tax division in invoice calculation",
                    "expected_file": "shop/tax.py",
                    "expected_symbol": "compute_vat",
                },
                {
                    "id": "unseen-test-call-propagation",
                    "split": "unseen",
                    "repo_root": str(r2),
                    "stderr": "AssertionError: reserve_stock raised KeyError for missing sku",
                    "failing_test": "tests/test_shop.py",
                    "query": "Fix reserve_stock KeyError when sku missing",
                    "expected_file": "shop/inventory.py",
                    "expected_symbol": "reserve_stock",
                },
                {
                    "id": "unseen-syntax-error",
                    "split": "unseen",
                    "repo_root": str(r3),
                    "stderr": "SyntaxError: expected ':'",
                    "query": "Repair syntax error in parser",
                    "expected_file": "core/parser.py",
                    "expected_symbol": "<module>",
                },
                {
                    "id": "unseen-name-error",
                    "split": "unseen",
                    "repo_root": str(r4),
                    "stderr": "NameError: name 'hashlib' is not defined",
                    "query": "Fix make_digest failure",
                    "expected_file": "app/digest.py",
                    "expected_symbol": "make_digest",
                },
            ]
            report = evaluate_bug_localization(cases, top_k=3)
            self.assertEqual(report["total_cases"], 4)
            self.assertEqual(report["top1_file_accuracy"], 1.0, report)
            self.assertEqual(report["top3_file_accuracy"], 1.0, report)
            self.assertEqual(report["symbol_accuracy"], 1.0, report)

    def test_development_error_diagnosis_exposes_localized_candidates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_loc_tool_") as tmp:
            data_dir = Path(tmp)
            ws = data_dir / "sandbox_workspaces" / "loc_ws"
            ws.mkdir(parents=True)
            (ws / "calc.py").write_text("def ratio(a, b):\n    return a / b\n", encoding="utf-8")
            reg = get_tool_center_registry()
            res = reg.execute(
                "development.error_diagnosis",
                {
                    "workspace": "loc_ws",
                    "stderr": 'File "calc.py", line 2, in ratio\nZeroDivisionError: division by zero',
                },
                user_role="admin",
                data_dir=data_dir,
            )
            self.assertTrue(res["ok"], res)
            out = res["output"]
            self.assertEqual(out["localization_status"], "LOCALIZED")
            self.assertGreaterEqual(len(out["localized_candidates"]), 1)
            self.assertEqual(out["localized_candidates"][0]["file"], "calc.py")
            self.assertEqual(out["localized_candidates"][0]["symbol"], "ratio")

    def test_localized_multifile_repair_synthesis_and_negative_rollback(self) -> None:
        # 1. Iterative 2-round cross-file repair: missing cross-file import + TypeError kwarg typo across modules
        with tempfile.TemporaryDirectory(prefix="zyrquen_repair_multi_") as tmp:
            ws = Path(tmp)
            (ws / "billing").mkdir(parents=True)
            (ws / "billing" / "__init__.py").write_text("", encoding="utf-8")
            (ws / "billing" / "tax_rules.py").write_text(
                "def compute_vat(subtotal: float, rate: float = 0.07) -> float:\n"
                "    return round(subtotal * rate, 2)\n",
                encoding="utf-8",
            )
            (ws / "billing" / "invoice.py").write_text(
                "def build_invoice_total(subtotal: float, tax_rate: float) -> float:\n"
                "    vat = compute_vat(subtotal, rat=tax_rate)\n"
                "    return round(subtotal + vat, 2)\n",
                encoding="utf-8",
            )
            (ws / "test_billing.py").write_text(
                "import unittest\n"
                "from billing.invoice import build_invoice_total\n\n"
                "class BillingTest(unittest.TestCase):\n"
                "    def test_total(self):\n"
                "        self.assertEqual(build_invoice_total(100.0, 0.1), 110.0)\n",
                encoding="utf-8",
            )
            res = run_autonomous_repair_loop(
                ws,
                goal="Repair cross-file billing import and kwarg typo",
                max_repair_rounds=3,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["status"], "VERIFIED")
            self.assertEqual(res["repair_rounds_used"], 2)
            repaired_src = (ws / "billing" / "invoice.py").read_text(encoding="utf-8")
            self.assertIn("from billing.tax_rules import compute_vat", repaired_src)
            self.assertIn("rate=tax_rate", repaired_src)

        # 2. AttributeError typo + localized line ZeroDivisionError repair
        with tempfile.TemporaryDirectory(prefix="zyrquen_repair_attr_div_") as tmp:
            ws = Path(tmp)
            (ws / "metrics.py").write_text(
                "class Accumulator:\n"
                "    def mean(self, values: list[float]) -> float:\n"
                "        total = sum(values)\n"
                "        avg = total / len(values)\n"
                "        return avg\n\n"
                "def summarize(items: list[float]) -> float:\n"
                "    acc = Accumulator()\n"
                "    return acc.meaen(items)\n",
                encoding="utf-8",
            )
            (ws / "test_metrics.py").write_text(
                "import unittest\n"
                "from metrics import summarize\n\n"
                "class MetricsTest(unittest.TestCase):\n"
                "    def test_nonempty(self):\n"
                "        self.assertEqual(summarize([2.0, 4.0]), 3.0)\n"
                "    def test_empty(self):\n"
                "        self.assertEqual(summarize([]), 0.0)\n",
                encoding="utf-8",
            )
            res = run_autonomous_repair_loop(
                ws,
                goal="Repair attribute typo and empty-collection division",
                max_repair_rounds=3,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["status"], "VERIFIED")
            final_src = (ws / "metrics.py").read_text(encoding="utf-8")
            self.assertIn("acc.mean(items)", final_src)
            self.assertIn("if not values:", final_src)


if __name__ == "__main__":
    unittest.main()
