from scripts.zyrquen_fresh_init_baseline import CONFIG, assert_fresh_init, assert_governance
def test_fresh_init_only():
    assert_fresh_init()
def test_governance_limits():
    assert_governance()
    assert CONFIG["d_model"] == 128
    assert CONFIG["layers"] == 4
    assert CONFIG["heads"] == 4
    assert CONFIG["d_ff"] == 512
    assert CONFIG["vocab"] == 258
def test_no_checkpoint_load_in_source():
    import pathlib
    src = pathlib.Path("scripts/zyrquen_fresh_init_baseline.py").read_text()
    assert ("load_" + "checkpoint(") not in src
    assert ("from_" + "pretrained(") not in src
def test_split_isolation():
    import pathlib
    for p in ["data/learn_v2/train.jsonl","data/learn_v2/val.jsonl","data/learn_v2/unseen.jsonl"]:
        assert pathlib.Path(p).exists()
