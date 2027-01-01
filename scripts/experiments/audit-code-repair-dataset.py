"""CPU-only audit for ZYRQUEN Code Repair Dataset V1.

Run from repo root:
    python3 scripts/experiments/audit-code-repair-dataset.py

No GPU, no torch, no training, no file written.
"""

import argparse
import ast
import collections
import json
from pathlib import Path

TARGETED2_FAMILIES = [
    'contains_value', 'average_or_zero', 'lookup_default', 'max_or_default',
    'first_or_default', 'get_or_default', 'safe_divide', 'merge_override',
    'unique_preserve', 'flatten_once', 'count_above', 'remove_value',
    'sum_even', 'sign_label',
]

def default_path(name):
    cwd_path = Path('data/code_repair_v1') / name
    if cwd_path.exists():
        return cwd_path
    return Path(__file__).resolve().parents[2] / 'data/code_repair_v1' / name

def load_jsonl(path):
    rows = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows

def summarize(name, rows):
    print(f'== {name} rows {len(rows)}')
    print('categories', dict(sorted(collections.Counter(r.get('category') for r in rows).items())))
    print('families', len({r.get('family') for r in rows}))
    print('args_len', dict(sorted(collections.Counter(len(r.get('args', [])) for r in rows).items())))
    sizes = [len(r.get('target', '').encode('utf-8')) for r in rows]
    if sizes:
        print('target_bytes avg', round(sum(sizes) / len(sizes), 1), 'max', max(sizes))
    parse_errors = name_mismatch = args_mismatch = non_def_targets = 0
    for r in rows:
        if not r.get('target', '').lstrip().startswith('def '):
            non_def_targets += 1
            continue
        try:
            fn = ast.parse(r.get('target', '')).body[0]
        except Exception:
            parse_errors += 1
            continue
        if getattr(fn, 'name', None) != r.get('function_name'):
            name_mismatch += 1
        if [a.arg for a in fn.args.args] != list(r.get('args', [])):
            args_mismatch += 1
    print('target_non_def', non_def_targets)
    print('target_def_parse_errors', parse_errors)
    print('target_name_mismatch', name_mismatch)
    print('target_args_mismatch', args_mismatch)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--train', default=str(default_path('train.jsonl')))
    parser.add_argument('--validation', default=str(default_path('validation.jsonl')))
    args = parser.parse_args()
    train = load_jsonl(args.train)
    val = load_jsonl(args.validation)
    print('TRAIN_FILE', args.train)
    print('VALIDATION_FILE', args.validation)
    summarize('train', train)
    summarize('validation', val)
    train_prompts = {r.get('prompt') for r in train}
    val_prompts = {r.get('prompt') for r in val}
    train_funcs = {r.get('function_name') for r in train}
    val_funcs = {r.get('function_name') for r in val}
    train_ids = {r.get('id') for r in train}
    val_ids = {r.get('id') for r in val}
    print('overlap_ids', len(train_ids & val_ids))
    print('overlap_prompts', len(train_prompts & val_prompts))
    print('overlap_function_names', len(train_funcs & val_funcs))
    print('== targeted2_family_availability')
    for family in TARGETED2_FAMILIES:
        rows = [r for r in train if r.get('family') == family
                and r.get('target', '').lstrip().startswith('def ')
                and r.get('prompt') not in val_prompts]
        clean_name = [r for r in rows if r.get('function_name') not in val_funcs]
        print(family, 'available', len(rows), 'function_not_in_val', len(clean_name),
              'need', 12, 'ok', len(rows) >= 12)
    print('AUDIT_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')

if __name__ == '__main__':
    main()
