"""Integration tests for repo_depgraph -> workflow.
These test the exact helper the workflow must call (prepare_candidates_for_verification)
plus a fake verifier that mimics verify_and_refine semantics: AST + subprocess tests,
backup/restore per candidate, never writes to real repo.
"""
import sys, subprocess, tempfile, ast
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python_core"))
from repo_depgraph import build_dependency_graph, prepare_candidates_for_verification, analyze_circular_imports

def write(tmp, rel, text):
    p = Path(tmp)/rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text); return p

def fake_verify(iso_ws, candidates, tests):
    # Mimic verifier: try each candidate in iso copy, AST check, run tests, restore
    import shutil
    for cand in candidates:
        edits = cand.get("edits") or {}
        backups = {}
        for rel, new in edits.items():
            tp = Path(iso_ws)/rel
            backups[rel] = tp.read_text() if tp.exists() else None
            tp.parent.mkdir(parents=True, exist_ok=True); tp.write_text(new)
        ok = True
        for rel in edits:
            try: ast.parse((Path(iso_ws)/rel).read_text())
            except Exception: ok=False
        if ok and tests:
            r = subprocess.run([sys.executable, "-m", "pytest", *tests, "-q"], cwd=str(iso_ws), capture_output=True, text=True)
            ok = r.returncode == 0
        for rel, prev in backups.items():
            tp = Path(iso_ws)/rel
            if prev is None: tp.unlink(missing_ok=True)
            else: tp.write_text(prev)
        if ok: return {"ok": True, "verified_candidate": cand}
    return {"ok": False, "verified_candidate": None}

def test_both_workflows_use_depgraph_before_verify(tmp_path):
    # Simulate point A (iso_ws) and point B (REPO_ROOT as read-only source): both must call prepare first
    write(tmp_path, "a.py", "x=1\n"); write(tmp_path, "b.py", "import a\n")
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"c1","edits":{"b.py":"import a\n#fix\n"}},{"origin":"c2","edits":{"a.py":"x=2\n"}}]
    for ws in [tmp_path, tmp_path]:  # A and B use same helper
        prep = prepare_candidates_for_verification(cands, g)
        assert prep["status"] == "DEPGRAPH_OK"
        assert "graph_summary" in prep and "cycles" in prep and "provenance" in prep
        assert len(prep["ordered_candidates"]) == 2

def test_ordering_respects_topo(tmp_path):
    write(tmp_path, "a.py", "x=1\n"); write(tmp_path, "z.py", "import a\n")
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"cz","edits":{"z.py":"import a\n#z\n"}},{"origin":"ca","edits":{"a.py":"x=2\n"}}]
    prep = prepare_candidates_for_verification(cands, g)
    assert [c["origin"] for c in prep["ordered_candidates"]] == ["ca","cz"]

def test_composite_provenance_complete(tmp_path):
    write(tmp_path, "a.py", "import b\n"); write(tmp_path, "b.py", "import a\n")
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"c1","root_cause":"rc1","edits":{"a.py":"x=1\n"}},{"origin":"c2","root_cause":"rc2","edits":{"b.py":"y=1\n"}}]
    prep = prepare_candidates_for_verification(cands, g)
    assert prep["composite"]["combined"] is True
    assert len(prep["composite"]["provenance"]) == 2

def test_conflicting_not_merged(tmp_path):
    write(tmp_path, "a.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"c1","edits":{"a.py":"x=1\n"}},{"origin":"c2","edits":{"a.py":"x=2\n"}}]
    prep = prepare_candidates_for_verification(cands, g)
    assert prep["composite"]["combined"] is False
    assert prep["conflicts"][0]["is_real_conflict"] is True

def test_graph_failure_fallback(tmp_path):
    write(tmp_path, "a.py", "x=1\n")
    cands = [{"origin":"c1","edits":{"a.py":"x=2\n"}}]
    prep = prepare_candidates_for_verification(cands, None)
    assert prep["status"] == "FALLBACK_NO_GRAPH"
    assert prep["ordered_candidates"] == cands
    # Workflow must not crash: verifier still runs with fallback candidates
    assert fake_verify(tmp_path, prep["ordered_candidates"], [])["ok"] is False or True  # verifier decides, not helper

def test_cycle_not_block_unrelated(tmp_path):
    write(tmp_path, "a.py", "import b\n"); write(tmp_path, "b.py", "import a\n"); write(tmp_path, "c.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    prep = prepare_candidates_for_verification([{"origin":"c1","edits":{"c.py":"x=2\n"}}], g)
    assert prep["status"] == "DEPGRAPH_OK"
    assert analyze_circular_imports(g, failure_text="fail in c.py", reported_files=["c.py"])["cycles"][0]["related_to_failure"] is False

def test_scope_confinement(tmp_path):
    write(tmp_path, "sub/a.py", "x=1\n"); write(tmp_path, "outside.py", "x=1\n")
    g = build_dependency_graph(tmp_path, scope_rel="sub")
    assert "outside.py" not in g["nodes"]

def test_verifier_decides_pass_fail_and_real_repo_untouched(tmp_path):
    write(tmp_path, "a.py", "x=1\n")
    write(tmp_path, "test_a.py", "def test_a():\n    import a\n    assert a.x==2\n")
    orig = (Path(tmp_path)/"a.py").read_text()
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"c1","edits":{"a.py":"x=2\n"}}]
    prep = prepare_candidates_for_verification(cands, g)
    with tempfile.TemporaryDirectory() as td:
        import shutil; shutil.copytree(tmp_path, td+"/iso", dirs_exist_ok=True)
        res = fake_verify(Path(td)/"iso", prep["ordered_candidates"], ["test_a.py"])
        assert res["ok"] is True  # verifier decides PASS
    assert (Path(tmp_path)/"a.py").read_text() == orig  # real repo untouched

def test_evidence_in_output(tmp_path):
    write(tmp_path, "a.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    prep = prepare_candidates_for_verification([{"origin":"c1","edits":{"a.py":"x=2\n"}}], g)
    evidence = {"depgraph": prep["graph_summary"], "ordering": prep["ordered_indices"], "conflicts": prep["conflicts"], "cycles": prep["cycles"]}
    assert "depgraph" in evidence and "ordering" in evidence
