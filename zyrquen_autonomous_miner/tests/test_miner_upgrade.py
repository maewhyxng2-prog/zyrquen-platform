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
