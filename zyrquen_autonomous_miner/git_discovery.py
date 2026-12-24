import json
import os
import re
import subprocess
from pathlib import Path

from .models import Candidate

SOURCE_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx",
    ".go", ".rs", ".java", ".c", ".h", ".cpp",
    ".hpp", ".cs", ".rb", ".php",
}

FIX_WORDS = re.compile(
    r"\b(fix|fixes|fixed|bug|bugfix|hotfix|regression|crash|error|"
    r"exception|fail|failure|broken|incorrect|wrong|invalid|"
    r"resolve|correct)\b", re.I)
NOISE_WORDS = re.compile(
    r"^(chore|docs?|ci|build|style|release|version|bump|lint|"
    r"format|typing|type hints?|refactor|rename|move|reorganise|"
    r"reorganize|cleanup|deprecat)", re.I)
NOISE_PATHS = ("docs/", "doc/", "examples/", "example/")

class GitError(RuntimeError):
    pass

def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False,
    )
    if result.returncode:
        raise GitError(result.stderr.strip() or "Git command failed")
    return result.stdout

def score_subject(subject, files):
    score = 0
    if FIX_WORDS.search(subject):
        score += 3
    if re.search(r'\b(error|handle|prevent|avoid)\b', subject, re.I):
        score += 1
    if re.search(r'\b(docs?|changelog|lint|format|typos?|cov|coverage|ci)\b', subject, re.I):
        score -= 3
    if NOISE_WORDS.search(subject.strip()):
        score -= 3
    if any("/test" in f or f.startswith("test") or "test_" in f
           for f in files):
        score += 1
    if files and all(f.startswith(NOISE_PATHS) for f in files):
        score -= 3
    return score

def discover(repo, max_commits=100, fix_only=False):
    repo = Path(repo).resolve()
    if not (repo / ".git").exists():
        raise GitError(f"Not a Git working tree: {repo}")
    if max_commits < 1:
        raise ValueError("max_commits must be positive")
    seen_tip, refs = set(), []
    for line in git(repo, "for-each-ref", "--format=%(refname) %(objectname)",
                    "refs/heads", "refs/remotes").splitlines():
        name, _, tip = line.partition(" ")
        if name and tip not in seen_tip and not name.endswith("/HEAD"):
            seen_tip.add(tip); refs.append(name)
    if not refs:
        refs = ["HEAD"]
    by_commit = {}
    for ref in refs:
        raw = git(repo, "log", ref, f"--max-count={max_commits}",
                  "--name-only", "--format=%x00%H%x09%P%x09%s")
        commit = parent = subject = None; files = []
        def flush():
            if not commit or not parent:
                return
            if commit in by_commit:
                old = by_commit[commit]
                if old is not None and ref not in old.refs:
                    by_commit[commit] = Candidate.create(
                        old.commit, old.parent, old.subject,
                        old.changed_files, refs=old.refs + (ref,))
                return
            src = [f for f in files if Path(f).suffix.lower() in SOURCE_EXTENSIONS]
            if not src:
                return
            score = score_subject(subject, src)
            print(f"[SCAN] score={score:+d}", commit[:8], subject[:70], flush=True)
            if fix_only and score < 3:
                by_commit[commit] = None
                return
            by_commit[commit] = Candidate.create(commit, parent, subject, src, refs=(ref,))
        for line in raw.splitlines():
            if line.startswith("\x00"):
                flush()
                parts = line[1:].split("\t", 2)
                if len(parts) != 3:
                    commit = parent = subject = None; files = []; continue
                commit, parents, subject = parts
                parent = parents.split()[0] if parents.split() else None
                files = []
            elif line.strip():
                files.append(line.strip())
        flush()
    return [c for c in by_commit.values() if c is not None]

def write_jsonl(candidates, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for candidate in candidates:
            handle.write(json.dumps(
                candidate.to_dict(), ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return output

def szz_bug_introducing(repo, fix_commit):
    """SZZ: blame lines deleted by the fix to find where bug was born."""
    import collections
    import subprocess
    repo = str(repo)
    diff = subprocess.run(
        ["git", "-C", repo, "diff", "--unified=0",
         f"{fix_commit}^", fix_commit, "--", "*.py"],
        capture_output=True, text=True).stdout
    suspects = collections.Counter()
    current_file = None
    old_line = None
    for line in diff.splitlines():
        if line.startswith("--- a/"):
            current_file = line[6:]
        elif line.startswith("@@"):
            try:
                old_line = int(line.split("-")[1].split(",")[0]
                               .split()[0])
            except (IndexError, ValueError):
                old_line = None
        elif line.startswith("-") and not line.startswith("---"):
            if current_file and old_line and \
                    "test" not in current_file:
                blame = subprocess.run(
                    ["git", "-C", repo, "blame", "-L",
                     f"{old_line},{old_line}", "--porcelain",
                     f"{fix_commit}^", "--", current_file],
                    capture_output=True, text=True).stdout
                if blame:
                    suspects[blame.split()[0]] += 1
            if old_line:
                old_line += 1
        elif not line.startswith("+"):
            if old_line:
                old_line += 1
    return [{"commit": c, "blamed_lines": n}
            for c, n in suspects.most_common()]

def deep_trace(repo, fix_commits):
    traces = []
    for commit in fix_commits:
        traces.append({
            "fix_commit": commit,
            "bug_introducing": szz_bug_introducing(repo, commit),
        })
    return traces

def hotspots(repo, max_commits=2000):
    import collections
    import subprocess
    out = subprocess.run(
        ["git", "-C", str(repo), "log", f"-{max_commits}",
         "--name-only", "--pretty=format:%s"],
        capture_output=True, text=True).stdout
    churn, fixes = collections.Counter(), collections.Counter()
    is_fix = False
    for line in out.splitlines():
        if line.endswith(".py") and "/" in line or line.endswith(".py"):
            churn[line] += 1
            if is_fix:
                fixes[line] += 1
        elif line.strip():
            low = line.lower()
            is_fix = any(w in low for w in
                         ("fix", "bug", "crash", "error", "regression"))
    ranked = [{"path": p, "churn": churn[p], "fix_touches": fixes[p],
               "risk": churn[p] + 3 * fixes[p]}
              for p in churn if "test" not in p]
    return sorted(ranked, key=lambda r: -r["risk"])[:20]

def cochange(repo, max_commits=2000):
    import collections
    import itertools
    import subprocess
    out = subprocess.run(
        ["git", "-C", str(repo), "log", f"-{max_commits}",
         "--name-only", "--pretty=format:COMMIT"],
        capture_output=True, text=True).stdout
    pairs = collections.Counter()
    files = []
    for line in out.splitlines() + ["COMMIT"]:
        if line == "COMMIT":
            for a, b in itertools.combinations(sorted(set(files)), 2):
                pairs[(a, b)] += 1
            files = []
        elif line.endswith(".py"):
            files.append(line)
    return [{"files": list(k), "together": v}
            for k, v in pairs.most_common(20) if v >= 3]

def revert_and_issue_scan(repo, max_commits=2000):
    import re as _re
    import subprocess
    out = subprocess.run(
        ["git", "-C", str(repo), "log", f"-{max_commits}",
         "--pretty=format:%H%x1f%s"],
        capture_output=True, text=True).stdout
    reverts, issues = [], []
    for line in out.splitlines():
        if "\x1f" not in line:
            continue
        commit, subject = line.split("\x1f", 1)
        if subject.lower().startswith("revert"):
            reverts.append({"commit": commit, "subject": subject})
        found = _re.findall(r"#(\d+)", subject)
        if found:
            issues.append({"commit": commit, "issues": found,
                           "subject": subject})
    return {"reverts": reverts, "issue_linked": issues}
