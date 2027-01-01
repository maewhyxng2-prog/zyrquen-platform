import collections
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

print("READINESS_ONLY_NO_TRAINING", flush=True)

import torch

print("TORCH", torch.__version__, flush=True)
print("CUDA_AVAILABLE", torch.cuda.is_available(), flush=True)
if not torch.cuda.is_available():
    raise SystemExit("READINESS_FAIL_NO_GPU")

gpu = torch.cuda.get_device_properties(0)
print("GPU", gpu.name, round(gpu.total_memory / 1024**3, 2), "GB", flush=True)

from google.colab import drive
drive.mount("/content/drive")

failures = []
checks = {}

ckpt_path = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/ZYRQUEN_ONE.pt")
expected_size = 794563684
expected_sha = "3e200fb49ef420a5022a4846e0551f8c034046aa04d492980f62c222d1e233e8"
print("CHECKPOINT_PATH", ckpt_path, flush=True)
print("CHECKPOINT_EXISTS", ckpt_path.exists(), flush=True)

if not ckpt_path.exists():
    failures.append("checkpoint_missing")
    checks["checkpoint_size"] = False
    checks["checkpoint_sha256"] = False
else:
    size = ckpt_path.stat().st_size
    print("CHECKPOINT_SIZE", size, "EXPECTED", expected_size, flush=True)
    checks["checkpoint_size"] = size == expected_size
    if not checks["checkpoint_size"]:
        failures.append("checkpoint_size_mismatch")

    h = hashlib.sha256()
    with ckpt_path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    sha = h.hexdigest()
    print("CHECKPOINT_SHA256", sha, flush=True)
    print("EXPECTED_SHA256  ", expected_sha, flush=True)
    checks["checkpoint_sha256"] = sha == expected_sha
    if not checks["checkpoint_sha256"]:
        failures.append("checkpoint_sha256_mismatch")

repo = Path("/content/zyrquen_readiness_repo")
branch = "feat/m44-from-zip-20261229"
if (repo / ".git").exists():
    subprocess.run(["git", "-C", str(repo), "fetch", "--depth", "1", "origin", branch], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-f", "FETCH_HEAD"], check=True)
else:
    subprocess.run([
        "git", "clone", "--depth", "1", "--branch", branch,
        "https://github.com/maewhyxng2-prog/zyrquen-platform.git", str(repo)
    ], check=True)

head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
print("REPO_HEAD", head, flush=True)
print("DATASET_BASE_COMMIT", "1c2d6df", flush=True)
checks["repo_head_present"] = bool(head)
if not checks["repo_head_present"]:
    failures.append("repo_head_missing")

data_dir = repo / "data" / "code_repair_v1"
manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


train = load_jsonl(data_dir / "train.jsonl")
validation = load_jsonl(data_dir / "validation.jsonl")
all_records = train + validation

print("DATASET_TOTAL", len(all_records), flush=True)
print("DATASET_TRAIN", len(train), flush=True)
print("DATASET_VALIDATION", len(validation), flush=True)
print("MANIFEST", manifest["total"], manifest["train"], manifest["validation"], flush=True)

checks["dataset_counts"] = (
    len(all_records) == 2000 and len(train) == 1700 and len(validation) == 300
    and manifest["total"] == 2000 and manifest["train"] == 1700 and manifest["validation"] == 300
)
if not checks["dataset_counts"]:
    failures.append("dataset_count_mismatch")

train_sha = file_sha(data_dir / "train.jsonl")
validation_sha = file_sha(data_dir / "validation.jsonl")
print("TRAIN_SHA256", train_sha, flush=True)
print("VALIDATION_SHA256", validation_sha, flush=True)
checks["dataset_hashes"] = (
    train_sha == manifest.get("train_sha256")
    and validation_sha == manifest.get("validation_sha256")
)
if not checks["dataset_hashes"]:
    failures.append("dataset_hash_mismatch")

expected_categories = {
    "bug_repair": 500,
    "specification": 400,
    "root_cause": 300,
    "edge_cases": 300,
    "regression": 200,
    "refactoring": 200,
    "repository": 100,
}
categories = dict(collections.Counter(r["category"] for r in all_records))
output_types = dict(collections.Counter(r["output_type"] for r in all_records))
print("CATEGORIES", categories, flush=True)
print("OUTPUT_TYPES", output_types, flush=True)
checks["categories"] = categories == expected_categories
if not checks["categories"]:
    failures.append("category_count_mismatch")

train_prompts = {r["prompt"] for r in train}
validation_prompts = {r["prompt"] for r in validation}
overlap = len(train_prompts & validation_prompts)
duplicates = len(all_records) - len(train_prompts | validation_prompts)
print("PROMPT_DUPLICATES", duplicates, flush=True)
print("TRAIN_VALIDATION_OVERLAP", overlap, flush=True)
checks["prompt_leakage"] = duplicates == 0 and overlap == 0
if not checks["prompt_leakage"]:
    failures.append("prompt_leakage")

lengths = [
    len((r["prompt"] + "\n\n" + r["target"]).encode("utf-8")) + 2
    for r in all_records
]
print("MAX_SEQUENCE_BYTES_WITH_SPECIAL", max(lengths), flush=True)
print("OVER_2048", sum(x > 2048 for x in lengths), flush=True)
checks["sequence_length"] = max(lengths) <= 2048
if not checks["sequence_length"]:
    failures.append("sequence_too_long")

sample_prompt = train[0]["prompt"]
encoded = [256] + list(sample_prompt.encode("utf-8")) + [257]
decoded = bytes(encoded[1:-1]).decode("utf-8")
print("TOKENIZER_VOCAB", 258, "START", encoded[0], "END", encoded[-1], flush=True)
print("TOKENIZER_ROUNDTRIP", decoded == sample_prompt, flush=True)
checks["tokenizer"] = encoded[0] == 256 and encoded[-1] == 257 and decoded == sample_prompt
if not checks["tokenizer"]:
    failures.append("tokenizer_mismatch")

sys.path.insert(0, str(repo / "python_core"))
from code_repair_evaluator import FOUNDATION_TASKS, checkpoint_gate

print("FOUNDATION_TASKS", len(FOUNDATION_TASKS), flush=True)
checks["evaluator"] = len(FOUNDATION_TASKS) == 6 and callable(checkpoint_gate)
if not checks["evaluator"]:
    failures.append("evaluator_mismatch")

checks["checkpoint_structure"] = False
if ckpt_path.exists() and checks["checkpoint_sha256"]:
    try:
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    except TypeError:
        ckpt = torch.load(ckpt_path, map_location="cpu")

    print("CHECKPOINT_TYPE", type(ckpt).__name__, flush=True)
    if isinstance(ckpt, dict):
        print("CHECKPOINT_KEYS", list(ckpt.keys())[:30], flush=True)
        for key in ["epoch", "step", "global_step", "best_epoch"]:
            if key in ckpt:
                print("CHECKPOINT_META", key, ckpt[key], flush=True)

    config = None
    if isinstance(ckpt, dict):
        for key in ["config", "model_config", "cfg", "args"]:
            if key in ckpt:
                config = ckpt[key]
                break
    if config is not None and not isinstance(config, dict):
        config = vars(config) if hasattr(config, "__dict__") else {"raw": str(config)}
    print("CHECKPOINT_CONFIG", config, flush=True)

    state = None
    if isinstance(ckpt, dict):
        for key in ["model", "state_dict", "model_state_dict", "net", "network"]:
            value = ckpt.get(key)
            if isinstance(value, dict) and value and all(torch.is_tensor(v) for v in value.values()):
                state = value
                print("STATE_DICT_KEY", key, flush=True)
                break
        if state is None and ckpt and all(torch.is_tensor(v) for v in ckpt.values()):
            state = ckpt
            print("STATE_DICT_KEY", "root", flush=True)

    if state is None:
        failures.append("state_dict_not_found")
    else:
        tensor_total = sum(v.numel() for v in state.values())
        print("STATE_TENSORS", len(state), flush=True)
        print("STATE_TENSOR_TOTAL", tensor_total, "EXPECTED_PARAMS", 198620928, flush=True)

        embedding_candidates = [
            (k, tuple(v.shape)) for k, v in state.items()
            if v.ndim == 2 and ("embed" in k.lower() or "wte" in k.lower() or "tok" in k.lower())
        ]
        print("EMBEDDING_CANDIDATES", embedding_candidates[:10], flush=True)

        layer_ids = set()
        for key in state:
            match = re.search(r"(?:layers|blocks|h)\.(\d+)\.", key)
            if match:
                layer_ids.add(int(match.group(1)))
        print("INFERRED_LAYERS", len(layer_ids), sorted(layer_ids)[:5], sorted(layer_ids)[-5:], flush=True)

        expected_config = {
            "vocab_size": 258,
            "d_model": 768,
            "n_layers": 28,
            "n_heads": 6,
            "d_ff": 2048,
            "max_seq_len": 2048,
        }
        aliases = {
            "vocab_size": ["vocab_size", "vocab"],
            "d_model": ["d_model", "n_embd", "hidden_size"],
            "n_layers": ["n_layers", "n_layer", "num_layers"],
            "n_heads": ["n_heads", "n_head", "num_heads"],
            "d_ff": ["d_ff", "ffn_dim", "intermediate_size"],
            "max_seq_len": ["max_seq_len", "block_size", "context_length", "max_len"],
        }
        config_ok = True
        if isinstance(config, dict):
            for name, expected in expected_config.items():
                found = [config[a] for a in aliases[name] if a in config]
                if found and found[0] != expected:
                    config_ok = False
                    print("CONFIG_MISMATCH", name, found[0], "EXPECTED", expected, flush=True)

        embedding_ok = any(shape == (258, 768) for _, shape in embedding_candidates)
        checks["checkpoint_structure"] = (
            tensor_total == 198620928 and embedding_ok and len(layer_ids) == 28 and config_ok
        )
        if not checks["checkpoint_structure"]:
            failures.append("checkpoint_structure_mismatch")

checks["gpu"] = True
print("READINESS_CHECKS", checks, flush=True)
if failures:
    print("READINESS_FAIL", failures, flush=True)
else:
    print("READINESS_PASS", flush=True)
print("NO_TRAINING_STARTED", flush=True)
