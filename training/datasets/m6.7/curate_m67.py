"""Execute ZYRQUEN M6.7 continuous acquisition batch (+96 -> 2,600 cumulative)."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE.parent
TRAINING_DIR = DATASETS_DIR.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import batch_engine
import data_m67
import sources_registry_m67

BASELINES = {
    "m52": TRAINING_DIR / "evidence" / "SHA256SUMS.txt",
    "m53": DATASETS_DIR / "m5.3" / "outputs" / "SHA256SUMS.txt",
    "m531": DATASETS_DIR / "m5.3.1" / "outputs" / "SHA256SUMS.txt",
    "m54": DATASETS_DIR / "m5.4" / "outputs" / "SHA256SUMS.txt",
    "m55": DATASETS_DIR / "m5.5" / "outputs" / "SHA256SUMS.txt",
    "m56": DATASETS_DIR / "m5.6" / "outputs" / "SHA256SUMS.txt",
    "m60": DATASETS_DIR / "m6.0" / "SHA256SUMS",
    "m61": DATASETS_DIR / "m6.1" / "SHA256SUMS",
    "m62": DATASETS_DIR / "m6.2" / "SHA256SUMS",
    "m63": DATASETS_DIR / "m6.3" / "SHA256SUMS",
    "m64": DATASETS_DIR / "m6.4" / "SHA256SUMS",
    "m65": DATASETS_DIR / "m6.5" / "SHA256SUMS",
    "m66": DATASETS_DIR / "m6.6" / "SHA256SUMS",
}

if __name__ == "__main__":
    raise SystemExit(batch_engine.execute_batch(
        here=HERE, milestone="M6.7", task_prefix="m67_", next_milestone="M6.8",
        prev_dir=DATASETS_DIR / "m6.6",
        prev_baseline_names=["m5.2", "m5.3", "m5.3.1", "m5.4", "m5.5", "m5.6", "m6.0", "m6.1", "m6.2", "m6.3", "m6.4", "m6.5", "m6.6"],
        baselines=BASELINES, sources=sources_registry_m67.SOURCES,
        quarantined_sources=sources_registry_m67.QUARANTINED_SOURCES,
        candidates=data_m67.CANDIDATES,
        deliberate_failed=data_m67.DELIBERATE_FAILED,
        deliberate_unverified=data_m67.DELIBERATE_UNVERIFIED,
        deliberate_quarantined=data_m67.DELIBERATE_QUARANTINED,
        fresh_standards_count=12, seed=67, replay_max=420,
        expected_new=96, expected_cum=2600,
    ))
