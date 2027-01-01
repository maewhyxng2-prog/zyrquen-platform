"""CPU-only preview of TARGETED2_BODY1 row selection.

Replicates the selection logic in
scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell-v2.py:
same family order, seed 20270101, shuffle, then stable sort preferring
function names absent from validation.

Assumes Colab train order equals data/code_repair_v1/train.jsonl order.
No GPU, no torch, no training, no file written.

Run from repo root:
    python3 scripts/experiments/preview-targeted2-selection.py
"""

import ast
import collections
import json
import random
from pathlib import Path

FAMILIES = [
    'contains_value', 'average_or_zero', 'lookup_default', 'max_or_default',
    'first_or_default', 'get_or_default', 'safe_divide', 'merge_override',
    'unique_preserve', 'flatten_once', 'count_above', 'remove_value',
    'sum_even', 'sign_label',
]
ROWS_PER_FAMILY = 12
SEED = 20270101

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
    print('TARGETED2_PREVIEW seed', SEED, 'families', len(FAMILIES),
          'per_family', ROWS_PER_FAMILY)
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
        in_val = sum(1 for r in rows if r['function_name'] in val_funcs)
        patterns = collections.Counter(body_pattern(r['target']) for r in rows)
        categories = collections.Counter(r['category'] for r in rows)
        sizes = [len(r['target'].encode('utf-8')) for r in rows]
        print('FAMILY', family, 'selected', len(rows),
              'function_in_val', in_val,
              'patterns', len(patterns),
              'target_bytes_avg', round(sum(sizes) / len(sizes), 1),
              'categories', dict(sorted(categories.items())))
        print('  top_patterns', patterns.most_common(3))
        print('  ids', [r['id'] for r in rows])
        print('  functions', [r['function_name'] for r in rows])
    assert len(selected) == 168
    print('TARGETED2_PREVIEW_ROWS', len(selected))
    print('TARGETED2_PREVIEW_FUNCTION_IN_VAL',
          sum(1 for r in selected if r['function_name'] in val_funcs), '/', len(selected))
    print('TARGETED2_PREVIEW_CATEGORIES',
          dict(sorted(collections.Counter(r['category'] for r in selected).items())))
    print('TARGETED2_PREVIEW_PATTERNS_TOTAL',
          len({body_pattern(r['target']) for r in selected}))
    print('PREVIEW_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')

if __name__ == '__main__':
    main()
