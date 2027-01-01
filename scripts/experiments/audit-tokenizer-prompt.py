import sys
from pathlib import Path

repo = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo / "python_core"))
from code_repair_evaluator import FOUNDATION_TASKS

VOCAB, BOS, EOS = 258, 256, 257

def encode_prompt(prompt):
    return [BOS] + list(prompt.encode("utf-8")) + [10, 10]

for task in FOUNDATION_TASKS:
    ids = encode_prompt(task.prompt)
    assert ids[0] == BOS, task.id
    assert ids[-2:] == [10, 10], task.id
    assert EOS not in ids, task.id
    assert all(0 <= t < 256 for t in ids[1:-2]), task.id
    assert bytes(ids[1:-2]).decode("utf-8") == task.prompt, task.id
    print(task.id, "PROMPT_BYTES", len(task.prompt.encode("utf-8")),
          "IDS_LEN", len(ids), "FIRST", ids[0], "LAST2", ids[-2:])

sample = "def add(a, b):\n    return a + b"
seq = [BOS] + list(("prompt" + "\n\n" + sample).encode("utf-8")) + [EOS]
assert seq[0] == BOS and seq[-1] == EOS
assert bytes(seq[1:-1]).decode("utf-8") == "prompt\n\n" + sample
print("VOCAB", VOCAB, "BOS", BOS, "EOS", EOS)
print("SEQUENCE_FORMAT [256] + prompt + [10, 10] + target + [257]")
print("TOKENIZER_PROMPT_AUDIT PASS")
