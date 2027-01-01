import sys
from pathlib import Path
import numpy as np

out = Path(sys.argv[1])
ids = [256,100,101,102,32,97,100,100,40,97,44,32,98,41,58,10,
       32,32,32,32,114,101,116,117,114,110,32,97,32,43,32,98,10,10]
freqs = 1.0 / (10000.0 ** (np.arange(0, 128, 2, dtype=np.float64) / 128.0))
angles = np.outer(np.arange(64, dtype=np.float64), freqs)
np.cos(angles).astype(np.float32).astype("<f4").tofile(out / "cos64.bin")
np.sin(angles).astype(np.float32).astype("<f4").tofile(out / "sin64.bin")
print("COS_SIN_64_OK")

sys.path.insert(0, str(Path.home() / "zyrquen_termux"))
from zyrquen_numpy import ZyrquenNumpy
weights = Path.home() / "zyrquen_termux/weights/zyrquen_fp16.npz"
model = ZyrquenNumpy(str(weights))
kc = [np.empty((6, 64, 128), dtype=np.float32) for _ in range(28)]
vc = [np.empty((6, 64, 128), dtype=np.float32) for _ in range(28)]
logits = None
for pos, tok in enumerate(ids):
    logits = model.step(tok, pos, kc, vc)
gen = []
for next_pos in range(len(ids), 64):
    tok = int(np.argmax(logits))
    gen.append(tok)
    if tok == 257:
        break
    logits = model.step(tok, next_pos, kc, vc)
np.array(gen, dtype=np.int32).astype("<i4").tofile(out / "gen_ref.bin")
text = bytes([t for t in gen if t < 256]).decode("utf-8", errors="replace")
print("GEN_REF_IDS", gen)
print("GEN_REF_TEXT", repr(text))
