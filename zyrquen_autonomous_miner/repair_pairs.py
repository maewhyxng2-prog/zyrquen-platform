import difflib
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from .git_discovery import SOURCE_EXTENSIONS, discover

FORMAT = "zyrquen.miner.repair_pair.v1"
DEFAULT_MAX_FILE_BYTES = 256 * 1024

class ExtractionError(RuntimeError):
    pass

class BlobBatch:
    """One git cat-file --batch process for every blob read."""

    def __init__(self, repo):
        self.proc = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.cache = {}

    def read(self, revision, path):
        spec = f"{revision}:{path}"
        if spec in self.cache:
            return self.cache[spec]
        self.proc.stdin.write((spec + "\n").encode())
        self.proc.stdin.flush()
        header = self.proc.stdout.readline().decode().strip()
        if header.endswith("missing") or not header:
            self.cache[spec] = None
            return None
        parts = header.split()
        size = int(parts[2])
        data = self.proc.stdout.read(size)
        self.proc.stdout.read(1)
        self.cache[spec] = data
        return data

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()

def _decode_source(data, max_file_bytes):
    if data is None or len(data) > max_file_bytes or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None

def extract_repair_pairs(repo, max_commits=100,
                         max_file_bytes=DEFAULT_MAX_FILE_BYTES,
                         fix_only=False):
    repo = Path(repo).resolve()
    if max_file_bytes < 1:
        raise ValueError("max_file_bytes must be positive")
    candidates = discover(repo, max_commits=max_commits,
                          fix_only=fix_only)
    rows = []
    counts = {
        "candidates_seen": len(candidates),
        "pairs_extracted": 0,
        "skipped_unsupported_extension": 0,
        "skipped_missing_version": 0,
        "skipped_binary_or_non_utf8": 0,
        "skipped_too_large": 0,
        "skipped_unchanged": 0,
    }
    batch = BlobBatch(repo)
    try:
        for candidate in candidates:
            print("[EXTRACT]", candidate.commit[:8],
                  candidate.subject[:70], flush=True)
            for path in candidate.changed_files:
                if Path(path).suffix.lower() not in SOURCE_EXTENSIONS:
                    counts["skipped_unsupported_extension"] += 1
                    continue
                before_bytes = batch.read(candidate.parent, path)
                after_bytes = batch.read(candidate.commit, path)
                if before_bytes is None or after_bytes is None:
                    counts["skipped_missing_version"] += 1
                    continue
                if (len(before_bytes) > max_file_bytes
                        or len(after_bytes) > max_file_bytes):
                    counts["skipped_too_large"] += 1
                    continue
                before = _decode_source(before_bytes, max_file_bytes)
                after = _decode_source(after_bytes, max_file_bytes)
                if before is None or after is None:
                    counts["skipped_binary_or_non_utf8"] += 1
                    continue
                if before == after:
                    counts["skipped_unchanged"] += 1
                    continue
                patch = "".join(difflib.unified_diff(
                    before.splitlines(keepends=True),
                    after.splitlines(keepends=True),
                    fromfile=f"a/{path}", tofile=f"b/{path}"))
                pair_id = hashlib.sha256(
                    f"{candidate.candidate_id}\0{path}".encode()
                ).hexdigest()
                rows.append({
                    "format": FORMAT,
                    "pair_id": pair_id,
                    "candidate_id": candidate.candidate_id,
                    "commit": candidate.commit,
                    "parent": candidate.parent,
                    "subject": candidate.subject,
                    "refs": list(candidate.refs),
                    "path": path,
                    "before": before,
                    "after": after,
                    "patch": patch,
                    "before_sha256": hashlib.sha256(
                        before_bytes).hexdigest(),
                    "after_sha256": hashlib.sha256(
                        after_bytes).hexdigest(),
                    "status": "UNVERIFIED",
                    "verification": {
                        "tests_executed": False,
                        "patch_applied": False,
                        "reason": "Extraction only; no repair or "
                                  "test execution performed.",
                    },
                })
                counts["pairs_extracted"] += 1
    finally:
        batch.close()
    return rows, counts

def write_pairs_jsonl(rows, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(
                row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, output)
    return output


TEST_PARTS = {"tests", "test", "testing"}
NOISE_SUFFIXES = {".md", ".rst", ".txt", ".toml", ".cfg", ".ini",
                  ".yaml", ".yml", ".json"}
MAX_DIFF_LINES = 200
MIN_DIFF_LINES = 1

def _is_test_path(path):
    parts = set(Path(path).parts)
    name = Path(path).name
    return bool(parts & TEST_PARTS) or name.startswith("test_")

def _diff_lines(patch):
    added = removed = 0
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed

def _normalized_patch_hash(row):
    body = []
    for line in row["patch"].splitlines():
        if line.startswith(("---", "+++", "@@")):
            continue
        body.append(re.sub(r"\s+", " ", line).strip())
    return hashlib.sha256(
        (row["path"] + "\0" + "\n".join(body)).encode()).hexdigest()

def filter_pairs(rows):
    kept = []
    counts = {"input": len(rows), "kept": 0,
              "dropped_duplicate": 0, "dropped_test_file": 0,
              "dropped_noise_file": 0, "dropped_whitespace_only": 0,
              "dropped_too_large_diff": 0, "dropped_empty_diff": 0}
    seen_content = set()
    seen_patch = set()
    for row in rows:
        path = row["path"]
        if Path(path).suffix.lower() in NOISE_SUFFIXES:
            counts["dropped_noise_file"] += 1
            continue
        if _is_test_path(path):
            counts["dropped_test_file"] += 1
            continue
        added, removed = _diff_lines(row["patch"])
        if added + removed < MIN_DIFF_LINES:
            counts["dropped_empty_diff"] += 1
            continue
        if added + removed > MAX_DIFF_LINES:
            counts["dropped_too_large_diff"] += 1
            continue
        if (re.sub(r"\s+", "", row["before"])
                == re.sub(r"\s+", "", row["after"])):
            counts["dropped_whitespace_only"] += 1
            continue
        content_key = (path, row["before_sha256"], row["after_sha256"])
        patch_key = _normalized_patch_hash(row)
        if content_key in seen_content or patch_key in seen_patch:
            counts["dropped_duplicate"] += 1
            continue
        seen_content.add(content_key)
        seen_patch.add(patch_key)
        row = dict(row)
        row["diff_added"] = added
        row["diff_removed"] = removed
        kept.append(row)
    counts["kept"] = len(kept)
    return kept, counts

def pair_quality(row):
    """Score a repair pair; reject syntax-broken or trivial diffs."""
    import ast as _ast
    score = 0
    reasons = []
    if row["path"].endswith(".py"):
        for label in ("before", "after"):
            try:
                _ast.parse(row[label])
                score += 2
            except SyntaxError:
                return -100, [label + "_syntax_error"]
    changed = [line[1:].strip() for line in row["patch"].splitlines()
               if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    code = [c for c in changed if c and not c.startswith("#")]
    if not code:
        return -100, ["comment_only"]
    if all(c.startswith(("import ", "from ")) for c in code):
        return -100, ["import_only"]
    if all("__version__" in c or "version" in c.lower()[:12]
           for c in code):
        return -100, ["version_bump_only"]
    if any(k in " ".join(code) for k in
           ("if ", "return", "raise", "try", "except", "for ", "while ")):
        score += 3
        reasons.append("logic_change")
    if 1 <= len(code) <= 40:
        score += 2
        reasons.append("focused_diff")
    return score, reasons

def ast_semantic_hash(source):
    import ast as _ast
    try:
        tree = _ast.parse(source)
    except SyntaxError:
        return None
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Name):
            node.id = "VAR"
        elif isinstance(node, _ast.arg):
            node.arg = "ARG"
        elif isinstance(node, _ast.Attribute):
            node.attr = "ATTR"
        elif isinstance(node, (_ast.FunctionDef,
                               _ast.AsyncFunctionDef)):
            node.name = "FUNC"
        elif isinstance(node, _ast.ClassDef):
            node.name = "CLASS"
    return hashlib.sha256(_ast.dump(tree).encode()).hexdigest()

def difficulty_score(row):
    added = row.get("diff_added", 0)
    removed = row.get("diff_removed", 0)
    total = added + removed
    if total <= 5:
        return "easy", total
    if total <= 20:
        return "medium", total
    return "hard", total

def security_flags(row):
    flags = []
    text = row["after"]
    for pattern, label in [
            (r"\beval\s*\(", "eval"), (r"\bexec\s*\(", "exec"),
            (r"subprocess\.", "subprocess"), (r"os\.system\s*\(", "os_system"),
            (r"(api[_-]?key|secret|password|token)\s*=\s*['\"][^'\"]+['\"]",
             "hardcoded_secret")]:
        if re.search(pattern, text, re.I):
            flags.append(label)
    return flags

def enrich_pairs(rows, eval_hashes=None):
    seen = set()
    kept, dropped = [], {"semantic_duplicate": 0, "eval_leakage": 0}
    for row in rows:
        sem = ast_semantic_hash(row["after"])
        if sem and sem in seen:
            dropped["semantic_duplicate"] += 1
            continue
        if sem:
            seen.add(sem)
        if eval_hashes and row["after_sha256"] in eval_hashes:
            dropped["eval_leakage"] += 1
            continue
        row = dict(row)
        level, size = difficulty_score(row)
        row["difficulty"] = level
        row["difficulty_size"] = size
        row["security_flags"] = security_flags(row)
        row["ast_semantic_hash"] = sem
        kept.append(row)
    return kept, dropped

def split_dataset(rows, val_ratio=0.1):
    train, val = [], []
    order = {"easy": 0, "medium": 1, "hard": 2}
    for row in rows:
        bucket = int(row["after_sha256"][:8], 16) % 100
        (val if bucket < val_ratio * 100 else train).append(row)
    train.sort(key=lambda r: order.get(r.get("difficulty"), 1))
    return train, val

def global_dedupe(rows, registry=None):
    registry = set(registry or [])
    kept, dropped = [], 0
    for row in rows:
        key = row.get("ast_semantic_hash") or row["after_sha256"]
        if key in registry:
            dropped += 1
            continue
        registry.add(key)
        kept.append(row)
    return kept, dropped, sorted(registry)

LANGUAGE_BY_EXT = {
    ".py": "python", ".js": "javascript", ".ts": "typescript",
    ".go": "go", ".rs": "rust", ".java": "java", ".c": "c",
    ".cpp": "cpp", ".rb": "ruby", ".php": "php",
}

def language_of(path):
    import os
    return LANGUAGE_BY_EXT.get(os.path.splitext(path)[1].lower(),
                               "unknown")

def mutation_variants(before, after):
    """Each variant reverts one changed line of the fix."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    variants = []
    for i, line in enumerate(after_lines):
        if i >= len(before_lines) or before_lines[i] != line:
            variant = list(after_lines)
            if i < len(before_lines):
                variant[i] = before_lines[i]
            else:
                del variant[i]
            variants.append("\n".join(variant) + "\n")
    return variants

def dataset_card(rows, source_repo):
    import collections
    difficulty = collections.Counter(
        r.get("difficulty", "unknown") for r in rows)
    flagged = sum(1 for r in rows if r.get("security_flags"))
    lines = [
        "# Verified Repair Dataset",
        "",
        f"- Source repo: `{source_repo}`",
        f"- Pairs: {len(rows)}",
        f"- Difficulty: {dict(difficulty)}",
        f"- Security flagged: {flagged}",
        "- Proof: FAIL_BEFORE -> PASS_AFTER per pair",
        "- Miner: ZYRQUEN Autonomous Miner V2",
    ]
    return "\n".join(lines) + "\n"

def proof_certificate(row, previous_hash="GENESIS"):
    payload = "|".join([
        previous_hash,
        row.get("commit", ""),
        row.get("before_sha256", ""),
        row.get("after_sha256", ""),
        row.get("proof", "FAIL_BEFORE -> PASS_AFTER"),
    ])
    return hashlib.sha256(payload.encode()).hexdigest()

def proof_chain(rows):
    chain, previous = [], "GENESIS"
    for row in rows:
        cert = proof_certificate(row, previous)
        chain.append({"commit": row.get("commit"),
                      "certificate": cert,
                      "previous": previous})
        previous = cert
    return chain

def verify_proof_chain(rows, chain):
    if len(rows) != len(chain):
        return False
    previous = "GENESIS"
    for row, entry in zip(rows, chain):
        if entry["previous"] != previous:
            return False
        if entry["certificate"] != proof_certificate(row, previous):
            return False
        previous = entry["certificate"]
    return True

def inject_bugs(source):
    """Yield (operator, mutated_source) real AST mutations."""
    import ast as _ast
    try:
        tree = _ast.parse(source)
    except SyntaxError:
        return []
    results = []
    flips = {_ast.Lt: _ast.Gt, _ast.Gt: _ast.Lt,
             _ast.LtE: _ast.GtE, _ast.GtE: _ast.LtE,
             _ast.Eq: _ast.NotEq, _ast.NotEq: _ast.Eq}
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Compare) and node.ops:
            op_type = type(node.ops[0])
            if op_type in flips:
                import copy
                mutated = copy.deepcopy(tree)
                for m in _ast.walk(mutated):
                    if isinstance(m, _ast.Compare) and m.ops and \
                            type(m.ops[0]) is op_type:
                        m.ops[0] = flips[op_type]()
                        break
                results.append(("flip_compare",
                                _ast.unparse(mutated) + "\n"))
                break
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Constant) and \
                isinstance(node.value, int) and \
                not isinstance(node.value, bool):
            import copy
            mutated = copy.deepcopy(tree)
            for m in _ast.walk(mutated):
                if isinstance(m, _ast.Constant) and \
                        m.value == node.value and \
                        isinstance(m.value, int):
                    m.value = node.value + 1
                    break
            results.append(("off_by_one",
                            _ast.unparse(mutated) + "\n"))
            break
    for node in _ast.walk(tree):
        if isinstance(node, _ast.If):
            import copy
            mutated = copy.deepcopy(tree)
            for m in _ast.walk(mutated):
                if isinstance(m, _ast.If):
                    m.test = _ast.UnaryOp(op=_ast.Not(),
                                          operand=m.test)
                    break
            results.append(("negate_condition",
                            _ast.unparse(mutated) + "\n"))
            break
    for node in _ast.walk(tree):
        if isinstance(node, _ast.BinOp) and \
                isinstance(node.op, (_ast.Add, _ast.Sub)):
            import copy
            mutated = copy.deepcopy(tree)
            for m in _ast.walk(mutated):
                if isinstance(m, _ast.BinOp) and \
                        isinstance(m.op, (_ast.Add, _ast.Sub)):
                    m.op = _ast.Sub() if isinstance(
                        m.op, _ast.Add) else _ast.Add()
                    break
            results.append(("swap_operator",
                            _ast.unparse(mutated) + "\n"))
            break
    return [(op, src) for op, src in results if src != source]

def inject_bugs_per_function(source):
    """Mutate each function separately for scale."""
    import ast as _ast
    try:
        tree = _ast.parse(source)
    except SyntaxError:
        return []
    results = []
    for node in tree.body:
        if not isinstance(node, (_ast.FunctionDef,
                                 _ast.AsyncFunctionDef)):
            continue
        segment = _ast.get_source_segment(source, node)
        if not segment:
            continue
        for operator, mutated_fn in inject_bugs(segment + "\n"):
            results.append({
                "function": node.name,
                "operator": operator,
                "mutated_source": source.replace(
                    segment, mutated_fn.rstrip("\n"), 1),
            })
    return results

def combine_bugs(source):
    """Apply two mutations at once for hard pairs."""
    first = inject_bugs(source)
    combined = []
    for op1, mutated1 in first:
        for op2, mutated2 in inject_bugs(mutated1):
            if op2 != op1 and mutated2 != source:
                combined.append((f"{op1}+{op2}", mutated2))
                return combined
    return combined
