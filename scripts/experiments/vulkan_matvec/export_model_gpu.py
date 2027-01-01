import sys
from pathlib import Path
import numpy as np

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
weights = Path.home() / "zyrquen_termux/weights/zyrquen_fp16.npz"
ids = [256,100,101,102,32,97,100,100,40,97,44,32,98,41,58,10,
       32,32,32,32,114,101,116,117,114,110,32,97,32,43,32,98,10,10]
with np.load(weights) as z:
    with open(out / "model_weights_fp16.bin", "wb") as f:
        for i in range(28):
            p = f"layers.{i}."
            for suffix in ["attn.q.weight", "attn.k.weight", "attn.v.weight",
                           "attn.o.weight", "mlp.gate.weight", "mlp.up.weight",
                           "mlp.down.weight"]:
                a = z[p + suffix]
                assert a.dtype == np.float16, (p + suffix, a.dtype)
                np.ascontiguousarray(a).tofile(f)
        np.ascontiguousarray(z["lm_head.weight"]).tofile(f)
    norms = []
    for i in range(28):
        norms.append(z[f"layers.{i}.norm1.weight"].astype(np.float32))
        norms.append(z[f"layers.{i}.norm2.weight"].astype(np.float32))
    norms.append(z["final_norm.weight"].astype(np.float32))
    np.concatenate(norms).astype("<f4").tofile(out / "norms.bin")
    z["token_embedding.weight"].astype(np.float32).astype("<f4").tofile(
        out / "embedding_fp32.bin")
print("MODEL_EXPORT_OK", (out / "model_weights_fp16.bin").stat().st_size,
      (out / "norms.bin").stat().st_size,
      (out / "embedding_fp32.bin").stat().st_size)

sys.path.insert(0, str(Path.home() / "zyrquen_termux"))
from zyrquen_numpy import ZyrquenNumpy
model = ZyrquenNumpy(str(weights))
kc = [np.empty((6, 64, 128), dtype=np.float32) for _ in range(28)]
vc = [np.empty((6, 64, 128), dtype=np.float32) for _ in range(28)]
logits = []
for pos, tok in enumerate(ids):
    logits.append(model.step(tok, pos, kc, vc))
logits = np.stack(logits).astype(np.float32)
logits.astype("<f4").tofile(out / "logits_all.bin")
print("LOGITS_REF_OK", logits.shape, "norm", float(np.linalg.norm(logits)))
print("LOGITS_REF_ARGMAX", [int(x) for x in np.argmax(logits, axis=1)])
last = logits[-1]
top = np.argsort(last)[-5:][::-1]
print("LOGITS_REF_LAST_TOP5", [(int(i), float(last[i])) for i in top])
