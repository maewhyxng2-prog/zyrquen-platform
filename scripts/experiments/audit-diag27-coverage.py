"""CPU-only coverage audit for diag27 versus TARGETED2_BODY1.

No GPU, no torch, no training, no file written.
Run from repo root:
    python3 scripts/experiments/audit-diag27-coverage.py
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
VAL12_IDS = [
    'crv1_regression_0161', 'crv1_regression_0060', 'crv1_regression_0058',
    'crv1_regression_0006', 'crv1_refactoring_0039', 'crv1_refactoring_0006',
    'crv1_refactoring_0033', 'crv1_refactoring_0157', 'crv1_specification_0078',
    'crv1_specification_0303', 'crv1_specification_0102', 'crv1_specification_0267',
]
VAL18_IDS = [
    'crv1_regression_0161', 'crv1_regression_0162', 'crv1_regression_0117',
    'crv1_regression_0179', 'crv1_regression_0103', 'crv1_regression_0096',
    'crv1_refactoring_0039', 'crv1_refactoring_0109', 'crv1_refactoring_0196',
    'crv1_refactoring_0150', 'crv1_refactoring_0104', 'crv1_refactoring_0020',
    'crv1_specification_0078', 'crv1_specification_0145', 'crv1_specification_0032',
    'crv1_specification_0366', 'crv1_specification_0017', 'crv1_specification_0111',
]
BASE_PASS_ID = 'crv1_regression_0006'

def data_path(name):
    cwd_path = Path('data/code_repair_v1') / name
    if cwd_path.exists():
        return cwd_path
    return Path(__file__).resolve().parents[2] / 'data/code_repair_v1' / name

def load_jsonl(path):
    return [json.loads(line) for line in open(path, encoding='utf-8') if line.strip()]

def body_pattern(target):
    if not target.lstrip().startswith('def '):
        return 'NON_DEF'
    fn = ast.parse(target).body[0]
    return '>'.join(type(node).__name__ for node in fn.body)

def targeted_selection(train, val):
    val_funcs = {r['function_name'] for r in val}
    val_prompts = {r['prompt'] for r in val}
    rng = random.Random(20270101)
    selected = []
    for family in FAMILIES:
        source = [r for r in train
                  if r.get('family') == family
                  and r.get('target', '').lstrip().startswith('def ')
                  and r.get('prompt') not in val_prompts]
        rng.shuffle(source)
        source.sort(key=lambda r: r.get('function_name') in val_funcs)
        selected.extend(source[:12])
    return selected

def main():
    train = load_jsonl(data_path('train.jsonl'))
    val = load_jsonl(data_path('validation.jsonl'))
    val_by_id = {r['id']: r for r in val}
    diag_ids = list(dict.fromkeys(VAL12_IDS + VAL18_IDS))
    diag = [val_by_id[i] for i in diag_ids]
    selected = targeted_selection(train, val)
    selected_funcs = {r['function_name'] for r in selected}
    selected_patterns = {body_pattern(r['target']) for r in selected}
    print('DIAG27_ROWS', len(diag))
    print('DIAG27_CATEGORIES', dict(sorted(collections.Counter(r['category'] for r in diag).items())))
    print('DIAG27_FAMILIES', dict(sorted(collections.Counter(r['family'] for r in diag).items())))
    family_covered = [r for r in diag if r['family'] in FAMILIES]
    pattern_covered = [r for r in diag if body_pattern(r['target']) in selected_patterns]
    func_covered = [r for r in diag if r['function_name'] in selected_funcs]
    print('DIAG27_FAMILY_COVERED_BY_TARGETED2', len(family_covered), '/', len(diag))
    print('DIAG27_PATTERN_COVERED_BY_TARGETED2', len(pattern_covered), '/', len(diag))
    print('DIAG27_FUNCTION_IN_SELECTED_TARGETED2', len(func_covered), '/', len(diag))
    print('DIAG27_UNCOVERED_FAMILIES',
          sorted({r['family'] for r in diag if r['family'] not in FAMILIES}))
    print('DIAG27_UNCOVERED_PATTERNS',
          sorted({body_pattern(r['target']) for r in diag} - selected_patterns))
    for r in diag:
        print('DIAG_ROW', r['id'], r['category'], r['family'], r['function_name'],
              'family_covered', r['family'] in FAMILIES,
              'pattern', body_pattern(r['target']),
              'pattern_covered', body_pattern(r['target']) in selected_patterns,
              'function_in_selected', r['function_name'] in selected_funcs,
              'base_pass', r['id'] == BASE_PASS_ID)
    print('AUDIT_DIAG27_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')

if __name__ == '__main__':
    main()
