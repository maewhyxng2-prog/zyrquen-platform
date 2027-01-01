import hashlib
import sys
from pathlib import Path
import numpy as np

ref_dir = Path(sys.argv[1])
w32 = np.fromfile(ref_dir / "weights.bin", dtype=np.float32)
assert w32.size == 7077888, w32.size
w16 = w32.astype(np.float16)
roundtrip = w16.astype(np.float32)
assert np.array_equal(roundtrip, w32), "FP16_ROUNDTRIP_MISMATCH"
out = ref_dir / "weights_fp16.bin"
w16.tofile(out)
print("FP16_WEIGHTS_FLOATS", w16.size)
print("FP16_WEIGHTS_BYTES", out.stat().st_size)
print("FP16_WEIGHTS_SHA256", hashlib.sha256(out.read_bytes()).hexdigest())
print("FP16_ROUNDTRIP_EXACT_OK")
