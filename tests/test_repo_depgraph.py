import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python_core"))
import pytest
from repo_depgraph import build_dependency_graph, order_candidates_by_depgraph, group_candidates_by_component, combine_candidates, detect_conflicting_edits, analyze_circular_imports

def write(tmp, rel, text):
    p = Path(tmp)/rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p

def test_normal_import_dependencies(tmp_path):
    write(tmp_path, "a.py", "import b\n")
    write(tmp_path, "b.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    assert g["ok"] and g["complete"]
    assert g["edges"]["a.py"] == ["b.py"]
    assert g["edges"]["b.py"] == []

def test_relative_imports(tmp_path):
    write(tmp_path, "pkg/__init__.py", "")
    write(tmp_path, "pkg/a.py", "from . import b\n")
    write(tmp_path, "pkg/b.py", "from .c import foo\n")
    write(tmp_path, "pkg/c.py", "foo=1\n")
    g = build_dependency_graph(tmp_path)
    assert "pkg/b.py" in g["edges"]["pkg/a.py"]
    assert "pkg/c.py" in g["edges"]["pkg/b.py"]

def test_acyclic_topological_order(tmp_path):
    write(tmp_path, "a.py", "import b\n")
    write(tmp_path, "b.py", "import c\n")
    write(tmp_path, "c.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    order = g["topological_order"]
    assert order.index("c.py") < order.index("b.py") < order.index("a.py")
    assert g["cycles"] == []

def test_two_file_circular_import(tmp_path):
    write(tmp_path, "a.py", "import b\n")
    write(tmp_path, "b.py", "import a\n")
    g = build_dependency_graph(tmp_path)
    assert g["cycles"] == [["a.py", "b.py"]]
    diag = analyze_circular_imports(g)
    assert diag["has_cycle"] and diag["blocks_workflow"] is False
    # No evidence -> not related
    assert diag["cycles"][0]["related_to_failure"] is False

def test_multiple_independent_cycles(tmp_path):
    write(tmp_path, "a.py", "import b\n"); write(tmp_path, "b.py", "import a\n")
    write(tmp_path, "c.py", "import d\n"); write(tmp_path, "d.py", "import c\n")
    write(tmp_path, "e.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    assert sorted(g["cycles"]) == [["a.py","b.py"],["c.py","d.py"]]

def test_unresolved_imports(tmp_path):
    write(tmp_path, "a.py", "import does_not_exist_xyz\nimport os\n")
    g = build_dependency_graph(tmp_path)
    names = [u["import"] for u in g["unresolved_imports"]]
    assert "does_not_exist_xyz" in names
    # stdlib os should be unresolved (not in repo) - explicitly reported, not silently claimed complete? complete stays True only if no parse errors; unresolved is reported separately
    assert any(u["import"]=="os" for u in g["unresolved_imports"])

def test_scope_confinement(tmp_path):
    write(tmp_path, "sub/a.py", "from . import b\n")
    write(tmp_path, "sub/b.py", "x=1\n")
    write(tmp_path, "outside.py", "x=1\n")
    g = build_dependency_graph(tmp_path, scope_rel="sub")
    assert "sub/a.py" in g["nodes"]
    assert "outside.py" not in g["nodes"]
    # import of outside from sub should not resolve outside scope - in this case b is inside, so ok
    assert g["edges"]["sub/a.py"] == ["sub/b.py"]

def test_scan_limit_reporting(tmp_path):
    for i in range(5):
        write(tmp_path, f"m{i}.py", "x=1\n")
    g = build_dependency_graph(tmp_path, max_files=2)
    assert g["truncated"] is True
    assert g["complete"] is False
    assert len(g["truncated_files"]) == 3

def test_multifile_candidate_grouping(tmp_path):
    write(tmp_path, "a.py", "import b\n"); write(tmp_path, "b.py", "import a\n")
    write(tmp_path, "c.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    cands = [{"origin":"c1","edits":{"a.py":"x=1\n"}},{"origin":"c2","edits":{"b.py":"y=2\n"}},{"origin":"c3","edits":{"c.py":"z=3\n"}}]
    grouped = group_candidates_by_component(cands, g)
    # a and b in same SCC should be grouped
    scc_groups = [gr for gr in grouped["groups"] if gr["scc"] is not None]
    assert any(set(gr["candidate_indices"])=={0,1} for gr in scc_groups)
    combined = combine_candidates(cands[:2])
    assert combined["combined_edits"] == {"a.py":"x=1\n","b.py":"y=2\n"}
    assert combined["provenance"][0]["origin"]=="c1"

def test_conflicting_edits(tmp_path):
    cands = [{"origin":"c1","edits":{"a.py":"x=1\n"}},{"origin":"c2","edits":{"a.py":"x=2\n"}}]
    conflicts = detect_conflicting_edits(cands)
    assert len(conflicts)==1 and conflicts[0]["is_real_conflict"] is True
    combined = combine_candidates(cands)
    assert combined["has_conflict"] is True
    # Never silently overwrite: conflicting path excluded
    assert "a.py" not in combined["combined_edits"]
    # Identical values are not a real conflict
    cands2 = [{"origin":"c1","edits":{"a.py":"x=1\n"}},{"origin":"c2","edits":{"a.py":"x=1\n"}}]
    assert detect_conflicting_edits(cands2)[0]["is_real_conflict"] is False

def test_deterministic_output(tmp_path):
    write(tmp_path, "a.py", "import b\nimport c\n"); write(tmp_path, "b.py", "x=1\n"); write(tmp_path, "c.py", "import b\n")
    g1 = build_dependency_graph(tmp_path)
    g2 = build_dependency_graph(tmp_path)
    assert g1 == g2
    assert g1["nodes"] == sorted(g1["nodes"])
    for k,v in g1["edges"].items():
        assert v == sorted(v)

def test_circular_not_block_unrelated(tmp_path):
    write(tmp_path, "a.py", "import b\n"); write(tmp_path, "b.py", "import a\n")
    write(tmp_path, "c.py", "x=1\n")
    g = build_dependency_graph(tmp_path)
    diag = analyze_circular_imports(g, failure_text="Error in c.py: assert", reported_files=["c.py"])
    assert diag["cycles"][0]["related_to_failure"] is False
    assert diag["blocks_workflow"] is False
    # With evidence, related
    diag2 = analyze_circular_imports(g, failure_text="circular import a.py partially initialized", reported_files=["a.py"])
    assert diag2["cycles"][0]["related_to_failure"] is True
