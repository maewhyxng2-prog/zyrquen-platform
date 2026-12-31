"""CPU-only function signature length audit.
No GPU, no torch, no training, no file written.
Run: python3 scripts/experiments/audit-signature-lengths.py
"""
import collections, json, statistics
from pathlib import Path
def data_path(name):
    p=Path('data/code_repair_v1')/name
    return p if p.exists() else Path(__file__).resolve().parents[2]/'data/code_repair_v1'/name
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8') if l.strip()]
def signature(r): return f"def {r['function_name']}({', '.join(r['args'])}):"
def summarize(name,rows):
    rows=[r for r in rows if r['target'].lstrip().startswith('def ')]
    names=[len(r['function_name']) for r in rows]
    sigs=[len(signature(r)) for r in rows]
    print(name,'rows',len(rows),'name_avg',round(statistics.mean(names),1),'name_max',max(names),
          'signature_avg',round(statistics.mean(sigs),1),'signature_max',max(sigs),
          'args_len',dict(sorted(collections.Counter(len(r['args']) for r in rows).items())))
def main():
    train=load(data_path('train.jsonl')); val=load(data_path('validation.jsonl'))
    summarize('TRAIN_DEF',train)
    summarize('VALIDATION_DEF',val)
    print('AUDIT_SIGNATURE_LENGTHS_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')
if __name__=='__main__': main()
