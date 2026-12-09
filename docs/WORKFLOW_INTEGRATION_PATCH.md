ZYRQUEN - Dependency Graph Workflow Integration PATCH
File to edit ONLY: python_core/intelligence_workflow.py
DO NOT edit verify_and_refine_in_isolated_workspace(), rollback, AST, Tier-2 HMAC.

STEP 0 - Import (near line 67-72, alongside native_patch_generator imports):
from repo_depgraph import build_dependency_graph, prepare_candidates_for_verification

STEP A - submit_repo_repair_workflow(), just BEFORE verify_and_refine_in_isolated_workspace(iso_ws, candidates, ...)
Replace:
if candidates:
if clean_tests:
iso_refine = verify_and_refine_in_isolated_workspace(...)
With:
if candidates:
if clean_tests:
# DEPGRAPH INTEGRATION (Point A) - iso_ws is the isolated workspace
try:
_dg_graph = build_dependency_graph(iso_ws, scope_rel=scope_rel)
_dg_prep = prepare_candidates_for_verification(candidates, _dg_graph, scope_rel=scope_rel)
except Exception as _dg_e:
_dg_prep = prepare_candidates_for_verification(candidates, None, scope_rel=scope_rel)
_dg_graph = {"ok": False, "error": str(_dg_e), "complete": False}
_dg_evidence = {"graph_summary": _dg_prep.get("graph_summary"), "ordering": _dg_prep.get("ordered_indices"), "conflicts": _dg_prep.get("conflicts"), "cycles": _dg_prep.get("cycles"), "status": _dg_prep.get("status"), "provenance": _dg_prep.get("provenance")}
_dg_ordered = _dg_prep.get("ordered_candidates") or candidates
_dg_to_verify = list(_dg_ordered)
_dg_comp = _dg_prep.get("composite") or {}
if _dg_comp.get("combined") and _dg_comp.get("combined_edits"):
# Composite only with evidence + no conflict (helper guarantees). Prepend, verifier still decides.
_dg_to_verify = [{"origin": "depgraph_composite", "edits": _dg_comp["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp.get("provenance")}] + _dg_to_verify
iso_refine = verify_and_refine_in_isolated_workspace(iso_ws, _dg_to_verify, clean_tests, scope_rel=scope_rel, max_candidates=3)
# Attach _dg_evidence to the workflow evidence / iso_refine dict for audit (do not mutate verifier semantics):
# e.g. iso_refine["depgraph_evidence"] = _dg_evidence (if iso_refine is a dict you own here)
# And include _dg_evidence in the final workflow return evidence list.
# FALLBACK: if graph failed, _dg_ordered == candidates, behaviour identical to before.

STEP B - submit_intelligence_command(), auto-repair branch, just BEFORE verify_and_refine_in_isolated_workspace(REPO_ROOT, candidates, ...)
Same pattern, but graph source is the real analysis workspace (REPO_ROOT is READ-ONLY source for the helper; verifier itself copies it):
try:
_dg_graph_b = build_dependency_graph(REPO_ROOT, scope_rel=target_rel)
_dg_prep_b = prepare_candidates_for_verification(candidates, _dg_graph_b, scope_rel=target_rel)
except Exception as _dg_e:
_dg_prep_b = prepare_candidates_for_verification(candidates, None, scope_rel=target_rel)
_dg_graph_b = {"ok": False, "error": str(_dg_e), "complete": False}
_dg_evidence_b = {... same shape as A ...}
_dg_ordered_b = _dg_prep_b.get("ordered_candidates") or candidates
_dg_to_verify_b = list(_dg_ordered_b)
_dg_comp_b = _dg_prep_b.get("composite") or {}
if _dg_comp_b.get("combined") and _dg_comp_b.get("combined_edits"):
_dg_to_verify_b = [{"origin": "depgraph_composite", "edits": _dg_comp_b["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp_b.get("provenance")}] + _dg_to_verify_b
auto_isolated_verification = verify_and_refine_in_isolated_workspace(REPO_ROOT, _dg_to_verify_b, clean_verify_tests, scope_rel=target_rel, max_candidates=3)
# Attach _dg_evidence_b to evidence the same way as A.

SAFETY NOTES:

build_dependency_graph is READ-ONLY (AST only).
prepare_* never writes files, never verifies, never approves.
verify_and_refine... is unchanged, still does AST + subprocess tests + backup/restore.
_resolve_scoped() still runs inside verifier for every edit.
Graph error / incomplete -> FALLBACK to original candidates, no fake PASS/BLOCKED.
Cycle -> diagnostic in evidence only, never blocks unrelated repair.
