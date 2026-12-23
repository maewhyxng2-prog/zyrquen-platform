import json
import subprocess
from pathlib import Path

from .models import Candidate


SOURCE_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx",
    ".go", ".rs", ".java", ".c", ".h", ".cpp",
    ".hpp", ".cs", ".rb", ".php",
}


class GitError(RuntimeError):
    pass


def git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise GitError(result.stderr.strip() or "Git command failed")
    return result.stdout


def discover(repo, max_commits=100):
    repo = Path(repo).resolve()

    if not (repo / ".git").exists():
        raise GitError(f"Not a Git working tree: {repo}")

    if max_commits < 1:
        raise ValueError("max_commits must be positive")

    rows = git(
        repo, "log", "--all",
        f"--max-count={max_commits}",
        "--format=%H%x09%P%x09%s",
    )

    candidates = []

    for row in rows.splitlines():
        print("[SCAN]", row[:100], flush=True)
        parts = row.split("\t", 2)
        if len(parts) != 3:
            continue

        commit, parents, subject = parts
        parent_list = parents.split()

        # Root commits cannot provide a before/after repair pair.
        if not parent_list:
            continue

        parent = parent_list[0]

        changed = git(
            repo, "diff-tree",
            "--no-commit-id", "--name-only",
            "-r", commit,
        )

        source_files = []
        for name in changed.splitlines():
            path = Path(name)
            if path.suffix.lower() in SOURCE_EXTENSIONS:
                source_files.append(name)

        if not source_files:
            continue

        candidates.append(
            Candidate.create(commit, parent, subject, source_files)
        )

    return candidates


def write_jsonl(candidates, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with output.open("w", encoding="utf-8") as handle:
        for candidate in candidates:
            handle.write(
                json.dumps(candidate.to_dict(), ensure_ascii=False) + "\n"
            )
        handle.flush()
        import os
        os.fsync(handle.fileno())

    return output
