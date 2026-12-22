#!/usr/bin/env python3
"""V6 Real Repair Pair Miner  (READ-ONLY, no training, no push).

For each repo: find fix-like commits that change >=1 non-test .py file AND add/modify >=1 test file,
then verify causally in isolated temp dirs (git archive; the repo itself is never written):
  A = parent source + the commit's test files  -> must FAIL for a reason linked to the diff
  B = commit source + the same test files      -> those tests must PASS
  regression: other test files in the same dirs must not newly fail in B
Labels: VERIFIED / FAILED / UNVERIFIED.  Only VERIFIED counts. Nothing is synthesized.
Split is by repository (hash of repo name); with <2 repos no held-out split is claimed.

usage: python v6_real_repair_mining.py --repo PATH [--repo PATH ...] --out DIR [--max-commits N] [--timeout S]
"""
import argparse, difflib, hashlib, io, json, os, re, shutil, subprocess, sys, tarfile, tempfile, time
import xml.etree.ElementTree as ET
from pathlib import Path

FIX_RE = re.compile(r"\b(fix|fixes|fixed|bug|repair|resolve[sd]?|crash|regression|error|broken|wrong|typo)\b", re.I)
LOCKED_HELDOUT = {"attrs", "pluggy", "jinja", "jinja2", "flask"}  # ห้ามใช้ train/เลือกโมเดล
TEST_RE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")


def sh(cmd, cwd=None, timeout=60, env=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    return r.returncode, r.stdout, r.stderr


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def git_show(repo, rev, path):
    r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def extract(repo, rev, dest):
    p = subprocess.run(["git", "-C", repo, "archive", rev], capture_output=True)
    if p.returncode != 0:
        return False
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as t:
        t.extractall(dest, filter="data") if sys.version_info >= (3, 12) else t.extractall(dest)
    return True


def run_pytest(ws, files, timeout):
    xml = os.path.join(ws, "_junit.xml")
    pp = os.pathsep.join([os.path.join(ws, "src"), ws] + sorted({os.path.dirname(os.path.join(ws, f)) for f in files}))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=pp, PYTEST_DISABLE_PLUGIN_AUTOLOAD="")
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml}", *files],
                           cwd=ws, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"timeout": True, "results": {}, "log": "TIMEOUT"}
    res, msgs = {}, {}
    if os.path.exists(xml):
        try:
            for tc in ET.parse(xml).getroot().iter("testcase"):
                tid = f"{tc.get('classname')}::{tc.get('name')}"
                bad = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
                if bad is not None:
                    res[tid] = "FAIL"; msgs[tid] = (bad.get("message") or "") + "\n" + (bad.text or "")
                elif tc.find("skipped") is not None:
                    res[tid] = "SKIP"
                else:
                    res[tid] = "PASS"
        except ET.ParseError:
            pass
    return {"timeout": False, "rc": r.returncode, "results": res, "msgs": msgs, "log": (r.stdout + r.stderr)[-4000:]}


def diff_names(diff_text):
    names = set()
    for ln in diff_text.splitlines():
        if ln.startswith("+") and not ln.startswith("+++"):
            names.update(re.findall(r"\b(?:def|class)\s+([A-Za-z_]\w{3,})", ln))
    return names


def classify(repo, sha, parent, files, timeout):
    src = [f for f in files if f[1].endswith(".py") and not TEST_RE.search(f[1]) and f[0] == "M"]
    tst = [f[1] for f in files if f[1].endswith(".py") and TEST_RE.search(f[1]) and f[0] in "AM" and "conftest" not in f[1]]
    rec = {"repo": os.path.basename(repo.rstrip("/")), "commit": sha, "parent": parent, "source_files": [f[1] for f in src], "test_files": tst}
    pairs = []
    for _, path in src:
        b, f = git_show(repo, parent, path), git_show(repo, sha, path)
        if b is None or f is None:
            continue
        try:
            bt, ft = b.decode("utf-8"), f.decode("utf-8")
        except UnicodeDecodeError:
            continue
        d = "".join(difflib.unified_diff(bt.splitlines(True), ft.splitlines(True), f"a/{path}", f"b/{path}"))
        pairs.append({"path": path, "buggy": bt, "fixed": ft, "diff": d, "buggy_sha256": sha256_bytes(b), "fixed_sha256": sha256_bytes(f)})
    rec["files"] = pairs
    alld = "\n".join(p["diff"] for p in pairs)
    link = {Path(p["path"]).stem for p in pairs} | diff_names(alld)
    link = {x for x in link if len(x) >= 4}
    A = tempfile.mkdtemp(prefix="v6A_"); B = tempfile.mkdtemp(prefix="v6B_")
    try:
        if not (extract(repo, parent, A) and extract(repo, sha, B)):
            rec.update(status="UNVERIFIED", reason="archive_failed"); return rec
        for t in tst:  # overlay the commit's tests onto the buggy source
            fp = os.path.join(B, t)
            if os.path.exists(fp):
                os.makedirs(os.path.dirname(os.path.join(A, t)), exist_ok=True)
                shutil.copy2(fp, os.path.join(A, t))
        runnable = [t for t in tst if re.search(r"(^|/)(test_[^/]*|[^/]*_test)\.py$", t)]
        if not runnable:
            rec.update(status="UNVERIFIED", reason="no_runnable_test_file_(helper_only)"); return rec
        ra, rb = run_pytest(A, runnable, timeout), run_pytest(B, runnable, timeout)
        rec["evidence"] = {"before_log_tail": ra["log"][-1500:], "after_log_tail": rb["log"][-1500:]}
        if ra["timeout"] or rb["timeout"]:
            rec.update(status="UNVERIFIED", reason="timeout"); return rec
        if not rb["results"] or not any(v == "PASS" for v in rb["results"].values()):
            rec.update(status="UNVERIFIED", reason="no_passing_tests_after_fix_(env/collection)"); return rec
        if any(v == "FAIL" for v in rb["results"].values()):
            rec.update(status="FAILED", reason="tests_still_fail_after_fix"); return rec
        before_text = ra["log"] + "\n".join(ra.get("msgs", {}).values())
        if not ra["results"] and ra["rc"] not in (0,):
            failing_ids = ["<collection>"]
        else:
            failing_ids = [k for k, v in ra["results"].items() if v == "FAIL"]
        if not failing_ids and ra["rc"] == 0:
            rec.update(status="FAILED", reason="tests_already_pass_before_fix"); return rec
        if not failing_ids:
            rec.update(status="UNVERIFIED", reason="before_run_no_result"); return rec
        if not any(n in before_text for n in link):
            rec.update(status="UNVERIFIED", reason="failure_not_linked_to_diff"); return rec
        # regression: sibling test files in same dirs
        sib = set()
        for t in tst:
            d = Path(B, t).parent
            for p in sorted(d.glob("test_*.py"))[:8]:
                rp = str(p.relative_to(B))
                if rp not in tst:
                    sib.add(rp)
        sib = sorted(sib)[:8]
        reg = {"files": sib, "newly_failing": []}
        if sib:
            sa, sb = run_pytest(A, sib, timeout), run_pytest(B, sib, timeout)
            if sa["timeout"] or sb["timeout"]:
                rec.update(status="UNVERIFIED", reason="regression_timeout"); return rec
            reg["newly_failing"] = [k for k, v in sa["results"].items() if v == "PASS" and sb["results"].get(k) != "PASS"]
        rec["regression"] = reg
        if reg["newly_failing"]:
            rec.update(status="FAILED", reason="regression_in_sibling_tests"); return rec
        rec.update(status="VERIFIED", reason="fail_before_pass_after_linked_to_diff",
                   fail_to_pass=failing_ids[:20], failing_excerpt=before_text[:800])
        return rec
    finally:
        shutil.rmtree(A, ignore_errors=True); shutil.rmtree(B, ignore_errors=True)


def candidates(repo, max_commits, since=None, min_src=1, max_src=5):
    cmd = ["git", "-C", repo, "log", "--no-merges", f"-n{max_commits}", "--format=%H%x09%P%x09%s"]
    if since:
        cmd.insert(5, f"--since={since}")
    rc, out, _ = sh(cmd, timeout=120)
    for ln in out.splitlines():
        parts = ln.split("\t")
        if len(parts) < 3 or not parts[1] or " " in parts[1].strip():
            continue
        sha, parent, subj = parts[0], parts[1].strip(), parts[2]
        if not FIX_RE.search(subj):
            continue
        rc, o, _ = sh(["git", "-C", repo, "diff-tree", "--no-commit-id", "--name-status", "-r", sha], timeout=60)
        files = [(l.split("\t")[0][0], l.split("\t")[-1]) for l in o.splitlines() if "\t" in l]
        src = [f for f in files if f[1].endswith(".py") and not TEST_RE.search(f[1]) and f[0] == "M"]
        tst = [f for f in files if f[1].endswith(".py") and TEST_RE.search(f[1]) and f[0] in "AM"]
        if tst and min_src <= len(src) <= max_src:
            yield sha, parent, subj, files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", action="append", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-commits", type=int, default=2000)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--since", default=None)
    ap.add_argument("--min-src", type=int, default=1)
    ap.add_argument("--max-src", type=int, default=5)
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    t0 = time.time(); records = []; per_repo = {}
    for repo in a.repo:
        repo = os.path.abspath(repo)
        head = sh(["git", "-C", repo, "rev-parse", "HEAD"])[1].strip()
        n = 0
        for sha, parent, subj, files in candidates(repo, a.max_commits, a.since, a.min_src, a.max_src):
            r = classify(repo, sha, parent, files, a.timeout); r["subject"] = subj; records.append(r); n += 1
        per_repo[os.path.basename(repo)] = {"head": head, "candidates": n}
    counts = {k: sum(1 for r in records if r["status"] == k) for k in ("VERIFIED", "FAILED", "UNVERIFIED")}
    reasons = {}
    for r in records:
        reasons[f"{r['status']}:{r['reason']}"] = reasons.get(f"{r['status']}:{r['reason']}", 0) + 1
    ver = [r for r in records if r["status"] == "VERIFIED"]
    repos = sorted({r["repo"] for r in ver})
    split = {"mode": "locked_heldout_repos_excluded_from_train", "locked": sorted(LOCKED_HELDOUT)}
    for r in ver:
        r["split"] = "heldout_locked" if r["repo"] in LOCKED_HELDOUT else "train"
        r["provenance"] = "real_git_history"; r["synthetic"] = False
    ds = out / "v6_real_repair_pairs.jsonl"
    with open(ds, "w", encoding="utf-8") as f:
        for r in ver:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    allp = out / "v6_real_repair_all_candidates.jsonl"
    with open(allp, "w", encoding="utf-8") as f:
        for r in records:
            slim = {k: v for k, v in r.items() if k != "files"}; slim["n_files"] = len(r.get("files", []))
            f.write(json.dumps(slim, ensure_ascii=False) + "\n")
    man = {"script_sha256": sha256_bytes(Path(__file__).read_bytes()), "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "elapsed_sec": round(time.time() - t0, 1), "repos": per_repo, "candidate_commits": len(records), "counts": counts, "reasons": reasons,
           "verified_repos": repos, "split": split, "meets_target_hundreds": counts["VERIFIED"] >= 200,
           "dataset_file": ds.name, "dataset_sha256": sha256_bytes(ds.read_bytes()), "all_candidates_sha256": sha256_bytes(allp.read_bytes()),
           "constraints": {"read_only_on_repos": True, "training": "NOT RUN", "checkpoint_modified": False, "pushed": False, "synthetic_data_included": False}}
    (out / "v6_real_repair_dataset_manifest.json").write_text(json.dumps(man, indent=2, ensure_ascii=False))
    print(json.dumps({k: man[k] for k in ("candidate_commits", "counts", "reasons", "split", "meets_target_hundreds", "dataset_sha256", "elapsed_sec")}, indent=2))


if __name__ == "__main__":
    main()
