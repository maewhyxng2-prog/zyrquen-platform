#!/usr/bin/env python3
"""
ZYRQUEN phone training (Termux, NumPy, no PyTorch).

Full fine-tuning 198.6M params with Adam needs >3.18 GB just for
weights+grad+m+v, more than the phone has free. This trainer instead:
  - freezes layers 0..26 (trunk) and caches their output hidden states
  - trains only layer 27 + final_norm + lm_head (7,278,336 params)
    with hand-written NumPy backprop and Adam
  - saves a separate delta .npz candidate; the base checkpoint is
    opened read-only via mmap and never overwritten

Dataset: English minimal pairs aimed at the measured failure modes
(divide vs is_even vs is_divisible, first_item vs last_item vs get_item,
guard predicate separation) plus replay variants. Frozen diagnostic
prompts and exact foundation prompts are excluded from training.

Usage:
  python3 scripts/zyrquen_phone_train.py --self-test
  python3 scripts/zyrquen_phone_train.py --limit 8 --epochs 1
  python3 scripts/zyrquen_phone_train.py --epochs 6
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zyrquen_runtime as zr  # noqa: E402  (sets thread env before numpy)
import numpy as np  # noqa: E402

BOS = 256
EOS = 257
SUFFIX = "\n"
ROPE_THETA = 10000.0

# Prompts already used as diagnostics on the phone. Frozen: never train.
FROZEN_DIAGNOSTICS = {
    "Write a function safe_divide(a, b) that returns a / b and returns 0 when b equals 0.",
    "Write a function divide(x, y) that returns x / y and returns 0 when y equals 0.",
    "Write a function first_item(xs) that returns the first item or None if xs is empty.",
    "Write a function last_item(xs) that returns the last item or None if xs is empty.",
    "Write a function is_even(x) that returns True if x is even.",
    "เขียนฟังก์ชัน divide(x, y) ให้คืนค่า x หาร y หรือคืน 0 ถ้า y เท่ากับ 0",
    "เขียนฟังก์ชัน last_item(xs) ให้คืนค่าสมาชิกตัวสุดท้ายของ xs หรือคืน None ถ้า xs เป็นลิสต์ว่าง",
    "เขียนฟังก์ชัน is_even(x) ให้คืนค่า True ถ้า x เป็นจำนวนคู่ และคืนค่า False ถ้าไม่ใช่",
}

# Exact foundation evaluation prompts. Excluded; replay uses neighbours.
FOUNDATION_PROMPTS = {
    "Write a function add(a, b) that returns a + b.",
    "Write a function reverse_text(s) that returns s reversed.",
    "Fix this bug and return corrected code only:\n"
    "def divide(a, b):\n    return a / b\n"
    "It crashes when b is 0. Return 0 when b is 0.",
    "Fix this bug and return corrected code only:\n"
    "def first_item(xs):\n    return xs[0]\n"
    "It crashes when xs is empty. Return None when xs is empty.",
    "Fix this bug and return corrected code only:\n"
    "def parse_number(s):\n    return int(s)\n"
    "It crashes when s is not a number. Return 0 when s is not a number.",
    "Fix this bug and return corrected code only:\n"
    "def get_item(xs, i):\n    return xs[i]\n"
    "It crashes when i is out of range. Return None when i is out of range.",
}

EVAL_PROMPTS = [
    ("foundation_add", "Write a function add(a, b) that returns a + b."),
    ("foundation_reverse", "Write a function reverse_text(s) that returns s reversed."),
    ("diag_safe_divide",
     "Write a function safe_divide(a, b) that returns a / b and returns 0 when b equals 0."),
    ("diag_divide_xy",
     "Write a function divide(x, y) that returns x / y and returns 0 when y equals 0."),
    ("diag_first_item",
     "Write a function first_item(xs) that returns the first item or None if xs is empty."),
    ("diag_last_item",
     "Write a function last_item(xs) that returns the last item or None if xs is empty."),
    ("diag_is_even", "Write a function is_even(x) that returns True if x is even."),
]


# --------------------------------------------------------------------------
# Dataset: minimal pairs + replay neighbours
# --------------------------------------------------------------------------

def build_dataset() -> list[dict]:
    examples: list[dict] = []
    seen: set[str] = set()

    def add(family: str, prompt: str, target: str) -> None:
        if prompt in FROZEN_DIAGNOSTICS or prompt in FOUNDATION_PROMPTS:
            return
        if prompt in seen:
            return
        seen.add(prompt)
        examples.append({"family": family, "prompt": prompt, "target": target})

    # Divide family: quotient with zero guard, several body shapes.
    div_names = ["divide", "safe_divide", "ratio", "quotient",
                 "divide_numbers", "compute_ratio"]
    div_args = [("a", "b"), ("n", "d"), ("num", "den"),
                ("total", "count"), ("value", "divisor")]
    div_phrases = [
        "Write a function {name}({a}, {b}) that returns {a} divided by {b}, or 0 if {b} is zero.",
        "Create {name}({a}, {b}) to compute {a} / {b}; return 0 for a zero denominator.",
        "Write {name}({a}, {b}) that gives the quotient of {a} and {b}, using 0 if {b} is 0.",
        "Write a function {name}({a}, {b}) returning {a} over {b}, with 0 when {b} is zero.",
    ]
    for i in range(48):
        name = div_names[i % len(div_names)]
        a, b = div_args[(i // len(div_names)) % len(div_args)]
        prompt = div_phrases[(i // 3) % len(div_phrases)].format(name=name, a=a, b=b)
        style = i % 3
        if style == 0:
            target = (f"def {name}({a}, {b}):\n    if {b} == 0:\n"
                      f"        return 0\n    return {a} / {b}\n")
        elif style == 1:
            target = f"def {name}({a}, {b}):\n    return 0 if {b} == 0 else {a} / {b}\n"
        else:
            target = (f"def {name}({a}, {b}):\n    try:\n"
                      f"        return {a} / {b}\n"
                      f"    except ZeroDivisionError:\n        return 0\n")
        add("divide", prompt, target)

    # Modulo family: the templates divide kept collapsing into.
    mod_specs = [
        ("is_even", ("x",), "Write a function is_even({a}) that returns True when {a} is an even number.",
         "def is_even({a}):\n    return {a} % 2 == 0\n"),
        ("is_odd", ("x",), "Write a function is_odd({a}) that returns True when {a} is an odd number.",
         "def is_odd({a}):\n    return {a} % 2 != 0\n"),
        ("is_divisible", ("a", "b"),
         "Write a function is_divisible({a}, {b}) that returns True if {a} divides evenly by {b}.",
         "def is_divisible({a}, {b}):\n    return {b} != 0 and {a} % {b} == 0\n"),
        ("is_multiple_of", ("value", "factor"),
         "Write a function is_multiple_of({a}, {b}) that returns True if {a} is a multiple of {b}.",
         "def is_multiple_of({a}, {b}):\n    return {b} != 0 and {a} % {b} == 0\n"),
        ("has_remainder", ("a", "b"),
         "Write a function has_remainder({a}, {b}) that returns True if dividing {a} by {b} leaves a remainder.",
         "def has_remainder({a}, {b}):\n    return {b} != 0 and {a} % {b} != 0\n"),
    ]
    mod_arg_names = ["x", "n", "value", "number", "count", "total"]
    mod_arg_pairs = [("a", "b"), ("n", "d"), ("x", "y"),
                     ("value", "divisor"), ("total", "part"), ("num", "den")]
    for i in range(36):
        name, args, phrase, body = mod_specs[i % len(mod_specs)]
        if len(args) == 1:
            a = mod_arg_names[(i // len(mod_specs)) % len(mod_arg_names)]
            prompt = phrase.format(a=a)
            target = body.format(a=a)
        else:
            a, b = mod_arg_pairs[(i // len(mod_specs)) % len(mod_arg_pairs)]
            prompt = phrase.format(a=a, b=b)
            target = body.format(a=a, b=b)
        add("modulo", prompt, target)

    # Item family: first vs last vs indexed, None guard.
    item_lists = ["xs", "items", "values", "entries"]
    for i in range(48):
        kind = i % 3
        xs = item_lists[(i // 3) % len(item_lists)]
        style = (i // 9) % 3
        if kind == 0:
            name = ["first_item", "head_or_none", "first_or_none"][(i // 3) % 3]
            prompt = (f"Write a function {name}({xs}) that returns the first element "
                      f"of {xs}, or None when {xs} has no elements.")
            if style == 0:
                target = (f"def {name}({xs}):\n    if not {xs}:\n"
                          f"        return None\n    return {xs}[0]\n")
            elif style == 1:
                target = f"def {name}({xs}):\n    return {xs}[0] if {xs} else None\n"
            else:
                target = (f"def {name}({xs}):\n    if len({xs}) == 0:\n"
                          f"        return None\n    return {xs}[0]\n")
        elif kind == 1:
            name = ["last_item", "tail_or_none", "last_or_none"][(i // 3) % 3]
            what = ["the final element", "the last entry",
                    "the element at the end"][(i // 12) % 3]
            prompt = (f"Write a function {name}({xs}) that returns {what} "
                      f"of {xs}, or None when {xs} has no elements.")
            if style == 0:
                target = (f"def {name}({xs}):\n    if not {xs}:\n"
                          f"        return None\n    return {xs}[-1]\n")
            elif style == 1:
                target = f"def {name}({xs}):\n    return {xs}[-1] if {xs} else None\n"
            else:
                target = (f"def {name}({xs}):\n    if len({xs}) == 0:\n"
                          f"        return None\n    return {xs}[-1]\n")
        else:
            name = ["get_item", "item_at", "item_or_none"][(i // 3) % 3]
            idx = ["i", "index", "pos"][(i // 3) % 3]
            prompt = (f"Write a function {name}({xs}, {idx}) that returns {xs}[{idx}], "
                      f"or None if {idx} is outside {xs}.")
            if style == 0:
                target = (f"def {name}({xs}, {idx}):\n"
                          f"    if {idx} < 0 or {idx} >= len({xs}):\n"
                          f"        return None\n    return {xs}[{idx}]\n")
            elif style == 1:
                target = (f"def {name}({xs}, {idx}):\n"
                          f"    return {xs}[{idx}] if 0 <= {idx} < len({xs}) else None\n")
            else:
                target = (f"def {name}({xs}, {idx}):\n    try:\n"
                          f"        return {xs}[{idx}]\n"
                          f"    except IndexError:\n        return None\n")
        add("item", prompt, target)

    # Replay neighbours: arithmetic, reverse, parse, reverse-fix variants.
    arith = [("add_numbers", "+", "sum", "a", "b"), ("subtract", "-", "difference", "a", "b"),
             ("multiply", "*", "product", "a", "b"), ("add_pair", "+", "sum", "x", "y"),
             ("subtract_values", "-", "difference", "x", "y"),
             ("multiply_pair", "*", "product", "x", "y"),
             ("sum_pair", "+", "total", "p", "q"), ("difference", "-", "difference", "p", "q"),
             ("product", "*", "product", "p", "q"), ("add_values", "+", "sum", "left", "right"),
             ("subtract_pair", "-", "difference", "left", "right"),
             ("multiply_values", "*", "product", "left", "right")]
    reverse_specs = [("reverse_word", "word"), ("reverse_string", "text"),
                     ("flip_text", "s"), ("reverse_chars", "chars"),
                     ("backwards", "value"), ("reverse_value", "item"),
                     ("flip_word", "word"), ("mirror_text", "text"),
                     ("reverse_input", "data"), ("turn_around", "word"),
                     ("reverse_name", "name"), ("flip_string", "text")]
    parse_specs = [("parse_int", "text"), ("read_number", "value"),
                   ("to_number", "s"), ("parse_value", "raw"),
                   ("read_int", "text"), ("convert_number", "value"),
                   ("number_or_zero", "s"), ("int_or_zero", "raw"),
                   ("parse_count", "text"), ("read_count", "value"),
                   ("to_int", "s"), ("parse_amount", "raw")]
    for i in range(48):
        kind = i % 4
        j = i // 4
        if kind == 0:
            name, op, word, a, b = arith[j % len(arith)]
            prompt = f"Write a function {name}({a}, {b}) that returns the {word} of {a} and {b}."
            target = f"def {name}({a}, {b}):\n    return {a} {op} {b}\n"
        elif kind == 1:
            name, arg = reverse_specs[j % len(reverse_specs)]
            phrase = ["in reverse order", "backwards", "reversed"][j % 3]
            prompt = f"Write a function {name}({arg}) that returns {arg} {phrase}."
            target = f"def {name}({arg}):\n    return {arg}[::-1]\n"
        elif kind == 2:
            name, arg = parse_specs[j % len(parse_specs)]
            phrase = ["converts {arg} to an integer, or returns 0 if conversion fails",
                      "parses {arg} as an integer, using 0 for invalid input",
                      "returns int({arg}), or 0 when {arg} is not numeric"][j % 3]
            prompt = f"Write a function {name}({arg}) that " + phrase.format(arg=arg) + "."
            target = (f"def {name}({arg}):\n    try:\n        return int({arg})\n"
                      f"    except ValueError:\n        return 0\n")
        else:
            name, arg = reverse_specs[j % len(reverse_specs)]
            note = [f"It should return {arg} reversed.",
                    f"The result must be {arg} backwards.",
                    f"Expected behaviour: return {arg} in reverse order."][j % 3]
            prompt = ("Fix this bug and return corrected code only:\n"
                      f"def {name}({arg}):\n    return {arg}\n{note}")
            target = f"def {name}({arg}):\n    return {arg}[::-1]\n"
        add("replay", prompt, target)

    return examples


def split_dataset(examples: list[dict]) -> tuple[list[dict], list[dict]]:
    train, val = [], []
    counters: dict[str, int] = {}
    for ex in examples:
        n = counters.get(ex["family"], 0)
        counters[ex["family"]] = n + 1
        (val if n % 4 == 3 else train).append(ex)
    return train, val


def dataset_hash(examples: list[dict]) -> str:
    raw = json.dumps(examples, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def encode_example(prompt: str, target: str) -> tuple[list[int], list[int], list[int]]:
    prompt_tokens = zr.encode_prompt(prompt, BOS, SUFFIX)
    target_tokens = list(target.encode("utf-8")) + [EOS]
    full = prompt_tokens + target_tokens
    positions = list(range(len(prompt_tokens) - 1, len(full) - 1))
    return full, positions, target_tokens


# --------------------------------------------------------------------------
# Frozen trunk forward (layers 0..stop-1), no KV cache
# --------------------------------------------------------------------------

def trunk_hidden(model: zr.ZyrquenModel, tokens: list[int], stop_layer: int) -> np.ndarray:
    t = len(tokens)
    positions = np.arange(t)
    x = model.tok_emb[np.asarray(tokens, dtype=np.int64)].astype(np.float32, copy=True)
    scale = 1.0 / math.sqrt(model.head_dim)
    for layer in range(stop_layer):
        w = model.weights[layer]
        h = model.rms_norm(x, w["norm1"])
        q = (h @ w["q"].T).reshape(t, model.heads, model.head_dim)
        k = (h @ w["k"].T).reshape(t, model.heads, model.head_dim)
        v = (h @ w["v"].T).reshape(t, model.heads, model.head_dim)
        q = model.apply_rope(q, positions)
        k = model.apply_rope(k, positions)
        scores = np.einsum("thd,shd->hts", q, k) * scale
        mask = np.triu(np.ones((t, t), dtype=bool), k=1)
        scores[:, mask] = -np.inf
        scores = scores - scores.max(axis=-1, keepdims=True)
        attn = np.exp(scores)
        attn /= attn.sum(axis=-1, keepdims=True)
        context = np.einsum("hts,shd->thd", attn, v).reshape(t, model.d)
        x = x + context @ w["o"].T
        h = model.rms_norm(x, w["norm2"])
        gate = h @ w["gate"].T
        up = h @ w["up"].T
        hidden = (gate / (1.0 + np.exp(-gate))) * up
        x = x + hidden @ w["down"].T
    return x


# --------------------------------------------------------------------------
# Last block + final norm + lm_head: forward / backward
# --------------------------------------------------------------------------

PARAM_KEYS = ["norm1", "q", "k", "v", "o", "norm2",
              "gate", "up", "down", "final_norm", "lm_head"]


def checkpoint_param_names(layer: int) -> dict[str, str]:
    p = f"layers.{layer}."
    return {
        "norm1": p + "norm1.weight", "q": p + "attn.q.weight",
        "k": p + "attn.k.weight", "v": p + "attn.v.weight",
        "o": p + "attn.o.weight", "norm2": p + "norm2.weight",
        "gate": p + "mlp.gate.weight", "up": p + "mlp.up.weight",
        "down": p + "mlp.down.weight",
        "final_norm": "final_norm.weight", "lm_head": "lm_head.weight",
    }


class LastBlock:
    def __init__(self, params: dict[str, np.ndarray], heads: int,
                 eps: float = 1e-5, theta: float = ROPE_THETA):
        self.params = params
        self.base = {k: v.copy() for k, v in params.items()}
        self.heads = heads
        self.d = params["norm1"].shape[0]
        self.head_dim = self.d // heads
        self.eps = eps
        half = self.head_dim // 2
        self.inv_freq = 1.0 / (theta ** (np.arange(half, dtype=np.float64) / half))

    def param_count(self) -> int:
        return sum(v.size for v in self.params.values())

    # RMSNorm
    def _rms_forward(self, x, w):
        ms = np.mean(x * x, axis=-1, keepdims=True)
        rstd = 1.0 / np.sqrt(ms + self.eps)
        xhat = x * rstd
        return xhat * w, (xhat, rstd, w)

    @staticmethod
    def _rms_backward(dy, cache):
        xhat, rstd, w = cache
        dw = np.sum(dy * xhat, axis=0)
        dxhat = dy * w
        dx = rstd * (dxhat - xhat * np.mean(dxhat * xhat, axis=-1, keepdims=True))
        return dx, dw

    # RoPE interleaved
    def _rope_tables(self, t: int, dtype):
        angles = np.outer(np.arange(t, dtype=np.float64), self.inv_freq)
        cos = np.cos(angles).astype(dtype)[:, None, :]
        sin = np.sin(angles).astype(dtype)[:, None, :]
        return cos, sin

    @staticmethod
    def _rope_forward(x, cos, sin):
        out = np.empty_like(x)
        out[..., 0::2] = x[..., 0::2] * cos - x[..., 1::2] * sin
        out[..., 1::2] = x[..., 0::2] * sin + x[..., 1::2] * cos
        return out

    @staticmethod
    def _rope_backward(dout, cos, sin):
        dx = np.empty_like(dout)
        dx[..., 0::2] = dout[..., 0::2] * cos + dout[..., 1::2] * sin
        dx[..., 1::2] = -dout[..., 0::2] * sin + dout[..., 1::2] * cos
        return dx

    def forward(self, x: np.ndarray):
        p = self.params
        t = x.shape[0]
        cos, sin = self._rope_tables(t, x.dtype)
        h1, rms1 = self._rms_forward(x, p["norm1"])
        q0 = (h1 @ p["q"].T).reshape(t, self.heads, self.head_dim)
        k0 = (h1 @ p["k"].T).reshape(t, self.heads, self.head_dim)
        v = (h1 @ p["v"].T).reshape(t, self.heads, self.head_dim)
        q = self._rope_forward(q0, cos, sin)
        k = self._rope_forward(k0, cos, sin)
        scale = 1.0 / math.sqrt(self.head_dim)
        scores = np.einsum("thd,shd->hts", q, k) * scale
        mask = np.triu(np.ones((t, t), dtype=bool), k=1)
        scores[:, mask] = -np.inf
        scores = scores - scores.max(axis=-1, keepdims=True)
        attn = np.exp(scores)
        attn /= attn.sum(axis=-1, keepdims=True)
        context = np.einsum("hts,shd->thd", attn, v).reshape(t, self.d)
        x_mid = x + context @ p["o"].T
        h2, rms2 = self._rms_forward(x_mid, p["norm2"])
        gate = h2 @ p["gate"].T
        up = h2 @ p["up"].T
        sig = np.where(gate >= 0, 1.0 / (1.0 + np.exp(-np.abs(gate))),
                       np.exp(-np.abs(gate)) / (1.0 + np.exp(-np.abs(gate))))
        # The where above equals sigmoid(gate) for both signs.
        silu = gate * sig
        hidden = silu * up
        x_out = x_mid + hidden @ p["down"].T
        hf, rmsf = self._rms_forward(x_out, p["final_norm"])
        logits = hf @ p["lm_head"].T
        cache = dict(x=x, h1=h1, rms1=rms1, q=q, k=k, v=v, attn=attn,
                     context=context, x_mid=x_mid, h2=h2, rms2=rms2,
                     gate=gate, up=up, sig=sig, silu=silu, hidden=hidden,
                     x_out=x_out, hf=hf, rmsf=rmsf, cos=cos, sin=sin,
                     scale=scale)
        return logits, cache

    def loss_only(self, x, positions, labels, weights=None) -> tuple[float, float]:
        logits, _ = self.forward(x)
        rows = logits[np.asarray(positions)]
        labels = np.asarray(labels)
        w = np.ones(len(labels)) if weights is None else np.asarray(weights, dtype=np.float64)
        m = rows.max(axis=-1, keepdims=True)
        log_z = np.log(np.exp(rows - m).sum(axis=-1)) + m[:, 0]
        per = log_z - rows[np.arange(len(labels)), labels]
        loss = float(np.sum(w * per) / np.sum(w))
        acc = float(np.mean(np.argmax(rows, axis=-1) == labels))
        return loss, acc

    def loss_and_grad(self, x, positions, labels, weights=None):
        p = self.params
        logits, c = self.forward(x)
        positions = np.asarray(positions)
        labels = np.asarray(labels)
        rows = logits[positions]
        m = rows.max(axis=-1, keepdims=True)
        exp_rows = np.exp(rows - m)
        probs = exp_rows / exp_rows.sum(axis=-1, keepdims=True)
        w = np.ones(len(labels)) if weights is None else np.asarray(weights, dtype=np.float64)
        per = np.log(exp_rows.sum(axis=-1)) + m[:, 0] - rows[np.arange(len(labels)), labels]
        loss = float(np.sum(w * per) / np.sum(w))
        acc = float(np.mean(np.argmax(rows, axis=-1) == labels))

        drows = probs
        drows[np.arange(len(labels)), labels] -= 1.0
        drows *= (w / np.sum(w))[:, None]
        dlogits = np.zeros_like(logits)
        dlogits[positions] = drows

        grads: dict[str, np.ndarray] = {}
        grads["lm_head"] = dlogits.T @ c["hf"]
        dhf = dlogits @ p["lm_head"]
        dx_out, grads["final_norm"] = self._rms_backward(dhf, c["rmsf"])

        # MLP branch
        grads["down"] = dx_out.T @ c["hidden"]
        dhidden = dx_out @ p["down"]
        dsilu = dhidden * c["up"]
        dup = dhidden * c["silu"]
        dgate = dsilu * c["sig"] * (1.0 + c["gate"] * (1.0 - c["sig"]))
        grads["gate"] = dgate.T @ c["h2"]
        grads["up"] = dup.T @ c["h2"]
        dh2 = dgate @ p["gate"] + dup @ p["up"]
        dx_mid_norm, grads["norm2"] = self._rms_backward(dh2, c["rms2"])
        dx_mid = dx_out + dx_mid_norm

        # Attention branch
        grads["o"] = dx_mid.T @ c["context"]
        dcontext = (dx_mid @ p["o"]).reshape(-1, self.heads, self.head_dim)
        dattn = np.einsum("thd,shd->hts", dcontext, c["v"])
        dv = np.einsum("hts,thd->shd", c["attn"], dcontext)
        dscores = c["attn"] * (dattn - np.sum(dattn * c["attn"], axis=-1, keepdims=True))
        dq = np.einsum("hts,shd->thd", dscores, c["k"]) * c["scale"]
        dk = np.einsum("hts,thd->shd", dscores, c["q"]) * c["scale"]
        dq0 = self._rope_backward(dq, c["cos"], c["sin"]).reshape(-1, self.d)
        dk0 = self._rope_backward(dk, c["cos"], c["sin"]).reshape(-1, self.d)
        dv0 = dv.reshape(-1, self.d)
        grads["q"] = dq0.T @ c["h1"]
        grads["k"] = dk0.T @ c["h1"]
        grads["v"] = dv0.T @ c["h1"]
        dh1 = dq0 @ p["q"] + dk0 @ p["k"] + dv0 @ p["v"]
        _dx, grads["norm1"] = self._rms_backward(dh1, c["rms1"])
        return loss, acc, grads


class Adam:
    def __init__(self, params: dict[str, np.ndarray]):
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}
        self.t = 0

    def step(self, params, grads, lr: float,
             b1: float = 0.9, b2: float = 0.999, eps: float = 1e-8):
        self.t += 1
        for k in params:
            g = grads[k]
            self.m[k] = b1 * self.m[k] + (1 - b1) * g
            self.v[k] = b2 * self.v[k] + (1 - b2) * g * g
            m_hat = self.m[k] / (1 - b1 ** self.t)
            v_hat = self.v[k] / (1 - b2 ** self.t)
            params[k] -= lr * m_hat / (np.sqrt(v_hat) + eps)


def grad_check() -> bool:
    rng = np.random.default_rng(7)
    d, heads, ff, vocab, t = 16, 2, 32, 20, 9
    shapes = {"norm1": (d,), "q": (d, d), "k": (d, d), "v": (d, d),
              "o": (d, d), "norm2": (d,), "gate": (ff, d), "up": (ff, d),
              "down": (d, ff), "final_norm": (d,), "lm_head": (vocab, d)}
    params = {k: (rng.standard_normal(s) * 0.15).astype(np.float64)
              for k, s in shapes.items()}
    params["norm1"][:] = 1.0 + rng.standard_normal(d) * 0.05
    params["norm2"][:] = 1.0 + rng.standard_normal(d) * 0.05
    params["final_norm"][:] = 1.0 + rng.standard_normal(d) * 0.05
    block = LastBlock(params, heads=heads)
    x = rng.standard_normal((t, d))
    positions = list(range(t - 1))
    labels = rng.integers(0, vocab, size=t - 1)
    _loss, _acc, grads = block.loss_and_grad(x, positions, labels)
    eps = 1e-6
    worst = 0.0
    for key in PARAM_KEYS:
        flat = params[key].ravel()
        gflat = grads[key].ravel()
        for idx in {0, flat.size // 2, flat.size - 1}:
            orig = flat[idx]
            flat[idx] = orig + eps
            plus, _ = block.loss_only(x, positions, labels)
            flat[idx] = orig - eps
            minus, _ = block.loss_only(x, positions, labels)
            flat[idx] = orig
            numeric = (plus - minus) / (2 * eps)
            denom = max(1.0, abs(numeric), abs(gflat[idx]))
            worst = max(worst, abs(numeric - gflat[idx]) / denom)
    print(f"GRAD_CHECK worst_rel_err={worst:.3e}")
    return worst < 1e-5


# --------------------------------------------------------------------------
# Cache / train / eval
# --------------------------------------------------------------------------

def load_dataset_jsonl(path: Path) -> list[dict]:
    examples = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            prompt, target = row["prompt"], row["target"]
            if prompt in FROZEN_DIAGNOSTICS or prompt in FOUNDATION_PROMPTS:
                continue
            examples.append({"family": row.get("family", "unknown"),
                             "prompt": prompt, "target": target})
    return examples


def select_shard(examples: list[dict], offset: int, size: int) -> list[dict]:
    """Round-robin across families so a small shard stays balanced."""
    by_family: dict[str, list[dict]] = {}
    for ex in examples:
        by_family.setdefault(ex["family"], []).append(ex)
    interleaved = []
    depth = max(len(v) for v in by_family.values())
    for i in range(depth):
        for fam in by_family:
            if i < len(by_family[fam]):
                interleaved.append(by_family[fam][i])
    return interleaved[offset:offset + size]


def load_parent_overlay(block: LastBlock, path: Path) -> str:
    data = np.load(path, allow_pickle=False)
    if not set(PARAM_KEYS).issubset(data.files):
        raise ValueError(f"parent overlay keys {sorted(data.files)} != {PARAM_KEYS}")
    for k in PARAM_KEYS:
        arr = np.array(data[k], dtype=np.float32, copy=True)
        if arr.shape != block.params[k].shape:
            raise ValueError(f"parent overlay {k} shape {arr.shape} != {block.params[k].shape}")
        if not np.isfinite(arr).all():
            raise ValueError(f"parent overlay {k} has non-finite values")
        block.params[k] = arr
    block.base = {k: v.copy() for k, v in block.params.items()}
    return hashlib.sha256(path.read_bytes()).hexdigest()


TRAINABLE_SETS = {
    "full": PARAM_KEYS,
    "head": ["final_norm", "lm_head"],
    "qk-head": ["q", "k", "final_norm", "lm_head"],
    "attn-head": ["q", "k", "v", "o", "final_norm", "lm_head"],
}


def load_block(model: zr.ZyrquenModel) -> LastBlock:
    layer = model.layers - 1
    names = checkpoint_param_names(layer)
    params = {k: np.array(model.ckpt.tensor(names[k]), dtype=np.float32, copy=True)
              for k in PARAM_KEYS}
    return LastBlock(params, heads=model.heads, eps=model.eps)


def cache_path_for(limit: int | None) -> Path:
    home = Path.home() / "zyrquen_termux"
    suffix = f"_limit{limit}" if limit else ""
    return home / f"phone_train_cache{suffix}.npz"


def build_or_load_cache(model, examples, path: Path, rebuild: bool,
                        use_gpu: bool = False, cache_batch: int = 16):
    meta_want = {
        "checkpoint_name": model.ckpt.path.name,
        "checkpoint_size": model.ckpt.path.stat().st_size,
        "dataset_hash": dataset_hash(examples),
        "stop_layer": model.layers - 1,
        "format": "[256]+prompt+\\n+target+[257]",
    }
    if path.is_file() and not rebuild:
        data = np.load(path, allow_pickle=False)
        meta = json.loads(str(data["meta"]))
        if all(meta.get(k) == v for k, v in meta_want.items()):
            items = []
            for i, ex in enumerate(examples):
                items.append({**ex, "x": data[f"x_{i}"].astype(np.float32),
                              "positions": data[f"p_{i}"].tolist(),
                              "labels": data[f"y_{i}"].tolist()})
            print(f"CACHE_LOADED {path} examples={len(items)}")
            return items
        print("CACHE_STALE rebuilding (checkpoint or dataset changed)")

    encoded = [encode_example(ex["prompt"], ex["target"]) for ex in examples]
    partial_path = path.with_name(path.stem + ".partial.npz")
    arrays: dict[str, np.ndarray] = {}
    done: set[int] = set()
    if partial_path.is_file() and not rebuild:
        try:
            data = np.load(partial_path, allow_pickle=False)
            meta = json.loads(str(data["meta"]))
            if all(meta.get(k) == v for k, v in meta_want.items()):
                for i in meta.get("done", []):
                    i = int(i)
                    arrays[f"x_{i}"] = data[f"x_{i}"]
                    arrays[f"p_{i}"] = data[f"p_{i}"]
                    arrays[f"y_{i}"] = data[f"y_{i}"]
                    done.add(i)
                print(f"CACHE_PARTIAL_LOADED {partial_path} "
                      f"done={len(done)}/{len(examples)}")
        except (OSError, ValueError, KeyError) as exc:
            print(f"CACHE_PARTIAL_IGNORED {exc}")
            arrays, done = {}, set()

    remaining = [i for i in range(len(examples)) if i not in done]
    remaining.sort(key=lambda i: len(encoded[i][0]))
    backend_name = "gpu" if use_gpu else "cpu"
    print(f"CACHE_BUILD examples={len(examples)} remaining={len(remaining)} "
          f"stop_layer={model.layers - 1} backend={backend_name} "
          f"batch={cache_batch} (frozen trunk forward, resumable)",
          flush=True)

    import zyrquen_gpu_backend as zg
    backend = None
    started = time.perf_counter()
    try:
        if use_gpu and remaining:
            backend = zg.GpuMatmulBackend(model, model.layers - 1)
            print(f"GPU_CACHE_BACKEND device={backend.device_name} "
                  f"uploaded_mb={backend.uploaded_bytes / 1e6:.1f} "
                  f"upload_s={backend.upload_seconds:.2f}", flush=True)
        for start in range(0, len(remaining), cache_batch):
            batch_idx = remaining[start:start + cache_batch]
            token_lists = [encoded[i][0] for i in batch_idx]
            hidden_list = zg.trunk_hidden_batch(
                model, token_lists, model.layers - 1, backend=backend)
            for i, hidden in zip(batch_idx, hidden_list):
                _full, positions, labels = encoded[i]
                arrays[f"x_{i}"] = hidden.astype(np.float16)
                arrays[f"p_{i}"] = np.asarray(positions, dtype=np.int16)
                arrays[f"y_{i}"] = np.asarray(labels, dtype=np.int16)
                done.add(i)
            path.parent.mkdir(parents=True, exist_ok=True)
            meta_partial = {**meta_want, "done": sorted(done)}
            tmp_path = partial_path.with_name(
                partial_path.stem + ".tmp.npz")
            np.savez(tmp_path, meta=json.dumps(meta_partial), **arrays)
            tmp_path.replace(partial_path)
            elapsed = time.perf_counter() - started
            rate = (len(done) - (len(examples) - len(remaining))) / max(
                elapsed, 1e-9)
            eta = (len(examples) - len(done)) / rate if rate > 0 else 0.0
            print(f"CACHE_BATCH {len(done)}/{len(examples)} "
                  f"backend={backend_name} elapsed={elapsed:.0f}s "
                  f"eta={eta:.0f}s partial_saved=1", flush=True)
    finally:
        if backend is not None:
            backend.shutdown()

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(path.stem + ".tmp.npz")
    np.savez(tmp_path, meta=json.dumps(meta_want), **arrays)
    tmp_path.replace(path)
    if partial_path.is_file():
        partial_path.unlink()
    print(f"CACHE_SAVED {path} size={path.stat().st_size} "
          f"elapsed={time.perf_counter() - started:.0f}s")
    return [{**ex, "x": arrays[f"x_{i}"].astype(np.float32),
             "positions": arrays[f"p_{i}"].tolist(),
             "labels": arrays[f"y_{i}"].tolist()}
            for i, ex in enumerate(examples)]


def evaluate_loss(block: LastBlock, items: list[dict]) -> tuple[float, float]:
    losses, accs, weights = [], [], []
    for item in items:
        w = item.get("weights")
        loss, acc = block.loss_only(item["x"], item["positions"], item["labels"], w)
        wsum = float(np.sum(w)) if w is not None else len(item["labels"])
        losses.append(loss * wsum)
        accs.append(acc * len(item["labels"]))
        weights.append(wsum)
    total = sum(weights)
    return sum(losses) / total, sum(accs) / total


def train(block: LastBlock, train_items, val_items, epochs: int,
          lr: float, batch: int, anchor: float,
          trainable: list[str] | None = None) -> list[dict]:
    keys = trainable or PARAM_KEYS
    opt = Adam({k: block.params[k] for k in keys})
    history = []
    loss, acc = evaluate_loss(block, train_items)
    vloss, vacc = evaluate_loss(block, val_items)
    print(f"EPOCH 0 train_loss={loss:.4f} train_acc={acc:.3f} "
          f"val_loss={vloss:.4f} val_acc={vacc:.3f}")
    history.append({"epoch": 0, "train_loss": loss, "val_loss": vloss})
    for epoch in range(1, epochs + 1):
        started = time.perf_counter()
        order = np.random.default_rng(20261231 + epoch).permutation(len(train_items))
        epoch_lr = lr * (0.7 ** ((epoch - 1) // 2))
        accum: dict[str, np.ndarray] | None = None
        accum_n = 0
        grad_norm = 0.0

        def flush():
            nonlocal accum, accum_n, grad_norm
            if accum is None or accum_n == 0:
                return
            for k in list(accum):
                if k not in keys:
                    del accum[k]
                    continue
                accum[k] /= accum_n
                accum[k] += 2.0 * anchor * (block.params[k] - block.base[k])
            grad_norm = math.sqrt(sum(float(np.sum(g * g)) for g in accum.values()))
            clip = 1.0
            if grad_norm > clip:
                for k in accum:
                    accum[k] *= clip / grad_norm
            opt.step({k: block.params[k] for k in keys}, accum, epoch_lr)
            accum = None
            accum_n = 0

        for idx in order:
            item = train_items[int(idx)]
            _loss, _acc, grads = block.loss_and_grad(
                item["x"], item["positions"], item["labels"], item.get("weights"))
            if accum is None:
                accum = {k: g.copy() for k, g in grads.items()}
            else:
                for k in accum:
                    accum[k] += grads[k]
            accum_n += 1
            if accum_n >= batch:
                flush()
        flush()
        loss, acc = evaluate_loss(block, train_items)
        vloss, vacc = evaluate_loss(block, val_items)
        delta = math.sqrt(sum(float(np.sum((block.params[k] - block.base[k]) ** 2))
                              for k in keys))
        elapsed = time.perf_counter() - started
        print(f"EPOCH {epoch} lr={epoch_lr:.2e} train_loss={loss:.4f} "
              f"train_acc={acc:.3f} val_loss={vloss:.4f} val_acc={vacc:.3f} "
              f"grad_norm={grad_norm:.3f} delta_norm={delta:.4f} time={elapsed:.0f}s")
        history.append({"epoch": epoch, "train_loss": loss, "val_loss": vloss,
                        "train_acc": acc, "val_acc": vacc, "delta_norm": delta})
    return history


def apply_block_to_model(model: zr.ZyrquenModel, block: LastBlock) -> None:
    w = model.weights[-1]
    for key in ["norm1", "q", "k", "v", "o", "norm2", "gate", "up", "down"]:
        w[key] = block.params[key]
    model.final_norm = block.params["final_norm"]
    model.lm_head = block.params["lm_head"]


def generate_eval(model: zr.ZyrquenModel) -> None:
    model.set_rope("interleaved", ROPE_THETA)
    for name, prompt in EVAL_PROMPTS:
        tokens = zr.encode_prompt(prompt, BOS, SUFFIX)
        out, reason, elapsed = model.generate(tokens, 64, {EOS}, stream=False)
        print(f"EVAL {name} stop={reason} tokens={len(out)} time={elapsed:.1f}s")
        print(zr.decode_tokens(out))
        print("---")


def save_candidate(block: LastBlock, model, history, output: Path | None,
                   extra_meta: dict | None = None) -> Path:
    if output is None:
        folder = Path.home() / "zyrquen_termux" / "candidates"
        output = folder / "phone_lastblock_v1.npz"
        if output.exists():
            output = folder / f"phone_lastblock_{int(time.time())}.npz"
    output = output.expanduser()
    if output.resolve() == model.ckpt.path.resolve():
        raise ValueError("refusing to overwrite base checkpoint")
    output.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "base_checkpoint": model.ckpt.path.name,
        "base_size": model.ckpt.path.stat().st_size,
        "trained_layer": model.layers - 1,
        "format": "[256]+prompt+\\n+target+[257]",
        "rope": "interleaved theta=10000",
        "param_names": checkpoint_param_names(model.layers - 1),
        "history": history,
        **(extra_meta or {}),
    }
    np.savez(output, meta=json.dumps(meta),
             **{k: block.params[k] for k in PARAM_KEYS})
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"CANDIDATE_SAVED {output} size={output.stat().st_size} sha256={digest}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN phone last-block training")
    parser.add_argument("--model", help="path to ZYRQUEN_ONE.pt")
    parser.add_argument("--limit", type=int, default=None,
                        help="use only first N examples (smoke test)")
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--lr", type=float, default=5e-5)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--anchor", type=float, default=1e-4,
                        help="L2 anchor toward base params")
    parser.add_argument("--cache", help="cache .npz path")
    parser.add_argument("--output", help="candidate delta .npz path")
    parser.add_argument("--rebuild-cache", action="store_true")
    parser.add_argument("--gpu-cache", action="store_true",
                        help="build trunk cache with Vulkan GPU matmuls")
    parser.add_argument("--cache-batch", type=int, default=16,
                        help="examples per trunk cache batch")
    parser.add_argument("--dataset-only", action="store_true")
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--self-test", action="store_true",
                        help="gradient check on tiny random block")
    parser.add_argument("--no-generate-eval", action="store_true")
    parser.add_argument("--dataset-jsonl", help="JSONL with family/prompt/target rows")
    parser.add_argument("--parent-overlay", help="candidate .npz to start from (anchor = parent)")
    parser.add_argument("--shard-offset", type=int, default=0)
    parser.add_argument("--shard-size", type=int, default=0,
                        help="balanced round-robin shard across families")
    parser.add_argument("--trainable", choices=sorted(TRAINABLE_SETS), default="full")
    parser.add_argument("--sig-weight", type=float, default=1.0,
                        help="loss weight for first-line (signature) tokens")
    args = parser.parse_args()

    if args.self_test:
        return 0 if grad_check() else 1

    if args.dataset_jsonl:
        examples = load_dataset_jsonl(Path(args.dataset_jsonl).expanduser())
        print(f"DATASET_SOURCE jsonl={args.dataset_jsonl} rows={len(examples)}")
    else:
        examples = build_dataset()
        print("DATASET_SOURCE builtin")
    if args.shard_size:
        examples = select_shard(examples, args.shard_offset, args.shard_size)
        print(f"SHARD offset={args.shard_offset} size={args.shard_size}")
    elif args.limit:
        examples = examples[:args.limit]
    train_ex, val_ex = split_dataset(examples)
    families: dict[str, int] = {}
    for ex in examples:
        families[ex["family"]] = families.get(ex["family"], 0) + 1
    print(f"DATASET total={len(examples)} train={len(train_ex)} val={len(val_ex)} "
          f"families={families}")
    print(f"DATASET_HASH {dataset_hash(examples)}")
    print("EXCLUDED frozen_diagnostics + exact_foundation prompts")
    if args.dataset_only:
        for ex in examples[:4]:
            print(ex["family"], "|", ex["prompt"], "=>", ex["target"].splitlines()[0])
        return 0

    path = zr.find_checkpoint(args.model)
    checkpoint = zr.Checkpoint(path)
    model = zr.ZyrquenModel(checkpoint, dict(zr.CONFIG))
    model.set_rope("interleaved", ROPE_THETA)
    print(f"BASE {path} size={path.stat().st_size} read-only mmap")
    block = load_block(model)
    parent_sha = None
    if args.parent_overlay:
        parent_path = Path(args.parent_overlay).expanduser()
        parent_sha = load_parent_overlay(block, parent_path)
        print(f"PARENT_OVERLAY {parent_path} sha256={parent_sha}")
    trainable_keys = TRAINABLE_SETS[args.trainable]
    print(f"TRAINABLE layer={model.layers - 1} set={args.trainable} "
          f"keys={trainable_keys} "
          f"params={sum(block.params[k].size for k in trainable_keys)} "
          f"frozen_layers=0..{model.layers - 2} sig_weight={args.sig_weight}")

    cache_file = Path(args.cache).expanduser() if args.cache else cache_path_for(args.limit)
    items = build_or_load_cache(model, examples, cache_file,
                                args.rebuild_cache, use_gpu=args.gpu_cache,
                                cache_batch=max(1, args.cache_batch))
    if args.sig_weight != 1.0:
        for item in items:
            sig_len = len(item["target"].splitlines()[0].encode("utf-8")) + 1
            w = np.ones(len(item["labels"]), dtype=np.float64)
            w[:min(sig_len, len(w))] = args.sig_weight
            item["weights"] = w
    by_prompt = {item["prompt"]: item for item in items}
    train_items = [by_prompt[ex["prompt"]] for ex in train_ex]
    val_items = [by_prompt[ex["prompt"]] for ex in val_ex]
    if args.cache_only:
        return 0

    history = train(block, train_items, val_items, args.epochs,
                    args.lr, args.batch, args.anchor, trainable_keys)
    save_candidate(block, model, history,
                   Path(args.output) if args.output else None,
                   extra_meta={"parent_overlay": args.parent_overlay,
                               "parent_sha256": parent_sha,
                               "dataset_jsonl": args.dataset_jsonl,
                               "shard_offset": args.shard_offset,
                               "shard_size": args.shard_size,
                               "trainable": args.trainable,
                               "sig_weight": args.sig_weight,
                               "lr": args.lr, "epochs": args.epochs})
    if not args.no_generate_eval:
        apply_block_to_model(model, block)
        generate_eval(model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
