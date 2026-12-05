"""Unit tests for the read-only repository corpus builder."""

from __future__ import annotations

import ast
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE_DIR))

from v2.repo_corpus_builder import (  # noqa: E402
    PRESERVED_UNSEEN_TASKS,
    _sha256_texts,
    build_diverse_training_corpus,
    build_repo_corpus_with_report,
    normalize_ast_sha256,
)
from v2.zyrquen_v2_trainer import ByteTokenizer, detect_task_leakage  # noqa: E402


class TestRepoCorpusBuilder(unittest.TestCase):
    def test_repo_corpus_extracts_valid_dedup_leak_free_phases(self) -> None:
        rep = build_repo_corpus_with_report(max_seq_len=512, run_sandbox=True, write_artifacts=False)
        manifest = rep["manifest"]
        p1 = rep["phase1_texts"]
        p2 = rep["phase2_texts"]

        # Strict provenance distinction: new repo corpus != original Step 6600 transfer_train.jsonl
        self.assertFalse(manifest["is_original_step6600_transfer_train"])
        self.assertFalse(manifest["original_transfer_train_recovered"])
        self.assertFalse(manifest["safe_for_step6600_continual_claim"])
        self.assertTrue(manifest["read_only_repo_scan"])

        # Size and split balance
        self.assertGreaterEqual(len(p1) + len(p2), 100)
        self.assertGreater(len(p1), 30)
        self.assertGreater(len(p2), 30)
        self.assertEqual(manifest["extraction_summary"]["phase1_count"], len(p1))
        self.assertEqual(manifest["extraction_summary"]["phase2_count"], len(p2))

        # Every sample parses cleanly and fits ByteTokenizer max_seq_len
        tok = ByteTokenizer()
        norm_asts = set()
        for text in p1 + p2:
            ast.parse(text)
            self.assertLessEqual(len(tok.encode(text, add_eos=True)), 512)
            h = normalize_ast_sha256(text)
            self.assertNotIn(h, norm_asts)
            norm_asts.add(h)

        # Zero leakage vs preserved 3 unseen tasks (text + function name + normalized AST)
        unseen = list(PRESERVED_UNSEEN_TASKS)
        self.assertEqual(detect_task_leakage(p1 + p2, unseen), [])
        self.assertEqual(manifest["leakage_verification"]["detect_task_leakage_count"], 0)
        unseen_ast_hashes = {normalize_ast_sha256(t.reference_solution) for t in unseen}
        self.assertTrue(norm_asts.isdisjoint(unseen_ast_hashes))

        # Manifest SHA256 hashes match exact texts
        self.assertEqual(manifest["dataset_fingerprints"]["phase1_dataset_sha256"], _sha256_texts(p1))
        self.assertEqual(manifest["dataset_fingerprints"]["phase2_dataset_sha256"], _sha256_texts(p2))
        self.assertEqual(
            manifest["dataset_fingerprints"]["combined_dataset_sha256"],
            _sha256_texts(p1 + p2),
        )

    def test_build_diverse_training_corpus_drop_in_signature_and_determinism(self) -> None:
        p1_a, p2_a = build_diverse_training_corpus(max_seq_len=512, run_sandbox=False)
        p1_b, p2_b = build_diverse_training_corpus(max_seq_len=512, run_sandbox=False)
        self.assertEqual(p1_a, p1_b)
        self.assertEqual(p2_a, p2_b)

    def test_filters_reject_syntax_deps_oversize_dups_and_unseen_clones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "python_core" / "v2").mkdir(parents=True)
            (root / "apps" / "core").mkdir(parents=True)

            (root / "python_core" / "v2" / "run_v2_sample.py").write_text(
                "def good_add(x, y):\n    return x + y\n\n"
                "def bad_dep(x):\n    return unknown_helper(x)\n\n"
                "def bad_os(cmd):\n    import os\n    return os.getcwd()\n",
                encoding="utf-8",
            )
            (root / "python_core" / "helpers.py").write_text(
                "def clone_dedup(vals):\n    return sorted(set(vals))\n\n"
                "def dup_add(a, b):\n    return a + b\n\n"
                "def good_mul(a, b):\n    return a * b\n",
                encoding="utf-8",
            )
            (root / "apps" / "core" / "ops.py").write_text(
                "def long_fn(x):\n" + "    x = x + 1\n" * 60 + "    return x\n",
                encoding="utf-8",
            )
            (root / "apps" / "core" / "broken.py").write_text(
                "def broken_fn(:\n    pass\n",
                encoding="utf-8",
            )

            rep = build_repo_corpus_with_report(
                repo_root=root,
                max_seq_len=200,
                include_task_builders=False,
                include_ast_functions=True,
                run_sandbox=True,
                write_artifacts=True,
                out_dir=root / "out",
            )
            summ = rep["manifest"]["extraction_summary"]
            bd = summ["rejection_breakdown"]
            self.assertEqual(summ["passed_total"], 2)
            self.assertGreaterEqual(bd.get("leakage_unseen_3_tasks", 0), 1)
            self.assertGreaterEqual(bd.get("duplicate_normalized_ast", 0), 1)
            self.assertGreaterEqual(bd.get("dependency_disallowed", 0), 1)
            self.assertGreaterEqual(bd.get("unsafe_builtin_or_io", 0), 1)
            self.assertGreaterEqual(bd.get("seq_len_exceeds_max", 0), 1)
            self.assertGreaterEqual(bd.get("ast_parse_error", 0), 1)
            self.assertTrue((root / "out" / "corpus_manifest.json").is_file())
            self.assertTrue((root / "out" / "phase1_train.jsonl").is_file())
            self.assertTrue((root / "out" / "phase2_train.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
