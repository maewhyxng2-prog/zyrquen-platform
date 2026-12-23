from zyrquen_autonomous_miner.git_discovery import score_subject
from zyrquen_autonomous_miner.repair_pairs import filter_pairs

def test_score_subject_prefers_real_fixes():
    assert score_subject("Fix name clash after normalization", ["src/click/core.py"]) >= 3
    assert score_subject("Fix docs and changelog", ["docs/index.md"]) < 3
    assert score_subject("fix cov", [".【entity-github¦canonical_name=GitHub】/workflows/ci.yml"]) < 3
    assert score_subject("Add new feature", ["src/click/core.py"]) < 3

def _row(path, before, after, pair_id):
    return {"path": path, "before": before, "after": after,
            "patch": f"--- a/{path}\n+++ b/{path}\n@@\n-{before}\n+{after}\n",
            "before_sha256": pair_id + "b",
            "after_sha256": pair_id + "a", "pair_id": pair_id}

def test_filter_pairs_drops_noise_and_duplicates():
    rows = [
        _row("src/app.py", "x = 1\n", "x = 2\n", "1"),
        _row("src/app.py", "x = 1\n", "x = 2\n", "1"),
        _row("tests/test_app.py", "assert x == 1\n", "assert x == 2\n", "2"),
        _row("README.md", "a\n", "b\n", "3"),
        _row("src/app.py", "x=1\n", "x = 1\n", "4"),
    ]
    kept, counts = filter_pairs(rows)
    assert len(kept) == 1
    assert counts["dropped_duplicate"] == 1
    assert counts["dropped_test_file"] == 1
    assert counts["dropped_noise_file"] == 1
    assert counts["dropped_whitespace_only"] == 1

def test_enrich_pairs_semantic_dedupe_and_security():
    from zyrquen_autonomous_miner.repair_pairs import enrich_pairs
    rows = [
        {"path": "a.py", "before": "x=1\n", "after": "x = f(y)\n",
         "patch": "+x = f(y)\n", "after_sha256": "1",
         "diff_added": 1, "diff_removed": 1},
        {"path": "b.py", "before": "x=1\n", "after": "z = g(w)\n",
         "patch": "+z = g(w)\n", "after_sha256": "2",
         "diff_added": 1, "diff_removed": 1},
        {"path": "c.py", "before": "x=1\n", "after": "eval(s)\n",
         "patch": "+eval(s)\n", "after_sha256": "3",
         "diff_added": 30, "diff_removed": 5},
    ]
    kept, dropped = enrich_pairs(rows)
    assert len(kept) == 2
    assert dropped["semantic_duplicate"] == 1
    assert kept[0]["difficulty"] == "easy"
    assert kept[1]["difficulty"] == "hard"
    assert kept[1]["security_flags"] == ["eval"]

def test_write_manifest_hashes_outputs(tmp_path):
    import hashlib
    import json
    from zyrquen_autonomous_miner.verified_repair import write_manifest
    (tmp_path / "summary.json").write_text("{}", encoding="utf-8")
    manifest = write_manifest(tmp_path)
    entry = manifest["files"]["summary.json"]
    assert entry["sha256"] == hashlib.sha256(b"{}").hexdigest()
    assert entry["bytes"] == 2
    saved = json.loads(
        (tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert saved["format"] == "zyrquen.miner.v2.manifest.v1"
