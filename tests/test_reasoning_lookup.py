from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
PYTHON_CORE_DIR = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intelligence_workflow as iw  # noqa: E402
import zyrquen_core as zc  # noqa: E402
from legacy_compat import (  # noqa: E402
    ResearchSource,
    ResearchVerifier,
    VerifiedKnowledgeStore,
)


class TestReasoningLookup(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_rl_test_")
        self.data_dir = Path(self._tmp.name)
        self.ckpt_dir = self.data_dir / "checkpoints"
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "test_rl.db"
        self._prev_data_dir = os.environ.get("ZYRQUEN_DATA_DIR")
        self._prev_zc_data_dir = zc.DATA_DIR
        self._prev_zc_ckpt_dir = zc.CHECKPOINT_DIR
        self._prev_zc_db_path = zc.DB_PATH
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
        zc.DATA_DIR = self.data_dir
        zc.CHECKPOINT_DIR = self.ckpt_dir
        zc.DB_PATH = self.db_path
        zc.init_db()
        self.conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        iw.init_workflow_intelligence_schema(self.conn)

    def tearDown(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        zc.DATA_DIR = self._prev_zc_data_dir
        zc.CHECKPOINT_DIR = self._prev_zc_ckpt_dir
        zc.DB_PATH = self._prev_zc_db_path
        if self._prev_data_dir is None:
            os.environ.pop("ZYRQUEN_DATA_DIR", None)
        else:
            os.environ["ZYRQUEN_DATA_DIR"] = self._prev_data_dir
        self._tmp.cleanup()

    def _insert_triple(
        self,
        triple_id: str,
        subject: str,
        relation: str,
        obj: str,
        source: str,
        confidence: float,
    ) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO knowledge_triples
                    (id, subject, relation, object, source, confidence, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'tester', '2026-01-01T00:00:00Z')
                """,
                (triple_id, subject, relation, obj, source, confidence),
            )

    def test_lookup_uses_corroborated_triples_without_claiming_model_inference(self) -> None:
        self._insert_triple(
            "kt-valid",
            "zyrquen",
            "enforces_gate",
            "tier2_hmac_approval",
            "verified_docs",
            0.95,
        )

        res = iw.submit_intelligence_command(
            self.conn,
            {
                "command": "Inspect how zyrquen enforces_gate on python_core",
                "target_path": "python_core/legacy_compat.py",
                "permission_policy": "read_only",
                "user_id": "lookup-tester",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(res["ok"])
        run = res["run"]

        understand_ev = next(ev for ev in run["evidence"] if ev.get("kind") == "understand")
        understand = understand_ev["payload"]
        self.assertGreaterEqual(understand["memory_context_hits"], 1)
        statements = [m["statement"] for m in understand["matched_memory"]]
        self.assertIn("zyrquen enforces_gate tier2_hmac_approval", statements)

        attr = run["source_attribution"]
        self.assertEqual(attr["verified_memory"]["status"], "ACTIVE")
        self.assertGreaterEqual(attr["verified_memory"]["verified_records_used"], 1)
        self.assertEqual(attr["native_model"]["status"], "UNVERIFIED")
        self.assertIs(attr["external_runtime"]["used"], False)

    def test_lookup_filters_low_confidence_uncorroborated_conflicting_and_stale_triples(self) -> None:
        self._insert_triple("kt-low", "omega_token", "maps_to", "low_conf", "verified_docs", 0.5)
        self._insert_triple("kt-unc", "omega_token", "maps_to", "uncorroborated_val", "uncorroborated_feed", 0.99)
        self._insert_triple("kt-con", "omega_token", "maps_to", "conflicting_val", "conflicting_report", 0.99)
        self._insert_triple("kt-stl", "omega_token", "maps_to", "stale_val", "stale_snapshot", 0.99)

        understand, matched = iw._understand_command(
            self.conn,
            command="Inspect omega_token mapping",
            mode="auto",
            target_path="python_core/legacy_compat.py",
            workspace_name="default",
            permission_policy="read_only",
            has_mutations=False,
        )
        self.assertEqual(understand["memory_context_hits"], 0)
        self.assertEqual(matched, [])

    def test_unknown_entity_abstains_cleanly_without_fabrication(self) -> None:
        res = iw.submit_intelligence_command(
            self.conn,
            {
                "command": "Inspect unknown_quantum_module_xyz behavior",
                "target_path": "python_core/legacy_compat.py",
                "permission_policy": "read_only",
                "user_id": "lookup-tester",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(res["ok"])
        run = res["run"]
        understand_ev = next(ev for ev in run["evidence"] if ev.get("kind") == "understand")
        understand = understand_ev["payload"]
        self.assertEqual(understand["memory_context_hits"], 0)
        self.assertEqual(understand["matched_memory"], [])
        self.assertEqual(run["source_attribution"]["verified_memory"]["status"], "NO_MATCHES")
        self.assertEqual(run["source_attribution"]["verified_memory"]["verified_records_used"], 0)
        self.assertIs(run["source_attribution"]["provenance"]["fallback_to_external_forbidden"], True)

    def test_verified_knowledge_store_persists_only_corroborated_claims(self) -> None:
        verifier = ResearchVerifier()
        store = VerifiedKnowledgeStore()
        self.assertIsNone(store.get("python_ast"))

        verdict = verifier.verify_claim(
            topic="python_ast",
            sources=[
                ResearchSource(
                    source_id="src-1",
                    source_url="https://docs.python.org/3/library/ast.html",
                    retrieved_at="2026-01-01T00:00:00Z",
                    claim_text="ast.parse parses source into an AST without execution.",
                ),
                ResearchSource(
                    source_id="src-2",
                    source_url="https://peps.python.org/pep-0008/",
                    retrieved_at="2026-01-01T00:00:00Z",
                    claim_text="ast.parse parses source into an AST without execution.",
                ),
            ],
            knowledge_store=store,
        )
        self.assertEqual(verdict.status, "VERIFIED")
        self.assertTrue(verdict.learnable)
        record = store.get("python_ast")
        self.assertIsNotNone(record)
        self.assertEqual(record["sources"], ["src-1", "src-2"])


if __name__ == "__main__":
    unittest.main()
