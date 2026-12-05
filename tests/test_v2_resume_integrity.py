import pathlib
from python_core.v2.zyrquen_v2_pure import _adamw_step
def test_adamw_freeze_lm_head_no_update():
    p = {"lm_head_w": [1.0, 2.0], "tok_emb": [1.0]}
    g = {"lm_head_w": [0.1, 0.1], "tok_emb": [0.1]}
    m = {"lm_head_w": [0.0, 0.0], "tok_emb": [0.0]}
    v = {"lm_head_w": [0.0, 0.0], "tok_emb": [0.0]}
    _adamw_step(p, g, m, v, lr=0.01, beta1=0.9, beta2=0.95, eps=1e-8, weight_decay=0.0, step_num=1, grad_scale=1.0, clip_scale=1.0, frozen_keys={"lm_head_w"})
    assert p["lm_head_w"] == [1.0, 2.0]
    assert m["lm_head_w"] == [0.0, 0.0]
    assert v["lm_head_w"] == [0.0, 0.0]
def test_atomic_save_code_present():
    src = pathlib.Path("python_core/v2/zyrquen_v2_pure.py").read_text()
    assert "os.replace(tmp_path, out_path)" in src
def test_freeze_metadata_code_present():
    src = pathlib.Path("python_core/v2/zyrquen_v2_pure.py").read_text()
    assert '"freeze_lm_head"' in src
    assert "optimizer state incomplete" in src
