"""Low-memory architecture audit; constructs parameters on PyTorch's meta device."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import torch
from python_core.zyrquen_800m.model import Zyrquen800M, Zyrquen800MConfig

cfg = Zyrquen800MConfig()
with torch.device("meta"):
    model = Zyrquen800M(cfg)

count = model.parameter_count()
expected = 800_401_408
print("CONFIG:", cfg)
print("PARAMETERS:", f"{count:,}")
print("EXPECTED:", f"{expected:,}")
print("MATCH:", count == expected)
print("FP32_WEIGHTS_GB:", round(count * 4 / 1e9, 3))
print("BF16_WEIGHTS_GB:", round(count * 2 / 1e9, 3))
assert count == expected, f"parameter mismatch: {count} != {expected}"
print("ARCHITECTURE_AUDIT: PASS")
