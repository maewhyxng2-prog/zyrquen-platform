"""CPU-only family and body-pattern map for Code Repair Dataset V1.

No GPU, no torch, no training, no file written.
Run from repo root:
    python3 scripts/experiments/audit-family-patterns.py
"""

import ast
import collections
import json
from pathlib import Path

TARGETED2_FAMILIES = {
    'contains_value', 'average_or_zero', 'lookup_default', 'max_or_default',
    'first_or_default', 'get_or_default', 'safe_divide', 'merge_override',
    'unique_preserve', 'flatten_once', 'count_above', 'remove_value',
    'sum_even', 'sign_label',
}
DIAG_UNCOVERED_FAMILIES = {
    'discount', 'group_by_key', 'map_add', 'merge_unique', 'min_or_default',
    'parse_int_or', 'sort_by_length', 'title_words',
}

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

def main():
    train = load_jsonl(data_path('train.jsonl'))
    val = load_jsonl(data_path('validation.jsonl'))
    val_funcs = {r['function_name'] for r in val}
    val_prompts = {r['prompt'] for r in val}
    families = sorted({r['family'] for r in train})
    all_patterns = collections.Counter()
    print('FAMILY_PATTERN_MAP families', len(families))
    for family in families:
        rows = [r for r in train if r['family'] == family
                and r['target'].lstrip().startswith('def ')
                and r['prompt'] not in val_prompts]
        patterns = collections.Counter(body_pattern(r['target']) for r in rows)
        all_patterns.update(patterns)
        clean_name = sum(1 for r in rows if r['function_name'] not in val_funcs)
        sizes = [len(r['target'].encode('utf-8')) for r in rows]
        tag = 'TARGETED2' if family in TARGETED2_FAMILIES else (
            'DIAG_UNCOVERED' if family in DIAG_UNCOVERED_FAMILIES else '-')
        print('FAMILY', family, tag, 'available', len(rows),
              'function_not_in_val', clean_name,
              'patterns', len(patterns),
              'target_bytes_avg', round(sum(sizes) / len(sizes), 1) if sizes else 0,
              'top_pattern', patterns.most_common(1))
    print('ALL_BODY_PATTERNS', len(all_patterns))
    for pattern, count in all_patterns.most_common():
        print('PATTERN', pattern, count)
    print('AUDIT_FAMILY_PATTERNS_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')

if __name__ == '__main__':
    main()
