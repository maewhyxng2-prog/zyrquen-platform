from __future__ import annotations

import json

import torch

from python_core.zyrquen_800m.checkpoint_io import (
    atomic_copy_verified,
    atomic_torch_save,
    atomic_write_json,
    sha256_file,
)


def test_atomic_torch_save_writes_loadable_checkpoint(tmp_path):
    target = tmp_path / "nested" / "checkpoint.pt"
    result = atomic_torch_save({"epoch": 3, "weights": torch.tensor([1.0, 2.0])}, target)
    loaded = torch.load(target, map_location="cpu", weights_only=False)
    assert loaded["epoch"] == 3
    assert loaded["weights"].tolist() == [1.0, 2.0]
    assert result["size_bytes"] == target.stat().st_size
    assert result["sha256"] == sha256_file(target)
    assert not target.with_name(target.name + ".tmp").exists()


def test_atomic_json_is_valid_and_hashed(tmp_path):
    target = tmp_path / "report.json"
    result = atomic_write_json({"status": "TRAINED", "epoch": 3}, target)
    assert json.loads(target.read_text(encoding="utf-8"))["epoch"] == 3
    assert result["sha256"] == sha256_file(target)
    assert not target.with_name(target.name + ".tmp").exists()



def test_atomic_copy_verified_reads_back_matching_bytes(tmp_path):
    source = tmp_path / "source.pt"
    destination = tmp_path / "drive" / "recovery.pt"
    torch.save({"epoch": 4, "weights": torch.arange(16)}, source)
    result = atomic_copy_verified(source, destination)
    assert result["status"] == "BACKED_UP_VERIFIED"
    assert result["size_bytes"] == source.stat().st_size == destination.stat().st_size
    assert result["sha256"] == sha256_file(source) == sha256_file(destination)
    assert torch.load(destination, map_location="cpu", weights_only=False)["epoch"] == 4
    assert not destination.with_name(destination.name + ".tmp").exists()
