import json, math, sys
from pathlib import Path
import numpy as np

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
weights = Path.home() / "zyrquen_termux/weights/zyrquen_fp16.npz"
prompt = "def add(a, b):\n    return a + b\n\n"
ids = [256] + list(prompt.encode("utf-8"))
T, H, D, CAP = len(ids), 6, 128, 64
p = "layers.0."

with np.load(weights) as z:
    w = {k: z[k].astype(np.float32) for k in z.files
         if k == "token_embedding.weight" or k.startswith(p)}

def norm(x, weight):
    return x / np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + 1e-5) * weight

def silu(x):
    out = np.empty_like(x)
    pos = x >= 0
    out[pos] = x[pos] / (1.0 + np.exp(-x[pos]))
    e = np.exp(x[~pos])
    out[~pos] = x[~pos] * e / (1.0 + e)
    return out

def softmax(x):
    x = x - np.max(x, axis=-1, keepdims=True)
    e = np.exp(x)
    return e / np.sum(e, axis=-1, keepdims=True)

inv = 10000.0 ** (-np.arange(0, D, 2, dtype=np.float32) / D)
freqs = np.outer(np.arange(2048, dtype=np.float32), inv)
cos_all = np.cos(freqs).astype(np.float32)
sin_all = np.sin(freqs).astype(np.float32)
cos, sin = cos_all[:T].copy(), sin_all[:T].copy()

def rope(t):
    pairs = t.reshape(T, H, -1, 2)
    even, odd = pairs[..., 0], pairs[..., 1]
    out = np.empty_like(t)
    op = out.reshape(T, H, -1, 2)
    op[..., 0] = even * cos[:, None, :] - odd * sin[:, None, :]
    op[..., 1] = odd * cos[:, None, :] + even * sin[:, None, :]
    return out

x = w["token_embedding.weight"][ids].copy()
h = norm(x, w[p + "norm1.weight"])
q_raw = (h @ w[p + "attn.q.weight"].T).reshape(T, H, D)
k_raw = (h @ w[p + "attn.k.weight"].T).reshape(T, H, D)
v = (h @ w[p + "attn.v.weight"].T).reshape(T, H, D)
q_rope, k_rope = rope(q_raw), rope(k_raw)

kc = np.zeros((H, CAP, D), dtype=np.float32)
vc = np.zeros((H, CAP, D), dtype=np.float32)
kc[:, :T] = k_rope.transpose(1, 0, 2)
vc[:, :T] = v.transpose(1, 0, 2)

scores = np.matmul(q_rope.transpose(1, 0, 2),
                   kc[:, :T].transpose(0, 2, 1)) / math.sqrt(D)
scores[:, np.triu(np.ones((T, T), dtype=bool), 1)] = -1e30
attn = np.matmul(softmax(scores), vc[:, :T]).transpose(1, 0, 2).reshape(T, 768)
x1 = x + attn @ w[p + "attn.o.weight"].T
h2 = norm(x1, w[p + "norm2.weight"])
gate = h2 @ w[p + "mlp.gate.weight"].T
up = h2 @ w[p + "mlp.up.weight"].T
act = silu(gate) * up
x2 = x1 + act @ w[p + "mlp.down.weight"].T

arrays = {
    "q_raw": q_raw, "k_raw": k_raw, "v": v,
    "cos": cos, "sin": sin,
    "q_rope": q_rope, "k_rope": k_rope,
    "kc": kc, "vc": vc, "attn": attn,
    "x": x, "h": h, "x1": x1, "h2": h2,
    "gate": gate, "up": up, "act": act, "x2": x2,
}
for name, a in arrays.items():
    np.ascontiguousarray(a, dtype="<f4").tofile(out / f"{name}.bin")

manifest = {
    "prompt": prompt, "ids": ids, "T": T, "heads": H,
    "head_dim": D, "capacity": CAP,
    "rope": "interleaved even/odd, base 10000",
    "cache_layout": "[head, capacity, head_dim]",
    "norms": {k: float(np.linalg.norm(a)) for k, a in arrays.items()},
}
(out / "manifest.json").write_text(json.dumps(manifest, indent=2))
print("SEQ_REF_OK", "T", T, "ids", ids)
print("SEQ_REF_NORMS", {k: round(v, 6) for k, v in manifest["norms"].items()})
