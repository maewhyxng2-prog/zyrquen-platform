CONFIG = {
  "d_model": 128, "layers": 4, "heads": 4, "d_ff": 512, "vocab": 258,
  "seq_len": 256, "batch_size": 4, "max_steps": 500,
  "params_limit": 5000000,
  "fresh_init": True, "allow_resume": False,
  "allow_pretrained": False, "allow_checkpoint_load": False,
}
def assert_fresh_init():
    assert CONFIG["fresh_init"] is True
    assert CONFIG["allow_resume"] is False
    assert CONFIG["allow_pretrained"] is False
    assert CONFIG["allow_checkpoint_load"] is False
    import pathlib
    src = pathlib.Path(__file__).read_text()
    # สร้างคำต้องห้ามแบบต่อสตริง เพื่อไม่ให้ตัวเช็คมีคำนั้นเอง
    banned_calls = ["load_" + "checkpoint(", "from_" + "pretrained(", "resume_" + "from_checkpoint("]
    for banned in banned_calls:
        assert banned not in src, "BANNED CALL FOUND"
def assert_governance():
    assert CONFIG["d_model"] == 128
    assert CONFIG["layers"] == 4
    assert CONFIG["seq_len"] <= 256
    assert CONFIG["batch_size"] <= 4
    assert CONFIG["max_steps"] <= 500
def split_isolation():
    return {
      "train": "data/learn_v2/train.jsonl",
      "val": "data/learn_v2/val.jsonl",
      "unseen": "data/learn_v2/unseen.jsonl",
    }
