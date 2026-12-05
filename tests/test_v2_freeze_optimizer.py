import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_core"))
from v2.zyrquen_v2_pure import _align_optimizer_state

NOW = ["tok_emb", "final_gamma", "lm_head_w", "layers.0.wq"]
LEGACY = ["tok_emb", "layers.0.wq", "final_gamma", "lm_head_w"]
SHAPES = {"tok_emb": (9, 2), "final_gamma": (2,), "lm_head_w": (2, 9), "layers.0.wq": (2, 2)}


def entry(name):
    return {"name": name, "exp_avg": SimpleNamespace(shape=SHAPES[name])}


def saved(order, frozen=False):
    state = {i: entry(n) for i, n in enumerate(order)}
    group = {"params": list(range(len(order))), "lr": 0.1, "weight_decay": 0.01}
    if not frozen:
        return {"state": state, "param_groups": [group]}
    group["params"] = group["params"][:-1]
    return {"state": state, "param_groups": [group, {
        "params": [len(order) - 1], "lr": 0.0, "weight_decay": 0.0, "is_frozen": True}]}


def names(sd):
    return {i: st["name"] for i, st in sd["state"].items()}


@pytest.mark.parametrize("order", [NOW, LEGACY])
@pytest.mark.parametrize("was_frozen", [False, True])
@pytest.mark.parametrize("now_frozen", [False, True])
def test_state_follows_parameter_name(order, was_frozen, now_frozen):
    if was_frozen:
        order = [n for n in order if n != "lm_head_w"] + ["lm_head_w"]
    current_order = NOW
    if now_frozen:
        current_order = [n for n in NOW if n != "lm_head_w"] + ["lm_head_w"]
    out = _align_optimizer_state(
        saved(order, was_frozen), saved(current_order, now_frozen), [NOW, LEGACY], SHAPES)
    assert names(out) == dict(enumerate(current_order))
    assert len(out["param_groups"]) == (2 if now_frozen else 1)


def test_unknown_layout_rejected():
    bad = saved(NOW)
    bad["param_groups"][0]["params"] = [0, 1]
    with pytest.raises(ValueError):
        _align_optimizer_state(bad, saved(NOW), [NOW, LEGACY], SHAPES)
