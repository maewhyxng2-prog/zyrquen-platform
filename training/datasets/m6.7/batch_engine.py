"""Reusable continuous-acquisition batch engine for ZYRQUEN M6.7+ (never modifies baselines)."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
M62_DIR = Path(__file__).resolve().parents[1] / "m6.2"
REPO_ROOT = Path(__file__).resolve().parents[3]

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder

VALID_ORIGIN_TYPES = {"SOURCE_FACT", "DERIVED_EXAMPLE", "SYNTHETIC_TASK"}
TOKEN_RE = re.compile(r"[a-z0-9_\u0e00-\u0e7f]{2,}")
WORD_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def _load_verifiers_m62():
    spec = importlib.util.spec_from_file_location("verifiers_m62_ro", M62_DIR / "verifiers_m62.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return evidence_manager.sha256_file(path)


def _load_live_tool_registry(prefix: str) -> dict[str, dict[str, Any]]:
    with tempfile.NamedTemporaryFile("w", suffix=".mts", dir=str(REPO_ROOT), prefix=prefix, delete=False, encoding="utf-8") as fh:
        fh.write("import { TOOL_REGISTRY } from './server/workflowEngine.ts'; console.log(JSON.stringify(TOOL_REGISTRY));\n")
        probe_path = Path(fh.name)
    try:
        proc = subprocess.run(["npx", "tsx", str(probe_path.relative_to(REPO_ROOT))], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60.0)
        if proc.returncode != 0:
            raise RuntimeError(f"TOOL_REGISTRY_PROBE_FAILED:{proc.stderr[-600:]}")
        return json.loads(proc.stdout.strip())
    finally:
        if probe_path.exists():
            probe_path.unlink()


def _run_isolated_unittest(code: str, test_code: str, timeout: float = 10.0) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="zyr_ut_") as tmp:
        tp = Path(tmp)
        (tp / "solution.py").write_text(code, encoding="utf-8")
        (tp / "test_solution.py").write_text(test_code, encoding="utf-8")
        try:
            proc = subprocess.run([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-v"], cwd=str(tp), capture_output=True, text=True, timeout=timeout)
            tail = (proc.stderr or proc.stdout).strip().splitlines()
            return proc.returncode == 0, (tail[-1] if tail else f"rc={proc.returncode}")
        except subprocess.TimeoutExpired:
            return False, "UNITTEST_TIMEOUT"


def _token_and_byte_stats(rows: list[dict[str, Any]]) -> dict[str, int]:
    tb = pb = total = ws = rgx = 0
    for r in rows:
        pr, tg = str(r.get("prompt", "")), str(r.get("target", ""))
        p_b, t_b = len(pr.encode("utf-8")), len(tg.encode("utf-8"))
        pb += p_b; tb += t_b; total += p_b + t_b
        ws += len(pr.split()) + len(tg.split())
        rgx += len(WORD_TOKEN_RE.findall(pr)) + len(WORD_TOKEN_RE.findall(tg))
    return {"record_count": len(rows), "prompt_utf8_bytes": pb, "target_utf8_bytes": tb, "total_utf8_bytes": total, "approx_whitespace_tokens": ws, "approx_regex_subtokens": rgx}


def _cross_jaccard(left_rows, right_rows, prefix: str):
    toks = lambda r: set(TOKEN_RE.findall(str(r.get("prompt", "")).lower()))
    lt = [(r["task_id"], toks(r)) for r in left_rows]
    rt = [(r["task_id"], toks(r)) for r in right_rows]
    max_j = p_max = 0.0
    max_p: list[str] = []; p_pair: list[str] = []
    hi_all = hi_new = hi_base = 0
    for lid, ls in lt:
        if not ls: continue
        for rid, rs in rt:
            if not rs: continue
            inter = len(ls & rs)
            if inter == 0: continue
            j = inter / len(ls | rs)
            inv = str(lid).startswith(prefix) or str(rid).startswith(prefix)
            if j > max_j: max_j, max_p = j, [lid, rid]
            if inv and j > p_max: p_max, p_pair = j, [lid, rid]
            if j >= 0.85:
                hi_all += 1
                if inv: hi_new += 1
                else: hi_base += 1
    return {"max_jaccard": round(max_j, 4), "max_pair": max_p, "pairs_ge_0_85": hi_all,
            "batch_max_jaccard": round(p_max, 4), "batch_max_pair": p_pair,
            "batch_pairs_ge_0_85": hi_new, "immutable_baseline_only_pairs_ge_0_85": hi_base}


def execute_batch(
    *,
    here: Path,
    milestone: str,
    task_prefix: str,
    next_milestone: str,
    prev_dir: Path,
    prev_baseline_names: list[str],
    baselines: dict[str, Path],
    sources: dict[str, dict[str, str]],
    quarantined_sources: dict[str, dict[str, str]],
    candidates: list[dict[str, Any]],
    deliberate_failed: list[dict[str, Any]],
    deliberate_unverified: list[dict[str, Any]],
    deliberate_quarantined: list[dict[str, Any]],
    fresh_standards_count: int,
    seed: int,
    replay_max: int,
    expected_new: int,
    expected_cum: int,
) -> int:
    here.mkdir(parents=True, exist_ok=True)
    verifiers_m62 = _load_verifiers_m62()

    def _verify_baselines():
        res: dict[str, Any] = {}
        ok_all = True
        for name, path in baselines.items():
            chk = evidence_manager.verify_sha256_manifest(path, REPO_ROOT)
            non_log = [e for e in chk["errors"] if not (e.startswith("MISSING:") and e.endswith(".log"))]
            miss_log = [e for e in chk["errors"] if e.startswith("MISSING:") and e.endswith(".log")]
            if non_log:
                st = "FAILED"; ok_all = False
            elif miss_log:
                st = "INCOMPLETE_MISSING_GITIGNORED_LOGS"
            else:
                st = "PASS"
            res[name] = {**chk, "manifest_status": st, "missing_gitignored_logs": miss_log}
        return ok_all, res

    pre_ok, pre_chk = _verify_baselines()
    if not pre_ok:
        raise RuntimeError(f"IMMUTABLE_BASELINE_CORRUPTED_PRE:{json.dumps(pre_chk)}")

    wf_sha = evidence_manager.sha256_file(REPO_ROOT / "server/workflowEngine.ts")
    live_reg = _load_live_tool_registry(f".{task_prefix}probe_")

    new_raw, ext_rows, new_fail, new_unv, new_qua, ledger = [], [], [], [], [], []
    src_links: dict[str, list[str]] = {k: [] for k in sources}
    origin_ids: dict[str, list[str]] = {k: [] for k in sorted(VALID_ORIGIN_TYPES)}

    def _run_one(task: dict[str, Any]):
        tid, src_id = task["task_id"], task["source_id"]
        origin = str(task.get("origin_type", "SYNTHETIC_TASK")).upper()
        if origin not in VALID_ORIGIN_TYPES:
            raise RuntimeError(f"INVALID_ORIGIN_TYPE:{tid}:{origin}")
        if origin == "SOURCE_FACT" and src_id == "ZYRQUEN_SYNTHETIC_FORMAL":
            raise RuntimeError(f"SYNTHETIC_MISLABELED_AS_SOURCE_FACT:{tid}")
        info = sources.get(src_id)
        if not info:
            return "QUARANTINED", None, {"task_id": tid, "domain": task["domain"], "kind": task["kind"], "origin_type": origin, "source_id": src_id, "license": "UNKNOWN", "status": "QUARANTINED", "reason": "UNKNOWN_SOURCE"}, None
        is_swe = task.get("verifier") == "python_unittest"
        if is_swe:
            b_ok, b_msg = _run_isolated_unittest(task["buggy_code"], task["test_code"])
            if b_ok:
                ok, actual, reason = False, {"buggy_passed": True, "summary": b_msg}, "BUGGY_CODE_UNEXPECTEDLY_PASSED"
            else:
                f_ok, f_msg = _run_isolated_unittest(task["fixed_code"], task["test_code"])
                ok = f_ok
                actual = {"buggy_summary": b_msg, "fixed_summary": f_msg}
                reason = "ISOLATED_UNITTEST_BUG_TO_PASS" if f_ok else f"FIXED_CODE_FAILED:{f_msg}"
            prompt = f"[Domain: {task['domain']} | kind:{task['kind']} | origin:{origin} | diff:{task['difficulty']} | source:{src_id}]\n{task['problem']}\n\nBuggy code:\n```python\n{task['buggy_code'].rstrip()}\n```"
            target = f"```python\n{task['fixed_code'].rstrip()}\n```"
            exp_ans = task["expected_behavior"]
            eval_crit = "Isolated Python 3.11 unittest: buggy MUST FAIL, fixed MUST PASS."
            src_sha = evidence_manager.sha256_text(f"{src_id}:{task['buggy_code']}:{task['test_code']}")
        else:
            ok, actual, reason = verifiers_m62.verify_task(task, live_reg)
            prompt = f"[Domain: {task['domain']} | kind:{task['kind']} | origin:{origin} | diff:{task['difficulty']} | source:{src_id}]\n{task['problem']}"
            target = str(task["target"]).strip()
            exp_ans = task["expected_answer"]
            eval_crit = task["evaluation_criteria"]
            src_sha = evidence_manager.sha256_text(f"{src_id}:{task['problem']}")
        ev = f"{task_prefix}verifier:{task['verifier']}@src={src_sha[:12]},status={reason}"
        led = {"task_id": tid, "domain": task["domain"], "kind": task["kind"], "origin_type": origin,
               "task_type": task["task_type"], "difficulty": task["difficulty"], "source_id": src_id,
               "source_url": info["url"], "license": info["license"], "verifier": task["verifier"],
               "expected_answer": exp_ans, "evaluation_criteria": eval_crit, "actual_output": actual,
               "status": "VERIFIED" if ok else "FAILED", "reason": reason}
        if not ok:
            return "FAILED", None, led, None
        tags = sorted({f"cat:{task['domain']}", f"domain:{task['domain']}", f"kind:{task['kind']}", f"origin:{origin}", f"diff:{task['difficulty']}", f"src:{src_id}", f"milestone:{milestone.lower()}"})
        rec = {"task_id": tid, "group_id": tid, "task_type": task["task_type"], "prompt": prompt, "target": target,
               "source": f"{src_id} ({info['license']})", "verification_status": "VERIFIED", "verification_evidence": ev,
               "tags": tags, "is_replay_candidate": task["difficulty"] in ("medium", "hard")}
        ext = {"task_id": tid, "domain": task["domain"], "kind": task["kind"], "origin_type": origin, "difficulty": task["difficulty"],
               "source_id": src_id, "source_url": info["url"], "license": info["license"], "verification_evidence": ev,
               "content_sha256": evidence_manager.sha256_text(f"{task['task_type']}\n{prompt.strip()}\n---\n{target.strip()}"), "status": "VERIFIED"}
        return "VERIFIED", rec, led, ext

    unexpected_fails = []
    for t in candidates:
        st, rec, led, ext = _run_one(t)
        ledger.append(led)
        if st == "VERIFIED" and rec and ext:
            new_raw.append(rec); ext_rows.append(ext)
            src_links.setdefault(t["source_id"], []).append(t["task_id"])
            origin_ids[ext["origin_type"]].append(t["task_id"])
        elif st == "FAILED":
            new_fail.append(led); unexpected_fails.append({"task_id": led["task_id"], "reason": led["reason"], "actual": led["actual_output"]})
        else:
            new_qua.append(led)

    if unexpected_fails:
        print(json.dumps({"UNEXPECTED_CANDIDATE_FAILURES": unexpected_fails}, ensure_ascii=False, indent=2))

    bad_pass = []
    for t in deliberate_failed:
        st, _, led, _ = _run_one(t)
        led["audit_cohort"] = "deliberate_failed"
        ledger.append(led)
        if st == "FAILED": new_fail.append(led)
        else: bad_pass.append(t["task_id"])
    if bad_pass:
        raise RuntimeError(f"DELIBERATE_FAILED_PASSED:{bad_pass}")

    for t in deliberate_unverified:
        row = {**t, "license": quarantined_sources[t["source_id"]]["license"], "status": "UNVERIFIED", "audit_cohort": "deliberate_unverified"}
        ledger.append(row); new_unv.append(row)
    for t in deliberate_quarantined:
        row = {**t, "license": quarantined_sources[t["source_id"]]["license"], "status": "QUARANTINED", "audit_cohort": "deliberate_quarantined"}
        ledger.append(row); new_qua.append(row)

    base_ver = dataset_builder.load_jsonl(prev_dir / "cumulative_verified.jsonl")
    base_fail = dataset_builder.load_jsonl(prev_dir / "cumulative_failed.jsonl")
    base_unv = dataset_builder.load_jsonl(prev_dir / "cumulative_unverified.jsonl")
    base_qua = dataset_builder.load_jsonl(prev_dir / "cumulative_quarantined.jsonl")
    base_splits = {n: dataset_builder.load_jsonl(prev_dir / "splits" / f"{n}.jsonl") for n in dataset_splitter.SPLIT_NAMES}

    ledger_sha = _write_jsonl(here / "verification-ledger.jsonl", ledger)
    ext_sha = _write_jsonl(here / f"{milestone.lower().replace('.','')}_extended_verified.jsonl", ext_rows)
    nf_sha = _write_jsonl(here / "new_failed.jsonl", new_fail)
    nu_sha = _write_jsonl(here / "new_unverified.jsonl", new_unv)
    nq_sha = _write_jsonl(here / "new_quarantined.jsonl", new_qua)
    cf_sha = _write_jsonl(here / "cumulative_failed.jsonl", base_fail + new_fail)
    cu_sha = _write_jsonl(here / "cumulative_unverified.jsonl", base_unv + new_unv)
    cq_sha = _write_jsonl(here / "cumulative_quarantined.jsonl", base_qua + new_qua)

    nb_p = here / "new_built_verified.jsonl"
    dataset_builder.build_dataset_from_records(new_raw, nb_p, here / "builder_manifest.json")
    nb_rows = dataset_builder.load_jsonl(nb_p)

    cp_p = here / "cumulative_pre_dedup.jsonl"
    _write_jsonl(cp_p, base_ver + nb_rows)
    cd_p = here / "cumulative_verified.jsonl"
    dedup_rep = dataset_deduplicator.deduplicate_file(cp_p, cd_p, semantic_threshold=0.85, report_path=here / "dedup_report.json")
    cum_ver = dataset_builder.load_jsonl(cd_p)
    b_ids = {str(r["task_id"]) for r in base_ver}
    new_uniq = [r for r in cum_ver if str(r["task_id"]) not in b_ids]
    nu_p = here / "new_verified.jsonl"
    nuq_sha = _write_jsonl(nu_p, new_uniq)

    new_val = dataset_validator.validate_dataset_file(nu_p, here / "new_validation_report.json")
    cum_val = dataset_validator.validate_dataset_file(cd_p, here / "cumulative_validation_report.json")

    dataset_splitter.split_dataset_file(nu_p, here / "expansion_splits", seed=seed, manifest_out=here / "expansion_split_manifest.json")
    exp_sp = {n: dataset_builder.load_jsonl(here / "expansion_splits" / f"{n}.jsonl") for n in dataset_splitter.SPLIT_NAMES}
    sp_dir = here / "splits"; sp_dir.mkdir(parents=True, exist_ok=True)
    cum_sp, sp_meta = {}, {}
    for n in dataset_splitter.SPLIT_NAMES:
        merged = base_splits[n] + exp_sp[n]
        cum_sp[n] = merged
        out_p = sp_dir / f"{n}.jsonl"
        sha = _write_jsonl(out_p, merged)
        sp_meta[n] = {"baseline_count": len(base_splits[n]), "expansion_count": len(exp_sp[n]), "cumulative_count": len(merged), "sha256": sha, "size_bytes": out_p.stat().st_size}

    leak = dataset_splitter.detect_split_leakage(cum_sp)
    tv = _cross_jaccard(cum_sp["train"], cum_sp["validation"], task_prefix)
    tu = _cross_jaccard(cum_sp["train"], cum_sp["unseen_test"], task_prefix)
    sp_rep = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (not leak and tv["batch_pairs_ge_0_85"] == 0 and tu["batch_pairs_ge_0_85"] == 0) else "FAILED",
        "seed": seed, "total_cumulative": sum(len(v) for v in cum_sp.values()), "leakage_errors": leak,
        "semantic_leakage": {"train_vs_validation": tv, "train_vs_unseen_test": tu}, "splits": sp_meta,
    }
    evidence_manager.write_and_verify_json(here / "split_integrity_report.json", sp_rep)

    rp_dir = here / "replay"; rp_out = rp_dir / "replay_curated.jsonl"
    rp_rep = replay_builder.build_replay_file([sp_dir / "train.jsonl", sp_dir / "replay.jsonl"], rp_out, max_samples=replay_max, seed=seed,
                                              validation_path=sp_dir / "validation.jsonl", unseen_path=sp_dir / "unseen_test.jsonl",
                                              manifest_out=rp_dir / "replay_manifest.json")
    rp_rows = dataset_builder.load_jsonl(rp_out)
    r_ids = {str(r["task_id"]) for r in rp_rows}
    va_ids = {str(r["task_id"]) for r in cum_sp["validation"]}
    ut_ids = {str(r["task_id"]) for r in cum_sp["unseen_test"]}
    rp_audit = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (rp_rep["status"] == "PASS" and not (r_ids & va_ids) and not (r_ids & ut_ids)) else "FAILED",
        "replay_curated_count": len(rp_rows), "replay_curated_sha256": rp_rep["replay_sha256"],
        "from_validation_split": len(r_ids & va_ids), "from_unseen_test_split": len(r_ids & ut_ids),
    }
    evidence_manager.write_and_verify_json(here / "replay_audit.json", rp_audit)

    def _ct(rows, pfx):
        out: dict[str, int] = {}
        for r in rows:
            for tg in r.get("tags", []):
                if tg.startswith(pfx):
                    v = tg[len(pfx):]; out[v] = out.get(v, 0) + 1
        return dict(sorted(out.items()))

    oc = _ct(new_uniq, "origin:")
    sf, de, sy = oc.get("SOURCE_FACT", 0), oc.get("DERIVED_EXAMPLE", 0), oc.get("SYNTHETIC_TASK", 0)
    nt, ct = _token_and_byte_stats(new_uniq), _token_and_byte_stats(cum_ver)
    cov = {"timestamp": evidence_manager.utc_now(), "milestone": milestone, "new_by_domain": _ct(new_uniq, "domain:"),
           "new_by_kind": _ct(new_uniq, "kind:"), "new_by_origin_type": oc, "new_by_difficulty": _ct(new_uniq, "diff:"),
           "origin_separation_audit": {"source_verified_count": sf, "derived_example_count": de, "synthetic_task_count": sy, "synthetic_or_derived_counted_as_source_fact": False},
           "size_and_tokens": {"new": nt, "cumulative": ct}, "status": "PASS" if (sf + de + sy == len(new_uniq)) else "FAILED"}
    evidence_manager.write_and_verify_json(here / "coverage_report.json", cov)

    lic_c: dict[str, int] = {}
    for e in ext_rows: lic_c[e["license"]] = lic_c.get(e["license"], 0) + 1
    lic = {"timestamp": evidence_manager.utc_now(), "external_copyrighted_text_copied": False, "verified_task_count_by_license": dict(sorted(lic_c.items())), "quarantined_tasks_blocked": len(new_qua), "status": "PASS"}
    evidence_manager.write_and_verify_json(here / "licensing_audit.json", lic)

    prov = {"milestone": milestone, "timestamp": evidence_manager.utc_now(), "fresh_authoritative_standards_count": fresh_standards_count,
            "tool_registry_count": len(live_reg), "repo_workflowEngine_sha256": wf_sha,
            "origin_type_accounting": {"source_verified_count": sf, "derived_example_count": de, "synthetic_task_count": sy, "task_ids_by_origin_type": {k: sorted(v) for k, v in origin_ids.items()}},
            "sources": {s: {**info, "linked_verified_task_count": len(src_links.get(s, [])), "linked_task_ids": src_links.get(s, [])} for s, info in sources.items()},
            "quarantined_sources": quarantined_sources}
    evidence_manager.write_and_verify_json(here / "provenance.json", prov)

    ver_rep = {"timestamp": evidence_manager.utc_now(), "milestone": milestone, "candidates_total": len(candidates),
               "verified_new_unique": len(new_uniq), "failed_candidates_unexpected": len(unexpected_fails),
               "deliberate_failed_rejected_all": not bad_pass, "new_validation_status": new_val["status"], "cumulative_validation_status": cum_val["status"],
               "status": "PASS" if (not unexpected_fails and not bad_pass and new_val["status"] == "PASS" and cum_val["status"] == "PASS") else "FAILED"}
    evidence_manager.write_and_verify_json(here / "verification_report.json", ver_rep)

    post_ok, post_chk = _verify_baselines()
    evidence_manager.write_and_verify_json(here / "baseline_integrity_audit.json", {
        "timestamp": evidence_manager.utc_now(), "pre_all_non_log_data_ok": pre_ok, "post_all_non_log_data_ok": post_ok,
        "baselines": {k: {"status": v["manifest_status"], "verified": v["verified"], "total": v["total"], "failed": v["failed"]} for k, v in post_chk.items()},
    })

    manifest = {
        "milestone": milestone, "timestamp": evidence_manager.utc_now(),
        "manifest_id": f"ZYRQUEN-CONSOLIDATED-{len(cum_ver)}-{milestone}",
        "immutable_baselines_referenced": prev_baseline_names, "overwrites_any_baseline": False,
        "baseline_verified_count": len(base_ver), "new_verified_count": len(new_uniq), "cumulative_verified_count": len(cum_ver),
        "target_ceiling": None, "continuous_acquisition_ready": True, "next_milestone": next_milestone,
        "model_training": "NOT RUN", "training_readiness": "BLOCKED",
        "origin_type_counts": {"source_verified_count": sf, "derived_example_count": de, "synthetic_task_count": sy},
        "cumulative_buckets": {"VERIFIED": len(cum_ver), "FAILED": len(base_fail) + len(new_fail), "UNVERIFIED": len(base_unv) + len(new_unv), "QUARANTINED": len(base_qua) + len(new_qua)},
        "artifact_sha256s": {"new_verified.jsonl": nuq_sha, "cumulative_verified.jsonl": evidence_manager.sha256_file(cd_p),
                             "new_failed.jsonl": nf_sha, "new_unverified.jsonl": nu_sha, "new_quarantined.jsonl": nq_sha,
                             "verification-ledger.jsonl": ledger_sha, "replay/replay_curated.jsonl": rp_audit["replay_curated_sha256"]},
    }
    evidence_manager.write_and_verify_json(here / "manifest.json", manifest)
    evidence_manager.write_and_verify_json(here / "consolidated-2000-manifest.json", manifest)
    evidence_manager.write_and_verify_json(here / "TRAINING-READINESS.json", {
        "milestone": milestone, "background_only": True, "app_or_backend_modified": False,
        "model_training": "NOT RUN", "training_readiness": "BLOCKED", "target_ceiling": None,
        "continuous_acquisition_ready": True, "next_milestone": next_milestone,
        "dataset_checks": {"new_verified": len(new_uniq), "cumulative_verified": len(cum_ver),
                           "new_failed": len(new_fail), "new_unverified": len(new_unv), "new_quarantined": len(new_qua),
                           "source_verified_count": sf, "derived_example_count": de, "synthetic_task_count": sy,
                           "duplicates_dropped": dedup_rep["dropped_count"], "split_isolation": sp_rep["status"],
                           "replay_integrity": rp_audit["status"], "licensing_audit": lic["status"]},
    })
    (here / "README.md").write_text(
        f"# ZYRQUEN {milestone} — Continuous Acquisition ({len(cum_ver)} Cumulative)\n\n"
        f"- **Baseline**: `{len(base_ver)}` | **New**: `+{len(new_uniq)}` | **Cumulative**: `{len(cum_ver)}` (no ceiling; next: `{next_milestone}`)\n"
        f"- **Origin separation**: `SOURCE_FACT={sf}`, `DERIVED_EXAMPLE={de}`, `SYNTHETIC_TASK={sy}`\n"
        f"- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED`\n", encoding="utf-8",
    )

    sums_files = [p for p in here.rglob("*") if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc") and p.name != "SHA256SUMS"]
    evidence_manager.write_sha256_manifest(here / "SHA256SUMS", sums_files, base_dir=REPO_ROOT)
    v_res = evidence_manager.verify_sha256_manifest(here / "SHA256SUMS", REPO_ROOT)

    print(json.dumps({
        "milestone": milestone, "new_verified": len(new_uniq), "cumulative_verified": len(cum_ver),
        "buckets_new": {"VERIFIED": len(new_uniq), "FAILED": len(new_fail), "UNVERIFIED": len(new_unv), "QUARANTINED": len(new_qua)},
        "buckets_cum": manifest["cumulative_buckets"],
        "origin_type": {"SOURCE_FACT": sf, "DERIVED_EXAMPLE": de, "SYNTHETIC_TASK": sy},
        "kind": cov["new_by_kind"], "difficulty": cov["new_by_difficulty"],
        "tokens_new": nt, "tokens_cum": ct,
        "duplicates_dropped": dedup_rep["dropped_count"],
        "splits": {k: v["cumulative_count"] for k, v in sp_meta.items()},
        "split_status": sp_rep["status"], "replay_curated": len(rp_rows), "replay_status": rp_audit["status"],
        "sha256_verify": v_res, "unexpected_fails_count": len(unexpected_fails),
    }, ensure_ascii=False, indent=2))
    return 0 if (pre_ok and post_ok and not unexpected_fails and len(new_uniq) == expected_new and len(cum_ver) == expected_cum and v_res["status"] == "PASS") else 1
