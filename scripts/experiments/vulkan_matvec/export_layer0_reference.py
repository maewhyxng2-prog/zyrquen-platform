import hashlib, json, math, sys
from pathlib import Path
import numpy as np

npz_path, out_dir = sys.argv[1], Path(sys.argv[2])
out_dir.mkdir(parents=True, exist_ok=True)
z = np.load(npz_path)
def get(k): return z[k].astype(np.float32)
def norm(x, w): return x / np.sqrt(np.mean(x * x) + 1e-5) * w
def silu(x):
    out = np.empty_like(x)
    p = x >= 0
    out[p] = x[p] / (1.0 + np.exp(-x[p]))
    e = np.exp(x[~p])
    out[~p] = x[~p] * e / (1.0 + e)
    return out

emb = get("token_embedding.weight")
p = "layers.0."
norm1_w, norm2_w = get(p + "norm1.weight"), get(p + "norm2.weight")
wq, wk, wv, wo = (get(p + f"attn.{n}.weight") for n in "qkvo")
wgate, wup, wdown = get(p + "mlp.gate.weight"), get(p + "mlp.up.weight"), get(p + "mlp.down.weight")
assert emb.shape == (258, 768) and wq.shape == (768, 768)
assert wgate.shape == (2048, 768) and wdown.shape == (768, 2048)

x = emb[256].copy()
h1 = norm(x, norm1_w)
q, k, v = h1 @ wq.T, h1 @ wk.T, h1 @ wv.T
qh, kh, vh = q.reshape(6, 128), k.reshape(6, 128), v.reshape(6, 128)
scores = np.sum(qh * kh, axis=1) / math.sqrt(128)
y = vh.reshape(768).copy()
attn = y @ wo.T
x1 = x + attn
h2 = norm(x1, norm2_w)
gate, up = h2 @ wgate.T, h2 @ wup.T
act = silu(gate) * up
down = act @ wdown.T
x2 = x1 + down

arrays = {
    "x": x, "norm1_w": norm1_w, "h1": h1, "q": q, "k": k, "v": v,
    "y": y, "attn": attn, "x1": x1, "norm2_w": norm2_w, "h2": h2,
    "gate": gate, "up": up, "act": act, "down": down, "x2": x2,
}
stats = {}
for name, a in arrays.items():
    a.astype(np.float32).tofile(out_dir / f"{name}.bin")
    stats[name] = {
        "shape": list(a.shape), "mean": float(a.mean()), "std": float(a.std()),
        "min": float(a.min()), "max": float(a.max()),
        "sha256": hashlib.sha256(a.astype(np.float32).tobytes()).hexdigest(),
    }
    print("REF", name, a.shape, "mean=%.6f std=%.6f min=%.6f max=%.6f" %
          (a.mean(), a.std(), a.min(), a.max()))
weights = np.concatenate([wq.ravel(), wk.ravel(), wv.ravel(), wo.ravel(),
                          wgate.ravel(), wup.ravel(), wdown.ravel()])
assert weights.size == 7077888
weights.astype(np.float32).tofile(out_dir / "weights.bin")
manifest = {
    "source_npz": npz_path, "token": 256, "position": 0,
    "scope": "real layer0 weights, RoPE identity at pos0, single-token attention",
    "weight_offsets_floats": {"q": 0, "k": 589824, "v": 1179648, "o": 1769472,
                              "gate": 2359296, "up": 3932160, "down": 5505024},
    "scores_pos0": scores.tolist(), "stats": stats,
}
(out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
print("WEIGHTS_FLOATS", weights.size, "BYTES", weights.size * 4)
print("SCORES_POS0", scores.tolist())
print("X2_SHA256", stats["x2"]["sha256"])
print("EXPORT_OK", out_dir)
