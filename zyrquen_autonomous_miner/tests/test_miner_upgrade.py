from zyrquen_autonomous_miner.git_discovery import fix_score
from zyrquen_autonomous_miner.pair_filter import filter_pairs

def test_fix_score_prefers_real_fixes():
    assert fix_score("Fix name clash after normalization", ["src/click/core.py"]) >= 3
    assert fix_score("Fix docs and changelog", ["docs/index.md"]) < 3
    assert fix_score("fix cov", [".【entity-github¦canonical_name=GitHub】/workflows/ci.yml"]) < 3
    assert fix_score("Add new feature", ["src/click/core.py"]) < 3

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
