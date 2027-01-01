"""Verify BIG1 manifest against the real dataset files. CPU only.

No torch, no GPU, no training, no simulated data. Recomputes the exact
BIG1 selection from data/code_repair_v1/train.jsonl and compares it with
docs/experiments/big1-all40-manifest-20261231.json.
Run from repo root:
  python3 scripts/experiments/verify-big1-manifest.py
"""
import ast, collections, hashlib, json, random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = ROOT / 'docs/experiments/big1-all40-manifest-20261231.json'
TRAIN_PATH = ROOT / 'data/code_repair_v1/train.jsonl'
VAL_PATH = ROOT / 'data/code_repair_v1/validation.jsonl'
CELL_PATH = ROOT / 'scripts/experiments/zyrquen-big1-all40-body1-from-cr4-cell.py'

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]

def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))
    assert manifest['experiment'] == 'BIG1_ALL40_BODY1'
    assert manifest['status'] == 'NOT_RUN_GPU_OUT'
    assert sha256(CELL_PATH) == manifest['cell_sha256'], 'cell sha mismatch'
    assert sha256(TRAIN_PATH) == manifest['train_sha256'], 'train sha mismatch'
    assert sha256(VAL_PATH) == manifest['validation_sha256'], 'validation sha mismatch'
    print('BIG1_MANIFEST_SHA_OK cell train validation')

    train = load_jsonl(TRAIN_PATH)
    val = load_jsonl(VAL_PATH)
    families = sorted({r['family'] for r in train})
    assert families == manifest['families']
    assert len(families) == 40
    val_funcs = {r['function_name'] for r in val}
    val_prompts = {r['prompt'] for r in val}

    rng = random.Random(manifest['seed'])
    expected = []
    for family in families:
        source = [r for r in train
                  if r.get('family') == family
                  and r.get('target', '').lstrip().startswith('def ')
                  and r.get('prompt') not in val_prompts]
        rng.shuffle(source)
        source.sort(key=lambda r: r.get('function_name') in val_funcs)
        assert len(source) >= manifest['rows_per_family'], (family, len(source))
        for i, r in enumerate(source[:manifest['rows_per_family']]):
            fn = ast.parse(r['target']).body[0]
            assert fn.name == r['function_name']
            assert [a.arg for a in fn.args.args] == list(r['args'])
            expected.append({
                'big1_id': f'big1_all40_body1_{family}_{i:02d}',
                'source_id': r['id'],
                'family': family,
                'category': r['category'],
                'function_name': r['function_name'],
                'args': list(r['args']),
            })

    assert expected == manifest['rows'], 'manifest rows do not match real dataset selection'
    assert len(expected) == manifest['total_rows'] == 480
    categories = dict(sorted(collections.Counter(r['category'] for r in expected).items()))
    assert categories == manifest['categories']
    function_in_val = sum(1 for r in expected if r['function_name'] in val_funcs)
    assert function_in_val == manifest['function_in_validation']
    print('BIG1_MANIFEST_ROWS', len(expected), 'families', len(families))
    print('BIG1_MANIFEST_CATEGORIES', categories)
    print('BIG1_MANIFEST_FUNCTION_IN_VAL', function_in_val, '/', len(expected))
    print('BIG1_MANIFEST_OK REAL_DATASET CPU_ONLY NO_TRAINING')

if __name__ == '__main__':
    main()
