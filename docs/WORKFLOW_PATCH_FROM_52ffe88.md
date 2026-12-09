ZYRQUEN - Workflow Integration Patch from HEAD 52ffe88
Edit ONLY: python_core/intelligence_workflow.py
DO NOT edit verify_and_refine, rollback, AST, Tier-2 HMAC.

--- EDIT 1: IMPORT ---
Find (near native_patch_generator import):
from native_patch_generator import (
_copy_repo_to_isolated_temp,
generate_and_rank_repo_patches,
verify_and_refine_in_isolated_workspace,
)
Add AFTER that block:
from repo_depgraph import build_dependency_graph, prepare_candidates_for_verification

--- EDIT 2: POINT A - submit_repo_repair_workflow() ---
Find EXACT block:
if candidates:
if clean_tests:
iso_refine = verify_and_refine_in_isolated_workspace(
iso_ws,
candidates,
clean_tests,
scope_rel=scope_rel,
max_candidates=3,
)
Replace with:
if candidates:
if clean_tests:
# DEPGRAPH Point A - graph from iso_ws (isolated), scope_rel unchanged
try:
_dg_graph_a = build_dependency_graph(iso_ws, scope_rel=scope_rel)
_dg_prep_a = prepare_candidates_for_verification(candidates, _dg_graph_a, scope_rel=scope_rel)
except Exception as _dg_e_a:
_dg_graph_a = {"ok": False, "error": str(_dg_e_a), "complete": False}
_dg_prep_a = prepare_candidates_for_verification(candidates, None, scope_rel=scope_rel)
_dg_evidence_a = {"graph_summary": _dg_prep_a.get("graph_summary"), "ordering": _dg_prep_a.get("ordered_indices"), "conflicts": _dg_prep_a.get("conflicts"), "cycles": _dg_prep_a.get("cycles"), "status": _dg_prep_a.get("status"), "provenance": _dg_prep_a.get("provenance")}
_dg_ordered_a = _dg_prep_a.get("ordered_candidates") or candidates
_dg_to_verify_a = list(_dg_ordered_a)
_dg_comp_a = _dg_prep_a.get("composite") or {}
if _dg_comp_a.get("combined") and _dg_comp_a.get("combined_edits"):
_dg_to_verify_a = [{"origin": "depgraph_composite", "edits": _dg_comp_a["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp_a.get("provenance")}] + _dg_to_verify_a
iso_refine = verify_and_refine_in_isolated_workspace(
iso_ws,
_dg_to_verify_a,
clean_tests,
scope_rel=scope_rel,
max_candidates=3,
)
if isinstance(iso_refine, dict):
iso_refine["depgraph_evidence"] = _dg_evidence_a

--- EDIT 3: POINT B - submit_intelligence_command() ---
Find EXACT block:
if candidates:
auto_isolated_verification = verify_and_refine_in_isolated_workspace(
REPO_ROOT,
candidates,
clean_verify_tests,
scope_rel=target_rel,
max_candidates=3,
)
Replace with:
if candidates:
# DEPGRAPH Point B - graph from REPO_ROOT as READ-ONLY source, target_rel unchanged
try:
_dg_graph_b = build_dependency_graph(REPO_ROOT, scope_rel=target_rel)
_dg_prep_b = prepare_candidates_for_verification(candidates, _dg_graph_b, scope_rel=target_rel)
except Exception as _dg_e_b:
_dg_graph_b = {"ok": False, "error": str(_dg_e_b), "complete": False}
_dg_prep_b = prepare_candidates_for_verification(candidates, None, scope_rel=target_rel)
_dg_evidence_b = {"graph_summary": _dg_prep_b.get("graph_summary"), "ordering": _dg_prep_b.get("ordered_indices"), "conflicts": _dg_prep_b.get("conflicts"), "cycles": _dg_prep_b.get("cycles"), "status": _dg_prep_b.get("status"), "provenance": _dg_prep_b.get("provenance")}
_dg_ordered_b = _dg_prep_b.get("ordered_candidates") or candidates
_dg_to_verify_b = list(_dg_ordered_b)
_dg_comp_b = _dg_prep_b.get("composite") or {}
if _dg_comp_b.get("combined") and _dg_comp_b.get("combined_edits"):
_dg_to_verify_b = [{"origin": "depgraph_composite", "edits": _dg_comp_b["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp_b.get("provenance")}] + _dg_to_verify_b
auto_isolated_verification = verify_and_refine_in_isolated_workspace(
REPO_ROOT,
_dg_to_verify_b,
clean_verify_tests,
scope_rel=target_rel,
max_candidates=3,
)
if isinstance(auto_isolated_verification, dict):
auto_isolated_verification["depgraph_evidence"] = _dg_evidence_b

NOTES:

Verifier unchanged, still AST + subprocess + backup/restore.
_resolve_scoped still runs inside verifier.
Graph error -> fallback to original candidates via prepare(..., None).
Cycle -> diagnostic in evidence only.
Evidence stored in iso_refine / auto_isolated_verification dicts.
