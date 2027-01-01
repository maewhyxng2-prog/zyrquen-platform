"""CPU-only preview of uncovered body-pattern families.

Preparation only. This is not approved training data and must not be trained
before TARGETED2_BODY1 is measured against BASE_CR4.

No GPU, no torch, no training, no file written.
Run from repo root:
    python3 scripts/experiments/preview-uncovered-pattern-selection.py
"""

import ast
import collections
import json
import random
from pathlib import Path

FAMILIES = [
    'count_by_word', 'group_by_key', 'merge_unique', 'product_or_one',
    'parse_int_or', 'index_or_default', 'factorial_guard', 'discount',
]
ROWS_PER_FAMILY = 12
SEED = 20270102

def data_path(name):
    cwd_path = Path('data/code_repair_v1') / name
    if cwd_path.exists():
        return cwd_path
    return Path(__file__).resolve().parents[2] / 'data/code_repair_v1' / name

def load_jsonl(path):
    return [json.loads(line) for line in open(path, encoding='utf-8') if line.strip()]

def body_pattern(target):
    fn = ast.parse(target).body[0]
    return '>'.join(type(node).__name__ for node in fn.body)

def main():
    train = load_jsonl(data_path('train.jsonl'))
    val = load_jsonl(data_path('validation.jsonl'))
    val_funcs = {r['function_name'] for r in val}
    val_prompts = {r['prompt'] for r in val}
    rng = random.Random(SEED)
    selected = []
    print('UNCOVERED_PREVIEW seed', SEED, 'families', len(FAMILIES),
          'per_family', ROWS_PER_FAMILY, 'status NOT_APPROVED_TO_TRAIN')
    for family in FAMILIES:
        source = [r for r in train
                  if r.get('family') == family
                  and r.get('target', '').lstrip().startswith('def ')
                  and r.get('prompt') not in val_prompts]
        rng.shuffle(source)
        source.sort(key=lambda r: r.get('function_name') in val_funcs)
        assert len(source) >= ROWS_PER_FAMILY, (family, len(source))
        rows = source[:ROWS_PER_FAMILY]
        selected.extend(rows)
        sizes = [len(r['target'].encode('utf-8')) for r in rows]
        print('FAMILY', family, 'available', len(source), 'selected', len(rows),
              'function_in_val', sum(1 for r in rows if r['function_name'] in val_funcs),
              'pattern', body_pattern(rows[0]['target']),
              'target_bytes_avg', round(sum(sizes) / len(sizes), 1),
              'categories', dict(sorted(collections.Counter(r['category'] for r in rows).items())))
        print('  ids', [r['id'] for r in rows])
    print('UNCOVERED_PREVIEW_ROWS', len(selected))
    print('UNCOVERED_PREVIEW_FUNCTION_IN_VAL',
          sum(1 for r in selected if r['function_name'] in val_funcs), '/', len(selected))
    print('UNCOVERED_PREVIEW_CATEGORIES',
          dict(sorted(collections.Counter(r['category'] for r in selected).items())))
    print('UNCOVERED_PREVIEW_PATTERNS',
          dict(sorted(collections.Counter(body_pattern(r['target']) for r in selected).items())))
    print('PREVIEW_DONE CPU_ONLY NOT_APPROVED_TO_TRAIN NO_FILE_WRITTEN')

if __name__ == '__main__':
    main()
