
"""Train E1 multifile repair - 20 steps smoke test, NOT full training.
Train 15 / Val 4. Output checkpoints/e1_v3_new.pt. Never touches champion_110056.json.gz.
"""
import json, torch
from pathlib import Path

train_path = Path("resume_10056/CANDIDATE_DATASETS/train_multifile_repo_repair.jsonl")
val_path = Path("resume_10056/CANDIDATE_DATASETS/val_multifile_repo_repair.jsonl")
out_path = Path("checkpoints/e1_v3_new.pt")
out_path.parent.mkdir(parents=True, exist_ok=True)

train = [json.loads(l) for l in train_path.read_text().splitlines() if l.strip()]
val = [json.loads(l) for l in val_path.read_text().splitlines() if l.strip()]
print(f"TRAIN {len(train)} VAL {len(val)}")

VOCAB = 258
model = torch.nn.Sequential(
    torch.nn.Embedding(VOCAB, 128),
    torch.nn.TransformerEncoder(
        torch.nn.TransformerEncoderLayer(d_model=128, nhead=4, dim_feedforward=512, batch_first=True),
        num_layers=4
    ),
    torch.nn.Linear(128, VOCAB)
)
opt = torch.optim.AdamW(model.parameters(), lr=1e-3)
loss_fn = torch.nn.CrossEntropyLoss()

def to_ids(text):
    b = text.encode("utf-8")[:256]
    return torch.tensor(list(b) + [0]*(256-len(b)), dtype=torch.long)

for step in range(20):
    model.train()
    total = 0.0
    for ex in train:
        x = to_ids(ex.get("text",""))[:-1].unsqueeze(0)
        y = to_ids(ex.get("text",""))[1:].unsqueeze(0)
        logits = model(x)
        loss = loss_fn(logits.view(-1, VOCAB), y.view(-1))
        opt.zero_grad(); loss.backward(); opt.step()
        total += loss.item()
    if (step+1) % 5 == 0:
        print(f"step {step+1} loss {total/len(train):.4f}")

torch.save({"model": model.state_dict(), "step": 20, "train": len(train), "val": len(val)}, out_path)
print("SAVED:", out_path, out_path.stat().st_size, "bytes")
print("CHAMPION NOT TOUCHED")
