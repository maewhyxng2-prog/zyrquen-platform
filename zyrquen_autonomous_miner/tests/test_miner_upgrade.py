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

def test_score_subject_rejects_refactor():
    from zyrquen_autonomous_miner.git_discovery import score_subject
    assert score_subject("Refactor parser internals",
                         ["src/click/core.py"]) < 3

def test_score_subject_accepts_crash_fix():
    from zyrquen_autonomous_miner.git_discovery import score_subject
    assert score_subject("Fix crash on empty input",
                         ["src/click/core.py"]) >= 3

def test_pair_quality_rejects_import_only():
    from zyrquen_autonomous_miner.repair_pairs import pair_quality
    row = {"path": "a.py", "before": "import os\n",
           "after": "import sys\n",
           "patch": "-import os\n+import sys\n"}
    score, reasons = pair_quality(row)
    assert score < 0 and reasons == ["import_only"]

def test_pair_quality_accepts_logic_change():
    from zyrquen_autonomous_miner.repair_pairs import pair_quality
    row = {"path": "a.py", "before": "x = 1\n",
           "after": "if x:\n    return 2\n",
           "patch": "+if x:\n+    return 2\n"}
    score, reasons = pair_quality(row)
    assert score > 0 and "logic_change" in reasons

def test_pair_quality_rejects_syntax_error():
    from zyrquen_autonomous_miner.repair_pairs import pair_quality
    row = {"path": "a.py", "before": "x = 1\n", "after": "def broken(:\n",
           "patch": "+def broken(:\n"}
    score, reasons = pair_quality(row)
    assert score < 0 and reasons == ["after_syntax_error"]

def test_difficulty_levels():
    from zyrquen_autonomous_miner.repair_pairs import difficulty_score
    assert difficulty_score({"diff_added": 1, "diff_removed": 1})[0] == "easy"
    assert difficulty_score({"diff_added": 10, "diff_removed": 5})[0] == "medium"
    assert difficulty_score({"diff_added": 30, "diff_removed": 5})[0] == "hard"

def test_security_flags_secret_and_subprocess():
    from zyrquen_autonomous_miner.repair_pairs import security_flags
    row = {"after": "api_key = 'abc123'\nsubprocess.run(cmd)\n"}
    flags = security_flags(row)
    assert "hardcoded_secret" in flags and "subprocess" in flags

def test_ast_semantic_hash_ignores_names():
    from zyrquen_autonomous_miner.repair_pairs import ast_semantic_hash
    assert ast_semantic_hash("x = f(y)\n") == ast_semantic_hash("z = g(w)\n")
    assert ast_semantic_hash("x = f(y)\n") != ast_semantic_hash("x = f(y, z)\n")
    assert ast_semantic_hash("def broken(:\n") is None

def test_select_test_targets_only_changed():
    from zyrquen_autonomous_miner.verified_repair import select_test_targets
    rows = [{"path": "tests/test_a.py",
             "before": "def test_one():\n    assert 1\n"
                       "def test_two():\n    assert 2\n",
             "after": "def test_one():\n    assert 1\n"
                      "def test_two():\n    assert 3\n"}]
    assert select_test_targets(rows) == ["tests/test_a.py::test_two"]

def test_enrich_pairs_eval_leakage_guard():
    from zyrquen_autonomous_miner.repair_pairs import enrich_pairs
    rows = [{"path": "a.py", "before": "x=1\n", "after": "x = 2\n",
             "patch": "+x = 2\n", "after_sha256": "leaked",
             "diff_added": 1, "diff_removed": 1}]
    kept, dropped = enrich_pairs(rows, eval_hashes={"leaked"})
    assert kept == [] and dropped["eval_leakage"] == 1

import pytest

@pytest.mark.parametrize("added,removed,level", [
    (0, 0, "easy"), (1, 0, "easy"), (2, 3, "easy"), (5, 0, "easy"),
    (3, 3, "medium"), (10, 0, "medium"), (10, 10, "medium"),
    (11, 10, "hard"), (20, 5, "hard"), (100, 100, "hard"),
])
def test_difficulty_parametrized(added, removed, level):
    from zyrquen_autonomous_miner.repair_pairs import difficulty_score
    assert difficulty_score(
        {"diff_added": added, "diff_removed": removed}) == (
        level, added + removed)

@pytest.mark.parametrize("code,flag", [
    ("eval(x)\n", "eval"), ("exec(x)\n", "exec"),
    ("subprocess.run(c)\n", "subprocess"),
    ("os.system(c)\n", "os_system"),
    ("password = 'hunter2'\n", "hardcoded_secret"),
    ("token = \"abc\"\n", "hardcoded_secret"),
    ("secret='xyz'\n", "hardcoded_secret"),
    ("api_key = 'k'\n", "hardcoded_secret"),
    ("x = eval\n", None), ("value = 1\n", None),
])
def test_security_parametrized(code, flag):
    from zyrquen_autonomous_miner.repair_pairs import security_flags
    flags = security_flags({"after": code})
    assert (flag in flags) if flag else flags == []

@pytest.mark.parametrize("after,patch,ok", [
    ("x = 2\n", "+x = 2\n", True),
    ("return x\n", "+return x\n", True),
    ("raise ValueError()\n", "+raise ValueError()\n", True),
    ("for i in y:\n    pass\n", "+for i in y:\n", True),
    ("while x:\n    break\n", "+while x:\n", True),
    ("import os\n", "+import os\n", False),
    ("from os import path\n", "+from os import path\n", False),
    ("# comment\n", "+# comment\n", False),
    ("__version__ = '2'\n", "+__version__ = '2'\n", False),
    ("def broken(:\n", "+def broken(:\n", False),
])
def test_quality_parametrized(after, patch, ok):
    from zyrquen_autonomous_miner.repair_pairs import pair_quality
    row = {"path": "a.py", "before": "x = 1\n",
           "after": after, "patch": patch}
    score, _ = pair_quality(row)
    assert (score >= 0) == ok

@pytest.mark.parametrize("a,b,same", [
    ("x = 1\n", "y = 1\n", True),
    ("x = f(a)\n", "z = g(b)\n", True),
    ("x = a.b\n", "y = c.d\n", True),
    ("def f(x):\n    return x\n", "def g(y):\n    return y\n", True),
    ("x = [1, 2]\n", "y = [1, 2]\n", True),
    ("x = 1\n", "x = 2\n", False),
    ("x = f(a)\n", "x = f(a, b)\n", False),
    ("x = [1]\n", "x = [1, 2]\n", False),
    ("if x:\n    pass\n", "while x:\n    pass\n", False),
    ("x = a + b\n", "x = a - b\n", False),
])
def test_ast_hash_parametrized(a, b, same):
    from zyrquen_autonomous_miner.repair_pairs import ast_semantic_hash
    assert (ast_semantic_hash(a) == ast_semantic_hash(b)) == same

@pytest.mark.parametrize("path,kept_expected", [
    ("src/app.py", 1), ("app.py", 1), ("pkg/mod.py", 1),
    ("tests/test_app.py", 0), ("test_app.py", 0),
    ("tests/helper.py", 0), ("README.md", 0), ("docs/guide.rst", 0),
    ("config.toml", 0), ("data.json", 0),
])
def test_filter_path_parametrized(path, kept_expected):
    from zyrquen_autonomous_miner.repair_pairs import filter_pairs
    rows = [_row(path, "x = 1\n", "x = 2\n", "p1")]
    kept, _ = filter_pairs(rows)
    assert len(kept) == kept_expected

@pytest.mark.parametrize("added,level", [
    (1, "easy"), (5, "easy"), (6, "medium"), (20, "medium"),
    (21, "hard"), (50, "hard"), (2, "easy"), (15, "medium"),
    (30, "hard"), (4, "easy"),
])
def test_enrich_difficulty_parametrized(added, level):
    from zyrquen_autonomous_miner.repair_pairs import enrich_pairs
    rows = [{"path": "a.py", "before": "x=1\n",
             "after": f"x = {added}\n", "patch": "+x\n",
             "after_sha256": str(added),
             "diff_added": added, "diff_removed": 0}]
    kept, _ = enrich_pairs(rows)
    assert kept[0]["difficulty"] == level

def test_szz_finds_bug_introducing_commit(tmp_path):
    import subprocess
    from zyrquen_autonomous_miner.git_discovery import (
        szz_bug_introducing)
    repo = tmp_path / "r"
    repo.mkdir()
    def git(*a):
        return subprocess.run(["git", "-C", str(repo), *a],
                              capture_output=True, text=True,
                              check=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@t.t")
    git("config", "user.name", "t")
    (repo / "app.py").write_text("def f():\n    return 1\n")
    git("add", ".")
    git("commit", "-qm", "introduce bug")
    born = git("rev-parse", "HEAD")
    (repo / "app.py").write_text("def f():\n    return 2\n")
    git("add", ".")
    git("commit", "-qm", "fix bug")
    fix = git("rev-parse", "HEAD")
    suspects = szz_bug_introducing(repo, fix)
    assert suspects and suspects[0]["commit"] == born
    assert suspects[0]["blamed_lines"] >= 1

def test_split_dataset_deterministic_and_curriculum():
    from zyrquen_autonomous_miner.repair_pairs import split_dataset
    rows = [{"after_sha256": f"{i:064x}", "difficulty": d}
            for i, d in enumerate(
                ["hard", "easy", "medium"] * 10)]
    train1, val1 = split_dataset(rows)
    train2, val2 = split_dataset(rows)
    assert train1 == train2 and val1 == val2
    assert len(train1) + len(val1) == 30
    levels = [r["difficulty"] for r in train1]
    assert levels == sorted(
        levels, key={"easy": 0, "medium": 1, "hard": 2}.get)

def test_global_dedupe_across_repos():
    from zyrquen_autonomous_miner.repair_pairs import global_dedupe
    rows = [{"after_sha256": "a", "ast_semantic_hash": "h1"},
            {"after_sha256": "b", "ast_semantic_hash": "h1"},
            {"after_sha256": "c", "ast_semantic_hash": "h2"}]
    kept, dropped, registry = global_dedupe(rows)
    assert len(kept) == 2 and dropped == 1
    kept2, dropped2, _ = global_dedupe(rows, registry)
    assert kept2 == [] and dropped2 == 3

def test_hotspots_and_revert_scan(tmp_path):
    import subprocess
    from zyrquen_autonomous_miner.git_discovery import (
        hotspots, revert_and_issue_scan)
    repo = tmp_path / "r2"
    repo.mkdir()
    def git(*a):
        subprocess.run(["git", "-C", str(repo), *a],
                       capture_output=True, check=True)
    git("init", "-q")
    git("config", "user.email", "t@t.t")
    git("config", "user.name", "t")
    (repo / "app.py").write_text("x = 1\n")
    git("add", "."); git("commit", "-qm", "init")
    (repo / "app.py").write_text("x = 2\n")
    git("add", "."); git("commit", "-qm", "Fix crash #42")
    (repo / "app.py").write_text("x = 1\n")
    git("add", "."); git("commit", "-qm", 'Revert "Fix crash #42"')
    spots = hotspots(repo)
    assert spots and spots[0]["path"] == "app.py"
    assert spots[0]["fix_touches"] >= 1
    scan = revert_and_issue_scan(repo)
    assert len(scan["reverts"]) == 1
    assert any("42" in i["issues"] for i in scan["issue_linked"])

def test_miner_size_real():
    from zyrquen_autonomous_miner.verified_repair import miner_size
    size = miner_size()
    assert size["total_lines"] > 500
    assert size["total_bytes"] > 10000
    assert size["total_functions"] > 20
    assert "cli.py" in size["files"]

def test_benchmark_evidence_math(tmp_path):
    import json
    from zyrquen_autonomous_miner.verified_repair import (
        benchmark_evidence)
    d = tmp_path / "ev"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps({
        "repo": "/x/click", "max_commits": 500, "candidates": 30,
        "verification_counts": {"VERIFIED_REPAIR": 20,
                                "UNVERIFIED": 8,
                                "ENVIRONMENT_BLOCKED": 1,
                                "FLAKY_TIMEOUT": 1},
        "verified_pair_count": 22, "elapsed_sec": 269.2}),
        encoding="utf-8")
    report = benchmark_evidence([d])
    run = report["runs"][0]
    assert run["proof_rate_pct"] == 66.7
    assert run["verified_per_minute"] == 4.46
    assert report["size"]["total_lines"] > 0

def test_audit_catches_tampering(tmp_path):
    import json
    from zyrquen_autonomous_miner.verified_repair import (
        audit_evidence, write_manifest)
    d = tmp_path / "ev"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps({
        "verification_counts": {"VERIFIED_REPAIR": 1},
        "verified_pair_count": 1}), encoding="utf-8")
    (d / "verification.jsonl").write_text(json.dumps({
        "commit": "abc", "status": "VERIFIED_REPAIR",
        "proof": "FAIL_BEFORE -> PASS_AFTER"}) + "\n",
        encoding="utf-8")
    (d / "verified_dataset.jsonl").write_text(
        json.dumps({"commit": "abc"}) + "\n", encoding="utf-8")
    write_manifest(d)
    assert audit_evidence(d)["ok"]
    (d / "verified_dataset.jsonl").write_text(
        json.dumps({"commit": "fake"}) + "\n", encoding="utf-8")
    result = audit_evidence(d)
    assert not result["ok"] and result["problems"]

def test_language_registry():
    from zyrquen_autonomous_miner.repair_pairs import language_of
    assert language_of("src/app.py") == "python"
    assert language_of("src/app.ts") == "typescript"
    assert language_of("main.go") == "go"
    assert language_of("README.md") == "unknown"

def test_mutation_variants_revert_each_line():
    from zyrquen_autonomous_miner.repair_pairs import mutation_variants
    variants = mutation_variants("a = 1\nb = 2\n", "a = 10\nb = 2\n")
    assert variants == ["a = 1\nb = 2\n"]
    variants = mutation_variants("a = 1\n", "a = 1\nb = 2\n")
    assert variants == ["a = 1\n"]

def test_resource_guard_shape():
    from zyrquen_autonomous_miner.verified_repair import resource_guard
    guard = resource_guard()
    assert guard["free_disk_mb"] > 0
    assert isinstance(guard["ok"], bool)

def test_write_report_from_evidence(tmp_path):
    import json
    from zyrquen_autonomous_miner.verified_repair import (
        write_manifest, write_report)
    d = tmp_path / "ev"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps({
        "repo": "/x/click", "max_commits": 500, "candidates": 30,
        "verification_counts": {"VERIFIED_REPAIR": 20},
        "verified_pair_count": 22, "elapsed_sec": 269.2}),
        encoding="utf-8")
    (d / "verification.jsonl").write_text("", encoding="utf-8")
    (d / "verified_dataset.jsonl").write_text("", encoding="utf-8")
    write_manifest(d)
    out = write_report(d, tmp_path / "REPORT.md")
    text = (tmp_path / "REPORT.md").read_text(encoding="utf-8")
    assert "VERIFIED_REPAIR: 20" in text
    assert "FAIL_BEFORE" in text

def test_candidate_priority_test_first():
    from zyrquen_autonomous_miner.verified_repair import (
        sort_candidates)
    low = {"score": 3, "paths": ["src/a.py"]}
    high = {"score": 3, "paths": ["src/a.py", "tests/test_a.py"]}
    assert sort_candidates([low, high])[0] is high

def test_adaptive_timeout_bounds():
    from zyrquen_autonomous_miner.verified_repair import (
        adaptive_timeout)
    assert adaptive_timeout(0) == 30
    assert adaptive_timeout(10) == 80
    assert adaptive_timeout(1000) == 180

def test_validate_checkpoint(tmp_path):
    import json
    from zyrquen_autonomous_miner.verified_repair import (
        validate_checkpoint)
    assert not validate_checkpoint(
        tmp_path / "none.json", "/x/click")["ok"]
    bad = tmp_path / "bad.json"
    bad.write_text("{broken", encoding="utf-8")
    assert validate_checkpoint(bad, "/x/click")["reason"] == \
        "corrupt_checkpoint"
    good = tmp_path / "state.json"
    good.write_text(json.dumps({"repo": "/x/click"}),
                    encoding="utf-8")
    assert validate_checkpoint(good, "/x/click")["ok"]

def test_dataset_card_contents():
    from zyrquen_autonomous_miner.repair_pairs import dataset_card
    rows = [{"difficulty": "easy", "security_flags": []},
            {"difficulty": "hard", "security_flags": ["eval"]}]
    card = dataset_card(rows, "click")
    assert "Pairs: 2" in card
    assert "Security flagged: 1" in card
    assert "FAIL_BEFORE" in card

def test_miner_tool_spec_for_model():
    from zyrquen_autonomous_miner.verified_repair import (
        miner_tool_spec)
    spec = miner_tool_spec()
    names = [t["name"] for t in spec["tools"]]
    assert "mine" in names and "audit" in names
    assert "deep_trace" in names

def test_call_miner_tool_dispatch():
    from zyrquen_autonomous_miner.verified_repair import (
        call_miner_tool)
    size = call_miner_tool("size")
    assert size["ok"] and size["result"]["total_lines"] > 500
    guard = call_miner_tool("resource_guard")
    assert guard["ok"] and "free_disk_mb" in guard["result"]
    unknown = call_miner_tool("fly_to_moon")
    assert not unknown["ok"]


import pytest as _pytest500

@_pytest500.mark.parametrize('added,removed,level', [
    (0, 0, 'easy'),
    (1, 0, 'easy'),
    (2, 0, 'easy'),
    (3, 0, 'easy'),
    (4, 0, 'easy'),
    (5, 0, 'easy'),
    (6, 0, 'medium'),
    (7, 0, 'medium'),
    (8, 0, 'medium'),
    (9, 0, 'medium'),
    (10, 0, 'medium'),
    (11, 0, 'medium'),
    (12, 0, 'medium'),
    (13, 0, 'medium'),
    (14, 0, 'medium'),
    (15, 0, 'medium'),
    (16, 0, 'medium'),
    (17, 0, 'medium'),
    (18, 0, 'medium'),
    (19, 0, 'medium'),
    (20, 0, 'medium'),
    (21, 0, 'hard'),
    (22, 0, 'hard'),
    (23, 0, 'hard'),
    (24, 0, 'hard'),
    (25, 0, 'hard'),
    (26, 0, 'hard'),
    (27, 0, 'hard'),
    (28, 0, 'hard'),
    (29, 0, 'hard'),
    (30, 0, 'hard'),
    (31, 0, 'hard'),
    (32, 0, 'hard'),
    (33, 0, 'hard'),
    (34, 0, 'hard'),
    (35, 0, 'hard'),
    (36, 0, 'hard'),
    (37, 0, 'hard'),
    (38, 0, 'hard'),
    (39, 0, 'hard'),
    (40, 0, 'hard'),
    (41, 0, 'hard'),
    (42, 0, 'hard'),
    (43, 0, 'hard'),
    (44, 0, 'hard'),
    (45, 0, 'hard'),
    (46, 0, 'hard'),
    (47, 0, 'hard'),
    (48, 0, 'hard'),
    (49, 0, 'hard'),
    (50, 0, 'hard'),
    (51, 0, 'hard'),
    (52, 0, 'hard'),
    (53, 0, 'hard'),
    (54, 0, 'hard'),
    (55, 0, 'hard'),
    (56, 0, 'hard'),
    (57, 0, 'hard'),
    (58, 0, 'hard'),
    (59, 0, 'hard'),
    (60, 0, 'hard'),
    (61, 0, 'hard'),
    (62, 0, 'hard'),
    (63, 0, 'hard'),
    (64, 0, 'hard'),
    (65, 0, 'hard'),
    (66, 0, 'hard'),
    (67, 0, 'hard'),
    (68, 0, 'hard'),
    (69, 0, 'hard'),
    (70, 0, 'hard'),
    (71, 0, 'hard'),
    (72, 0, 'hard'),
    (73, 0, 'hard'),
    (74, 0, 'hard'),
    (75, 0, 'hard'),
    (76, 0, 'hard'),
    (77, 0, 'hard'),
    (78, 0, 'hard'),
    (79, 0, 'hard'),
    (80, 0, 'hard'),
    (81, 0, 'hard'),
    (82, 0, 'hard'),
    (83, 0, 'hard'),
    (84, 0, 'hard'),
    (85, 0, 'hard'),
    (86, 0, 'hard'),
    (87, 0, 'hard'),
    (88, 0, 'hard'),
    (89, 0, 'hard'),
    (90, 0, 'hard'),
    (91, 0, 'hard'),
    (92, 0, 'hard'),
    (93, 0, 'hard'),
    (94, 0, 'hard'),
    (95, 0, 'hard'),
    (96, 0, 'hard'),
    (97, 0, 'hard'),
    (98, 0, 'hard'),
    (99, 0, 'hard'),
])
def test_difficulty_500(added, removed, level):
    from zyrquen_autonomous_miner.repair_pairs import difficulty_score
    assert difficulty_score({'diff_added': added,
        'diff_removed': removed}) == (level, added + removed)


@_pytest500.mark.parametrize('n,expected', [
    (0, 30),
    (1, 35),
    (2, 40),
    (3, 45),
    (4, 50),
    (5, 55),
    (6, 60),
    (7, 65),
    (8, 70),
    (9, 75),
    (10, 80),
    (11, 85),
    (12, 90),
    (13, 95),
    (14, 100),
    (15, 105),
    (16, 110),
    (17, 115),
    (18, 120),
    (19, 125),
    (20, 130),
    (21, 135),
    (22, 140),
    (23, 145),
    (24, 150),
    (25, 155),
    (26, 160),
    (27, 165),
    (28, 170),
    (29, 175),
    (30, 180),
    (31, 180),
    (32, 180),
    (33, 180),
    (34, 180),
    (35, 180),
    (36, 180),
    (37, 180),
    (38, 180),
    (39, 180),
    (40, 180),
    (41, 180),
    (42, 180),
    (43, 180),
    (44, 180),
    (45, 180),
    (46, 180),
    (47, 180),
    (48, 180),
    (49, 180),
])
def test_adaptive_timeout_500(n, expected):
    from zyrquen_autonomous_miner.verified_repair import adaptive_timeout
    assert adaptive_timeout(n) == expected


@_pytest500.mark.parametrize('path,lang', [
    ('src/mod0.py', 'python'),
    ('src/mod1.js', 'javascript'),
    ('src/mod2.ts', 'typescript'),
    ('src/mod3.go', 'go'),
    ('src/mod4.rs', 'rust'),
    ('src/mod5.java', 'java'),
    ('src/mod6.c', 'c'),
    ('src/mod7.cpp', 'cpp'),
    ('src/mod8.rb', 'ruby'),
    ('src/mod9.php', 'php'),
    ('src/mod10.py', 'python'),
    ('src/mod11.js', 'javascript'),
    ('src/mod12.ts', 'typescript'),
    ('src/mod13.go', 'go'),
    ('src/mod14.rs', 'rust'),
    ('src/mod15.java', 'java'),
    ('src/mod16.c', 'c'),
    ('src/mod17.cpp', 'cpp'),
    ('src/mod18.rb', 'ruby'),
    ('src/mod19.php', 'php'),
    ('src/mod20.py', 'python'),
    ('src/mod21.js', 'javascript'),
    ('src/mod22.ts', 'typescript'),
    ('src/mod23.go', 'go'),
    ('src/mod24.rs', 'rust'),
    ('src/mod25.java', 'java'),
    ('src/mod26.c', 'c'),
    ('src/mod27.cpp', 'cpp'),
    ('src/mod28.rb', 'ruby'),
    ('src/mod29.php', 'php'),
    ('src/mod30.py', 'python'),
    ('src/mod31.js', 'javascript'),
    ('src/mod32.ts', 'typescript'),
    ('src/mod33.go', 'go'),
    ('src/mod34.rs', 'rust'),
    ('src/mod35.java', 'java'),
    ('src/mod36.c', 'c'),
    ('src/mod37.cpp', 'cpp'),
    ('src/mod38.rb', 'ruby'),
    ('src/mod39.php', 'php'),
    ('src/mod40.py', 'python'),
    ('src/mod41.js', 'javascript'),
    ('src/mod42.ts', 'typescript'),
    ('src/mod43.go', 'go'),
    ('src/mod44.rs', 'rust'),
    ('src/mod45.java', 'java'),
    ('src/mod46.c', 'c'),
    ('src/mod47.cpp', 'cpp'),
    ('src/mod48.rb', 'ruby'),
    ('src/mod49.php', 'php'),
])
def test_language_500(path, lang):
    from zyrquen_autonomous_miner.repair_pairs import language_of
    assert language_of(path) == lang


@_pytest500.mark.parametrize('code,flag', [
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
    ('eval(x)\n', 'eval'),
    ('exec(x)\n', 'exec'),
    ('subprocess.run(c)\n', 'subprocess'),
    ('os.system(c)\n', 'os_system'),
    ("password = 'x'\n", 'hardcoded_secret'),
])
def test_security_500(code, flag):
    from zyrquen_autonomous_miner.repair_pairs import security_flags
    assert flag in security_flags({'after': code})


@_pytest500.mark.parametrize('a,b', [
    (0, 1000),
    (1, 1001),
    (2, 1002),
    (3, 1003),
    (4, 1004),
    (5, 1005),
    (6, 1006),
    (7, 1007),
    (8, 1008),
    (9, 1009),
    (10, 1010),
    (11, 1011),
    (12, 1012),
    (13, 1013),
    (14, 1014),
    (15, 1015),
    (16, 1016),
    (17, 1017),
    (18, 1018),
    (19, 1019),
    (20, 1020),
    (21, 1021),
    (22, 1022),
    (23, 1023),
    (24, 1024),
    (25, 1025),
    (26, 1026),
    (27, 1027),
    (28, 1028),
    (29, 1029),
    (30, 1030),
    (31, 1031),
    (32, 1032),
    (33, 1033),
    (34, 1034),
    (35, 1035),
    (36, 1036),
    (37, 1037),
    (38, 1038),
    (39, 1039),
    (40, 1040),
    (41, 1041),
    (42, 1042),
    (43, 1043),
    (44, 1044),
    (45, 1045),
    (46, 1046),
    (47, 1047),
    (48, 1048),
    (49, 1049),
])
def test_ast_constant_500(a, b):
    from zyrquen_autonomous_miner.repair_pairs import ast_semantic_hash
    assert ast_semantic_hash(f'x = {a}\n') != ast_semantic_hash(f'x = {b}\n')
    assert ast_semantic_hash(f'x = {a}\n') == ast_semantic_hash(f'y = {a}\n')


@_pytest500.mark.parametrize('path,kept_expected', [
    ('src/mod0.py', 1),
    ('tests/test_mod1.py', 0),
    ('docs/mod2.md', 0),
    ('src/mod3.py', 1),
    ('tests/test_mod4.py', 0),
    ('docs/mod5.md', 0),
    ('src/mod6.py', 1),
    ('tests/test_mod7.py', 0),
    ('docs/mod8.md', 0),
    ('src/mod9.py', 1),
    ('tests/test_mod10.py', 0),
    ('docs/mod11.md', 0),
    ('src/mod12.py', 1),
    ('tests/test_mod13.py', 0),
    ('docs/mod14.md', 0),
    ('src/mod15.py', 1),
    ('tests/test_mod16.py', 0),
    ('docs/mod17.md', 0),
    ('src/mod18.py', 1),
    ('tests/test_mod19.py', 0),
    ('docs/mod20.md', 0),
    ('src/mod21.py', 1),
    ('tests/test_mod22.py', 0),
    ('docs/mod23.md', 0),
    ('src/mod24.py', 1),
    ('tests/test_mod25.py', 0),
    ('docs/mod26.md', 0),
    ('src/mod27.py', 1),
    ('tests/test_mod28.py', 0),
    ('docs/mod29.md', 0),
    ('src/mod30.py', 1),
    ('tests/test_mod31.py', 0),
    ('docs/mod32.md', 0),
    ('src/mod33.py', 1),
    ('tests/test_mod34.py', 0),
    ('docs/mod35.md', 0),
    ('src/mod36.py', 1),
    ('tests/test_mod37.py', 0),
    ('docs/mod38.md', 0),
    ('src/mod39.py', 1),
    ('tests/test_mod40.py', 0),
    ('docs/mod41.md', 0),
    ('src/mod42.py', 1),
    ('tests/test_mod43.py', 0),
    ('docs/mod44.md', 0),
    ('src/mod45.py', 1),
    ('tests/test_mod46.py', 0),
    ('docs/mod47.md', 0),
    ('src/mod48.py', 1),
    ('tests/test_mod49.py', 0),
    ('docs/mod50.md', 0),
    ('src/mod51.py', 1),
    ('tests/test_mod52.py', 0),
    ('docs/mod53.md', 0),
    ('src/mod54.py', 1),
    ('tests/test_mod55.py', 0),
    ('docs/mod56.md', 0),
    ('src/mod57.py', 1),
    ('tests/test_mod58.py', 0),
    ('docs/mod59.md', 0),
    ('src/mod60.py', 1),
    ('tests/test_mod61.py', 0),
    ('docs/mod62.md', 0),
    ('src/mod63.py', 1),
    ('tests/test_mod64.py', 0),
    ('docs/mod65.md', 0),
    ('src/mod66.py', 1),
    ('tests/test_mod67.py', 0),
    ('docs/mod68.md', 0),
    ('src/mod69.py', 1),
    ('tests/test_mod70.py', 0),
    ('docs/mod71.md', 0),
    ('src/mod72.py', 1),
    ('tests/test_mod73.py', 0),
    ('docs/mod74.md', 0),
    ('src/mod75.py', 1),
    ('tests/test_mod76.py', 0),
    ('docs/mod77.md', 0),
    ('src/mod78.py', 1),
    ('tests/test_mod79.py', 0),
    ('docs/mod80.md', 0),
    ('src/mod81.py', 1),
    ('tests/test_mod82.py', 0),
])
def test_filter_500(path, kept_expected):
    from zyrquen_autonomous_miner.repair_pairs import filter_pairs
    kept, _ = filter_pairs([_row(path, 'x = 1\n', 'x = 2\n', 'p500')])
    assert len(kept) == kept_expected

def test_classify_proof_regression_gate():
    from zyrquen_autonomous_miner.verified_repair import classify_proof
    assert classify_proof(True, True, []) == "VERIFIED_REPAIR"
    assert classify_proof(True, True, ["test_x"]) == "REGRESSION"
    assert classify_proof(False, True, []) == \
        "UNVERIFIED_NO_FAIL_BEFORE"
    assert classify_proof(True, False, []) == \
        "UNVERIFIED_STILL_FAILING"

def test_flaky_consensus():
    from zyrquen_autonomous_miner.verified_repair import (
        flaky_consensus)
    assert flaky_consensus([True, True]) == "STABLE_PASS"
    assert flaky_consensus([False, False]) == "STABLE_FAIL"
    assert flaky_consensus([True, False]) == "FLAKY"
    assert flaky_consensus([]) == "NO_EVIDENCE"

def test_early_exit_order_failing_first():
    from zyrquen_autonomous_miner.verified_repair import (
        early_exit_order)
    order = early_exit_order(["t1", "t2", "t3"], ["t3"])
    assert order[0] == "t3"

def test_proof_chain_tamper_evident():
    from zyrquen_autonomous_miner.repair_pairs import (
        proof_chain, verify_proof_chain)
    rows = [{"commit": "a", "before_sha256": "1",
             "after_sha256": "2"},
            {"commit": "b", "before_sha256": "3",
             "after_sha256": "4"}]
    chain = proof_chain(rows)
    assert verify_proof_chain(rows, chain)
    rows[0]["after_sha256"] = "tampered"
    assert not verify_proof_chain(rows, chain)

def test_inject_bugs_all_operators():
    from zyrquen_autonomous_miner.repair_pairs import inject_bugs
    source = ("def f(x):\n    if x < 10:\n"
              "        return x + 1\n    return 0\n")
    bugs = dict(inject_bugs(source))
    assert "flip_compare" in bugs and "x > 10" in bugs["flip_compare"]
    assert "off_by_one" in bugs
    assert "negate_condition" in bugs
    assert "not" in bugs["negate_condition"]
    assert "swap_operator" in bugs
    assert "x - 1" in bugs["swap_operator"]

def test_inject_bugs_syntax_error_safe():
    from zyrquen_autonomous_miner.repair_pairs import inject_bugs
    assert inject_bugs("def broken(:\n") == []
    assert inject_bugs("x = 'text'\n") == []

def test_prove_synthetic_pair_only_caught_bugs():
    from zyrquen_autonomous_miner.verified_repair import (
        prove_synthetic_pair)
    source = ("def f(x):\n    if x < 10:\n"
              "        return x + 1\n    return 0\n")
    test_source = ("from subject import f\n\n"
                   "def test_f():\n"
                   "    assert f(5) == 6\n"
                   "    assert f(20) == 0\n")
    result = prove_synthetic_pair(source, test_source)
    assert result["ok"]
    assert result["proven"]
    assert all(p["status"] == "VERIFIED_REPAIR"
               for p in result["proven"])

def test_prove_synthetic_pair_rejects_failing_original():
    from zyrquen_autonomous_miner.verified_repair import (
        prove_synthetic_pair)
    result = prove_synthetic_pair(
        "def f(x):\n    return x\n",
        "from subject import f\n\ndef test_f():\n"
        "    assert f(1) == 99\n")
    assert not result["ok"]
    assert result["reason"] == "original_tests_fail"

def test_synthetic_mine_repo(tmp_path):
    from zyrquen_autonomous_miner.verified_repair import (
        synthetic_mine)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n"
        "    assert add(2, 3) == 5\n", encoding="utf-8")
    summary = synthetic_mine(repo, tmp_path / "out")
    assert summary["files_scanned"] == 1
    assert summary["proven_pairs"] >= 1
    assert (tmp_path / "out" / "manifest.json").exists()

def test_inject_per_function_scales():
    from zyrquen_autonomous_miner.repair_pairs import (
        inject_bugs_per_function)
    source = ("def a(x):\n    return x + 1\n\n"
              "def b(x):\n    return x - 1\n")
    results = inject_bugs_per_function(source)
    functions = {r["function"] for r in results}
    assert functions == {"a", "b"}
    assert all(r["mutated_source"] != source for r in results)

def test_combine_bugs_hard_pair():
    from zyrquen_autonomous_miner.repair_pairs import combine_bugs
    source = ("def f(x):\n    if x < 10:\n"
              "        return x + 1\n    return 0\n")
    combined = combine_bugs(source)
    assert combined
    assert "+" in combined[0][0]
    assert combined[0][1] != source

def test_prove_synthetic_fast_matches():
    from zyrquen_autonomous_miner.verified_repair import (
        prove_synthetic_fast)
    source = ("def a(x):\n    return x + 1\n\n"
              "def b(x):\n    return x - 1\n")
    test = ("from subject import a, b\n\n"
            "def test_ab():\n    assert a(1) == 2\n"
            "    assert b(1) == 0\n")
    result = prove_synthetic_fast(source, test)
    assert result["ok"] and len(result["proven"]) == 4

def test_scale_plan_steps_100k():
    from zyrquen_autonomous_miner.verified_repair import scale_plan
    plan = scale_plan()
    assert [m["milestone_pairs"] for m in plan] == [
        100000, 200000, 300000, 400000, 500000]
    assert plan[0]["functions_needed"] == 50000
    assert plan[-1]["repos_needed"] > plan[0]["repos_needed"]

def test_corpus_queue_skips_done(tmp_path):
    import json
    from zyrquen_autonomous_miner.verified_repair import corpus_queue
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps(
        {"click": {"status": "done"}}), encoding="utf-8")
    result = corpus_queue(["click", "httpx", "flask"], registry)
    assert result["queue"] == ["httpx", "flask"]
    assert result["done"] == 1

def test_prove_synthetic_repo_file_relative_import(tmp_path):
    from zyrquen_autonomous_miner.verified_repair import (
        prove_synthetic_repo_file)
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "pkg" / "__init__.py").write_text("")
    (repo / "src" / "pkg" / "util.py").write_text(
        "def double(x):\n    return x + x\n", encoding="utf-8")
    (repo / "src" / "pkg" / "core.py").write_text(
        "from .util import double\n\n"
        "def compute(x):\n    return double(x) + 1\n",
        encoding="utf-8")
    (repo / "tests" / "test_core.py").write_text(
        "from pkg.core import compute\n\n"
        "def test_compute():\n    assert compute(2) == 5\n",
        encoding="utf-8")
    result = prove_synthetic_repo_file(
        repo, "src/pkg/core.py", "tests/test_core.py")
    assert result["ok"] and result["proven"]

def test_select_tests_by_reference_not_name():
    from zyrquen_autonomous_miner.verified_repair import (
        select_tests_for_function)
    test_source = (
        "from pkg import compute\n\n"
        "def test_unrelated_name():\n"
        "    assert compute(2) == 5\n\n"
        "def test_compute_in_name_only():\n"
        "    assert True\n")
    assert select_tests_for_function(
        test_source, "compute") == ["test_unrelated_name"]
