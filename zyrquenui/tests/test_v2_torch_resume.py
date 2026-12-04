import sys
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_core"))
from v2.zyrquen_v2_pure import (PureContinualTrainerV2, PureNativeTransformerLMV2,
                                PureZyrquenV2Config)
from v2.zyrquen_v2_trainer import ByteTokenizer

TEXTS = ["def add(a, b): return a + b"]


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("freeze", [False, True])
def test_resume_keeps_moments_on_the_right_parameter(tmp_path, legacy, freeze):
    tok = ByteTokenizer()
    cfg = PureZyrquenV2Config(vocab_size=tok.vocab_size, d_model=8, n_heads=2,
                              n_layers=1, d_ff=16, base_seq_len=32, max_seq_len=64)
    model = PureNativeTransformerLMV2(cfg, backend="torch", device="cpu")
    trainer = PureContinualTrainerV2(model, tok, lr=0.01, seed=7)
    trainer.train_steps(TEXTS, steps=1, batch_size=1)
    path = tmp_path / "a.pt"
    trainer.save_checkpoint(path)
    tm = trainer.model.torch_model
    want = {n: trainer.optimizer.state[p]["exp_avg"].clone() for n, p in tm.named_parameters()}
    if legacy:
        ck = torch.load(path, map_location="cpu", weights_only=False)
        sd = ck["optimizer_state_dict"]
        ids = dict(zip([n for n, _ in tm.named_parameters()], sd["param_groups"][0]["params"]))
        real = {id(p): n for n, p in tm.named_parameters()}
        order = [real[id(q)] for _, q in tm.parameter_mapping()]
        sd["state"] = {i: sd["state"][ids[n]] for i, n in enumerate(order)}
        path = tmp_path / "b.pt"
        torch.save(ck, path)
    loaded = PureContinualTrainerV2.load_checkpoint(
        path, tok, backend="torch", device="cpu", freeze_lm_head=freeze)
    for n, p in loaded.model.torch_model.named_parameters():
        assert torch.equal(loaded.optimizer.state[p]["exp_avg"], want[n]), n
    loaded.train_steps(TEXTS, steps=1, batch_size=1)
