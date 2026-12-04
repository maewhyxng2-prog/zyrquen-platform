import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_core"))
from v2.zyrquen_v2_pure import _add_consolidation_grads, _adamw_step


def tree(v):
    return {"tok_emb": [[v]], "layers": [{"wq": [[v]], "gamma1": [v]}],
            "final_gamma": [v], "lm_head_w": [[v]]}


def test_layers_update_and_lm_head_frozen():
    p = tree(1.0)
    _adamw_step(p, tree(1.0), tree(0.0), tree(0.0), lr=0.1, beta1=0.9, beta2=0.95,
                eps=1e-8, weight_decay=0.0, step_num=1, grad_scale=1.0,
                clip_scale=1.0, frozen_keys={"lm_head_w"})
    assert p["layers"][0]["wq"][0][0] != 1.0
    assert p["layers"][0]["gamma1"][0] != 1.0
    assert p["lm_head_w"] == [[1.0]]


def test_consolidation_reaches_layers():
    g = tree(0.0)
    _add_consolidation_grads(tree(2.0), tree(1.0), tree(1.0), g, 0.5)
    assert g["layers"][0]["wq"][0][0] == 0.5
    assert g["layers"][0]["gamma1"][0] == 0.5
