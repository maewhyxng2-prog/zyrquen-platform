#!/usr/bin/env python3
"""Convert V6 VERIFIED real-repair records into leakage-aware 800M JSONL splits."""
import argparse, hashlib, json, re
from pathlib import Path

LOCKED = {"attrs", "flask", "jinja", "jinja2", "pluggy"}

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    src, out = Path(a.source), Path(a.out)
    if not src.is_file():
        raise FileNotFoundError(src)
    records = [json.loads(x) for x in src.read_text(encoding="utf-8").splitlines() if x.strip()]
    train, val, heldout = [], [], []
    seen = set()
    eligible = sorted({r.get("commit") for r in records if r.get("repo") not in LOCKED and r.get("status") == "VERIFIED"})
    if len(eligible) < 2:
        raise SystemExit(f"BLOCKED: only {len(eligible)} non-heldout verified commits; need at least 2 for leakage-free train/validation.")
    validation_commits = set(eligible[-max(1, len(eligible) // 5):])
    for r in records:
        if r.get("status") != "VERIFIED" or r.get("synthetic") is True:
            raise ValueError("Input must contain only genuine VERIFIED records")
        repo, commit = r.get("repo"), r.get("commit")
        if not repo or not commit or commit in seen:
            raise ValueError("Missing or duplicate commit identity")
        seen.add(commit)
        files = r.get("files") or []
        if not files:
            raise ValueError(f"No source repair files in {commit}")
        for f in files:
            path, diff = f.get("path"), f.get("diff")
            if not path or not isinstance(diff, str):
                raise ValueError(f"Invalid unified diff in {commit}")
            hunks = re.split(r"(?m)(?=^@@)", diff)
            hunk_no = 0
            for hunk in hunks:
                if not hunk.startswith("@@"):
                    continue
                old_lines, new_lines = [], []
                for line in hunk.splitlines()[1:]:
                    if line.startswith(("---", "+++")) or line.startswith("\\"):
                        continue
                    if line.startswith(" "):
                        old_lines.append(line[1:]); new_lines.append(line[1:])
                    elif line.startswith("-"):
                        old_lines.append(line[1:])
                    elif line.startswith("+"):
                        new_lines.append(line[1:])
                buggy, fixed = "\\n".join(old_lines), "\\n".join(new_lines)
                if not buggy or not fixed or buggy == fixed:
                    continue
                prompt = f"Repair this real Python code hunk. Repository: {repo}. Commit: {commit}. File: {path}. Return the corrected hunk only.\\n\\nBUGGY HUNK:\\n{buggy}"
                if len(prompt.encode("utf-8")) + len(fixed.encode("utf-8")) + 1 > 2048:
                    continue
                row = {
                    "task_id": f"{repo}:{commit}:{path}:hunk{hunk_no}",
                    "input": prompt,
                    "target": fixed,
                    "provenance": "real_git_history_verified_hunk",
                    "repo": repo,
                    "commit": commit,
                    "path": path,
                }
                hunk_no += 1
                if repo in LOCKED:
                    heldout.append(row)
                elif commit in validation_commits:
                    val.append(row)
                else:
                    train.append(row)
    if not train or not val:
        raise SystemExit(f"BLOCKED: insufficient train/validation groups (train={len(train)}, validation={len(val)}). Do not train or reuse heldout as validation.")
    out.mkdir(parents=True, exist_ok=True)
    outputs = {"train.jsonl": train, "validation.jsonl": val, "heldout_unseen.jsonl": heldout}
    for name, rows in outputs.items():
        p = out / name
        p.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    manifest = {
        "format": "zyrquen.real_repair_splits.v1",
        "source_sha256": sha(src),
        "source_verified_commits": len(records),
        "train_examples": len(train),
        "validation_examples": len(val),
        "heldout_unseen_examples": len(heldout),
        "train_repos": sorted({x["repo"] for x in train}),
        "validation_repos": sorted({x["repo"] for x in val}),
        "heldout_repos": sorted({x["repo"] for x in heldout}),
        "commit_overlap_train_validation": sorted({x["commit"] for x in train} & {x["commit"] for x in val}),
        "synthetic_data_included": False,
        "files": {name: {"examples": len(rows), "sha256": sha(out / name)} for name, rows in outputs.items()},
    }
    if manifest["commit_overlap_train_validation"]:
        raise RuntimeError("Leakage detected across train and validation")
    (out / "split_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
