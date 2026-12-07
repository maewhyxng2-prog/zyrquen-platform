import ast
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/learn_hard_v4")

EXPECTED_SHA256 = {
    "train": "6aaf2e63c2ce1ebf148884d0b11597425a790c43f295b169edd836319f8e6106",
    "val": "da2564de5708db6aab8fcf2a3e148519e484cfe2613dd924b6140044ec36ae40",
    "unseen": "d41352dba5ebc48faed373d9b57788d60789c84c76806c976cf7dab261f3faf2",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def ast_shape(code: str) -> str | None:
    if not code:
        return None
    try:
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                node.id = "VAR"
            elif isinstance(node, ast.arg):
                node.arg = "ARG"
            elif isinstance(node, ast.Constant):
                node.value = "CONST"
        return ast.dump(tree)
    except SyntaxError:
        return None


def extract_fields(rec: dict, idx: int) -> tuple[str, str, str]:
    rec_id = (
        rec.get("task_id")
        or rec.get("id")
        or rec.get("problem_id")
        or f"__MISSING_ID_{idx}__"
    )
    instruction = (
        rec.get("instruction")
        or rec.get("prompt")
        or rec.get("question")
        or ""
    )
    target = (
        rec.get("fixed")
        or rec.get("target")
        or rec.get("solution")
        or rec.get("code")
        or ""
    )
    return str(rec_id), str(instruction), str(target)


def load_split(split: str) -> dict:
    path = BASE_DIR / f"{split}.jsonl"
    expected = EXPECTED_SHA256[split]
    if not path.exists():
        return {
            "found": False,
            "path": str(path),
            "expected_sha256": expected,
            "actual_sha256": None,
            "sha256_match": None,
            "records": [],
        }

    actual = sha256_file(path)
    records = []
    with path.open("r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            rid, inst, tgt = extract_fields(obj, i)
            records.append(
                {
                    "split": split,
                    "row": i,
                    "task_id": rid,
                    "instruction": inst,
                    "target": tgt,
                    "norm_inst": norm_text(inst),
                    "norm_tgt": norm_text(tgt),
                    "ast_shape": ast_shape(tgt),
                }
            )

    return {
        "found": True,
        "path": str(path),
        "expected_sha256": expected,
        "actual_sha256": actual,
        "sha256_match": (actual == expected),
        "records": records,
    }


def run_read_only_audit() -> dict:
    pre = {s: load_split(s) for s in ("train", "val", "unseen")}

    all_found = all(pre[s]["found"] for s in ("train", "val", "unseen"))
    all_hash_ok = all_found and all(pre[s]["sha256_match"] for s in ("train", "val", "unseen"))

    ids_by_split = {
        s: [r["task_id"] for r in pre[s]["records"]] if pre[s]["found"] else None
        for s in ("train", "val", "unseen")
    }
    id_collisions = None
    if all_found:
        sets = {s: set(ids_by_split[s]) for s in ("train", "val", "unseen")}
        id_collisions = {
            "train_val": sorted(sets["train"] & sets["val"]),
            "train_unseen": sorted(sets["train"] & sets["unseen"]),
            "val_unseen": sorted(sets["val"] & sets["unseen"]),
        }

    pairs = {
        "exact_instruction": [],
        "exact_target": [],
        "normalized_instruction": [],
        "normalized_target": [],
        "ast_structural_equivalence": [],
    }
    self_id_pairs = []

    if all_found:
        train_recs = pre["train"]["records"]
        for other_split in ("val", "unseen"):
            for tr in train_recs:
                for ot in pre[other_split]["records"]:
                    if tr["task_id"] == ot["task_id"]:
                        self_id_pairs.append(
                            {
                                "pair_type": "same_task_id_across_splits",
                                "id_a": tr["task_id"],
                                "id_b": ot["task_id"],
                                "split_a": "train",
                                "split_b": other_split,
                            }
                        )

                    if tr["instruction"] and tr["instruction"] == ot["instruction"]:
                        pairs["exact_instruction"].append((tr, ot))
                    if tr["target"] and tr["target"] == ot["target"]:
                        pairs["exact_target"].append((tr, ot))
                    if tr["norm_inst"] and tr["norm_inst"] == ot["norm_inst"]:
                        pairs["normalized_instruction"].append((tr, ot))
                    if tr["norm_tgt"] and tr["norm_tgt"] == ot["norm_tgt"]:
                        pairs["normalized_target"].append((tr, ot))
                    if tr["ast_shape"] and tr["ast_shape"] == ot["ast_shape"]:
                        pairs["ast_structural_equivalence"].append((tr, ot))

    affected = {"train": set(), "val": set(), "unseen": set()}
    train_deg = defaultdict(set)
    other_deg = defaultdict(set)

    if all_found:
        for cat, plist in pairs.items():
            for a, b in plist:
                key_a = ("train", a["row"], a["task_id"])
                key_b = (b["split"], b["row"], b["task_id"])
                affected["train"].add(key_a)
                affected[b["split"]].add(key_b)
                train_deg[key_a].add(key_b)
                other_deg[key_b].add(key_a)

    many_to_many_count = None
    if all_found:
        t_m2m = sum(1 for v in train_deg.values() if len(v) > 1)
        o_m2m = sum(1 for v in other_deg.values() if len(v) > 1)
        many_to_many_count = {"train_fanout_gt_1": t_m2m, "val_unseen_fanin_gt_1": o_m2m}

    post = {s: load_split(s) for s in ("train", "val", "unseen")}
    unchanged = {
        s: (post[s]["actual_sha256"] == pre[s]["actual_sha256"]) if pre[s]["found"] else None
        for s in ("train", "val", "unseen")
    }

    report = {
        "mode": "READ_ONLY_FORENSIC_ANALYSIS",
        "files_found": {s: pre[s]["found"] for s in ("train", "val", "unseen")},
        "pre_sha256_match": {s: pre[s]["sha256_match"] for s in ("train", "val", "unseen")},
        "post_sha256_unchanged": unchanged,
        "task_1_integrity": {
            "unique_records": {
                s: len(pre[s]["records"]) if pre[s]["found"] else None
                for s in ("train", "val", "unseen")
            },
            "unique_task_ids": {
                s: len(set(ids_by_split[s])) if pre[s]["found"] else None
                for s in ("train", "val", "unseen")
            },
            "id_collisions_across_splits": id_collisions,
            "self_id_pairs_count": len(self_id_pairs) if all_found else None,
            "sample_self_id_pairs": self_id_pairs[:10],
        },
        "task_2_pair_counts": {
            k: len(v) if all_found else None for k, v in pairs.items()
        },
        "task_3_leakage_quantification": {
            "affected_records": {
                s: len(affected[s]) if all_found else None
                for s in ("train", "val", "unseen")
            },
            "many_to_many_degrees": many_to_many_count,
            "confirmed_leakage": None,
            "suspected_leakage": None,
            "unresolved_cases": None,
        },
        "task_4_candidate_split_design": {
            "status": "PLAN_ONLY_NO_FILES_WRITTEN",
            "deduplicate_before_split": True,
            "group_keys": ["logic_family", "ast_structure", "template_id"],
            "estimated_remaining_records": None,
        },
        "verdict": {
            "audit_integrity": "PASS" if all_hash_ok else ("PARTIAL" if all_found else "FAIL"),
            "id_integrity": "UNVERIFIED" if not all_found else ("FAIL" if any(id_collisions.values()) or self_id_pairs else "PASS"),
            "unseen_independence": "UNVERIFIED",
            "training_readiness": "BLOCKED",
        },
    }
    return report


if __name__ == "__main__":
    out = run_read_only_audit()
    print(json.dumps(out, ensure_ascii=False, indent=2))
