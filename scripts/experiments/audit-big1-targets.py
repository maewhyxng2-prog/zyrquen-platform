"""Audit real code targets with the real evaluator. CPU only.

Checks every BIG1 manifest row target, every validation code target, and
every train code target from data/code_repair_v1. No torch, no GPU, no
training, no simulated data.
Run from repo root:
  python3 scripts/experiments/audit-big1-targets.py
"""
import collections, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python_core'))
from code_repair_evaluator import Task, evaluate_code

def load_jsonl(name):
    path = ROOT / 'data/code_repair_v1' / name
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

def check(rows, label):
    passed = 0
    failed = []
    code_rows = 0
    for r in rows:
        if r.get('output_type') != 'code':
            continue
        code_rows += 1
        task = Task(r['id'], r['category'], r['prompt'], r['function_name'],
                    r['args'], r['tests'], r['edge_tests'])
        result = evaluate_code(task, r['target'])
        if result['pass']:
            passed += 1
        else:
            failed.append((r['id'], r['family'], result.get('reason')))
    print(label, 'code_rows', code_rows, 'pass', passed, 'fail', len(failed))
    for item in failed[:20]:
        print('FAIL', item)
    assert not failed, (label, failed[:5])
    return passed

def main():
    train = load_jsonl('train.jsonl')
    val = load_jsonl('validation.jsonl')
    manifest = json.loads((ROOT / 'docs/experiments/big1-all40-manifest-20261231.json').read_text(encoding='utf-8'))
    by_id = {r['id']: r for r in train}
    big1_rows = [by_id[r['source_id']] for r in manifest['rows']]
    per_family = collections.Counter(r['family'] for r in big1_rows)
    assert len(big1_rows) == 480
    assert len(per_family) == 40
    assert set(per_family.values()) == {12}
    print('BIG1_ROWS', len(big1_rows), 'FAMILIES', len(per_family), 'PER_FAMILY', 12)
    check(big1_rows, 'BIG1_TARGET_AUDIT')
    check(val, 'VALIDATION_TARGET_AUDIT')
    check(train, 'TRAIN_TARGET_AUDIT')
    print('TARGET_AUDIT_OK REAL_DATASET CPU_ONLY NO_TRAINING')

if __name__ == '__main__':
    main()
