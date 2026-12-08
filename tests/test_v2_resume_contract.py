from __future__ import annotations

import copy
import gzip
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "python_core") not in sys.path:
    sys.path.insert(0, str(ROOT / "python_core"))

from apps.core.native.dataset import SCHEMA
from tools.resume_v2_lab import (
    verify_and_reload,
    validate_resume_training_budget,
    validate_split_text_isolation,
    validate_v11_dataset_isolation,
)
from v2.zyrquen_v2_pure import (
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
)
from v2.zyrquen_v2_trainer import ByteTokenizer


def _tiny_trainer() -> PureContinualTrainerV2:
    tokenizer = ByteTokenizer()
    config = PureZyrquenV2Config(
        vocab_size=tokenizer.vocab_size,
        d_model=8,
        n_heads=2,
        n_layers=1,
        d_ff=16,
        base_seq_len=16,
        max_seq_len=32,
        seed=7,
    )
    model = PureNativeTransformerLMV2(config, backend="pure")
    trainer = PureContinualTrainerV2(model, tokenizer, seed=23)
    trainer.train_steps(["small checkpoint resume example"], steps=1, batch_size=1)
    return trainer


def _write_v11_dataset(
    directory: Path,
    *,
    shared_template: bool = False,
    shared_entity: bool = False,
) -> None:
    directory.mkdir()
    split_records = {
        "train": [{"split": "train", "template_id": "train_t", "input": "ask TR_E001", "target": "TR_E001"}],
        "validation": [{"split": "validation", "template_id": "validation_t", "input": "ask VA_E001", "target": "VA_E001"}],
        "unseen": [{"split": "unseen", "template_id": "unseen_t", "input": "ask UN_E001", "target": "UN_E001"}],
        "ood": [{
            "split": "ood",
            "template_id": "train_t" if shared_template else "ood_t",
            "input": "ask TR_E001" if shared_entity else "ask OO_E001",
            "target": "OO_E001",
        }],
    }
    files = {}
    hashes = []
    for split, records in split_records.items():
        path = directory / f"{split}.jsonl"
        content = "".join(
            json.dumps(record, ensure_ascii=False) + "\n" for record in records
        ).encode("utf-8")
        path.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        files[path.name] = {"path": path.name, "sha256": digest}
        hashes.append(digest)
    manifest = {
        "schema": SCHEMA,
        "dataset": "nagi_v11",
        "version": "test",
        "files": files,
        "content_sha256": hashlib.sha256("".join(hashes).encode("utf-8")).hexdigest(),
    }
    (directory / "manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )


def test_v2_checkpoint_roundtrip_restores_weights_optimizer_step_and_rng(tmp_path):
    trainer = _tiny_trainer()
    expected_params = copy.deepcopy(trainer.model.params)
    expected_m = copy.deepcopy(trainer.m_state)
    expected_v = copy.deepcopy(trainer.v_state)
    expected_step = trainer.global_step
    expected_rng_state = trainer.rng.getstate()
    try:
        import torch
    except ImportError:
        torch = None
    expected_torch_rng = torch.get_rng_state().clone() if torch is not None else None
    checkpoint = tmp_path / "tiny_step1.json.gz"
    trainer.save_checkpoint(checkpoint)

    restored = PureContinualTrainerV2.load_checkpoint(
        checkpoint, ByteTokenizer(), backend="pure"
    )

    assert restored.model.params == expected_params
    assert restored.m_state == expected_m
    assert restored.v_state == expected_v
    assert restored.global_step == expected_step
    assert restored.rng.getstate() == expected_rng_state
    assert restored.optimizer_resume_info["optimizer_state_complete"] is True
    assert restored.optimizer_resume_info["python_rng_state_restored"] is True
    if expected_torch_rng is not None:
        assert restored.optimizer_resume_info["torch_rng_state_restored"] is True
        assert torch.equal(torch.get_rng_state(), expected_torch_rng)

    verification = verify_and_reload(checkpoint, backend="pure")
    assert verification["global_step"] == expected_step
    assert verification["optimizer_resume_info"]["optimizer_state_complete"] is True


def test_v2_resume_rejects_checkpoint_without_optimizer_state(tmp_path):
    trainer = _tiny_trainer()
    checkpoint = tmp_path / "tiny_step1.json.gz"
    trainer.save_checkpoint(checkpoint)
    with gzip.open(checkpoint, "rt", encoding="utf-8") as handle:
        payload = json.load(handle)
    payload.pop("m_state")
    payload.pop("v_state")
    with gzip.open(checkpoint, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle)

    with pytest.raises(ValueError, match="optimizer state missing"):
        PureContinualTrainerV2.load_checkpoint(
            checkpoint, ByteTokenizer(), backend="pure", resume_optimizer=True
        )


@pytest.mark.parametrize(
    "values",
    [
        {"parameter_count": 5_000_001, "max_sequence_tokens": 64, "batch_size": 4, "additional_steps": 1, "chunk_steps": 1},
        {"parameter_count": 100, "max_sequence_tokens": 257, "batch_size": 4, "additional_steps": 1, "chunk_steps": 1},
        {"parameter_count": 100, "max_sequence_tokens": 64, "batch_size": 5, "additional_steps": 1, "chunk_steps": 1},
        {"parameter_count": 100, "max_sequence_tokens": 64, "batch_size": 4, "additional_steps": 501, "chunk_steps": 1},
    ],
)
def test_resume_training_budget_rejects_exceeded_caps(values):
    with pytest.raises(ValueError):
        validate_resume_training_budget(**values)


def test_resume_training_budget_accepts_exact_caps():
    validate_resume_training_budget(
        parameter_count=5_000_000,
        max_sequence_tokens=256,
        batch_size=4,
        additional_steps=500,
        chunk_steps=500,
    )


def test_split_text_isolation_rejects_normalized_overlap():
    with pytest.raises(ValueError, match="normalized text overlap"):
        validate_split_text_isolation(
            ["A  held-out   example"],
            {"validation": ["a held-out example"]},
        )


def test_v11_isolation_checks_template_overlap(tmp_path):
    clean_dir = tmp_path / "clean"
    _write_v11_dataset(clean_dir)
    result = validate_v11_dataset_isolation(clean_dir)
    assert result["split_counts"] == {
        "train": 1,
        "validation": 1,
        "unseen": 1,
        "ood": 1,
    }
    assert result["pair_count"] == 6

    template_leak_dir = tmp_path / "template-leak"
    _write_v11_dataset(template_leak_dir, shared_template=True)
    with pytest.raises(ValueError, match="NAGI V11 split isolation failed"):
        validate_v11_dataset_isolation(template_leak_dir)


def test_v11_isolation_checks_entity_overlap(tmp_path):
    dataset_dir = tmp_path / "entity-leak"
    _write_v11_dataset(dataset_dir, shared_entity=True)
    with pytest.raises(ValueError, match="V11 dataset leakage detected"):
        validate_v11_dataset_isolation(dataset_dir)


def test_v11_data_adapter_checks_template_and_manifest_integrity(tmp_path):
    from apps.core.native.dataset_v11 import DataAdapter, DatasetLeakageError

    clean_dir = tmp_path / "clean-adapter"
    _write_v11_dataset(clean_dir)
    splits, report = DataAdapter(clean_dir, verify_on_init=True).prepare_splits()
    assert tuple(splits.keys()) == ("train", "validation", "unseen", "ood")
    assert report.passed is True

    tpl_dir = tmp_path / "tpl-leak"
    _write_v11_dataset(tpl_dir, shared_template=True)
    tpl_report = DataAdapter(tpl_dir).detect_leakage()
    assert tpl_report.passed is False
    assert any(v.startswith("template_leakage:") for v in tpl_report.violations)
    with pytest.raises(DatasetLeakageError):
        DataAdapter(tpl_dir).validate_no_leakage()

    tamper_dir = tmp_path / "tamper-manifest"
    _write_v11_dataset(tamper_dir)
    manifest = json.loads((tamper_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["train.jsonl"]["sha256"] = "0" * 64
    (tamper_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        DataAdapter(tamper_dir).verify_manifest()


def test_resume_training_budget_allows_cuda_target_step_30056_without_loosening_cpu():
    validate_resume_training_budget(
        parameter_count=24_024,
        max_sequence_tokens=1099,
        batch_size=2,
        additional_steps=20_000,
        chunk_steps=50,
        backend="cuda",
    )
    with pytest.raises(ValueError, match="sequence length"):
        validate_resume_training_budget(
            parameter_count=24_024,
            max_sequence_tokens=2049,
            batch_size=2,
            additional_steps=20_000,
            chunk_steps=50,
            backend="cuda",
        )
    with pytest.raises(ValueError, match="sequence length"):
        validate_resume_training_budget(
            parameter_count=24_024,
            max_sequence_tokens=257,
            batch_size=2,
            additional_steps=1,
            chunk_steps=1,
            backend="pure",
        )
    with pytest.raises(ValueError, match="new steps"):
        validate_resume_training_budget(
            parameter_count=24_024,
            max_sequence_tokens=256,
            batch_size=2,
            additional_steps=20_000,
            chunk_steps=50,
            backend="pure",
        )


def test_resume_v2_lab_cuda_property_and_log_file_handling(tmp_path):
    from pathlib import Path
    import tools.resume_v2_lab as rvl

    runner_src = Path(rvl.__file__).read_text(encoding="utf-8")
    assert "is_cuda_backend(" not in runner_src

    ckpt = Path(__file__).resolve().parent.parent / "resume_10056/CHECKPOINT_10056/v2_exp_from10026_step10056.json.gz"
    out_dir = tmp_path / "run_out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "runner_console.log").write_text("console log\n", encoding="utf-8")

    rc = rvl.main([
        "--checkpoint", str(ckpt),
        "--out-dir", str(out_dir),
        "--backend", "pure",
        "--verify-only",
    ])
    assert rc == 0

    (out_dir / "corrupt_step99999.json.gz").write_bytes(b"corrupt")
    rc_bad = rvl.main([
        "--checkpoint", str(ckpt),
        "--out-dir", str(out_dir),
        "--backend", "pure",
        "--verify-only",
    ])
    assert rc_bad == 2

