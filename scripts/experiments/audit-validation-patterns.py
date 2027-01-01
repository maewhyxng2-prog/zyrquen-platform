"""CPU-only validation body-pattern audit.
No GPU, no torch, no training, no file written.
Run: python3 scripts/experiments/audit-validation-patterns.py
"""
import ast, collections, json
from pathlib import Path
def data_path(name):
    p=Path('data/code_repair_v1')/name
    return p if p.exists() else Path(__file__).resolve().parents[2]/'data/code_repair_v1'/name
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8') if l.strip()]
def pattern(t):
    if not t.lstrip().startswith('def '): return 'NON_DEF'
    fn=ast.parse(t).body[0]
    return '>'.join(type(n).__name__ for n in fn.body)
def main():
    val=load(data_path('validation.jsonl'))
    print('VALIDATION_ROWS',len(val))
    print('VALIDATION_PATTERNS',dict(sorted(collections.Counter(pattern(r['target']) for r in val).items())))
    for category in sorted({r['category'] for r in val}):
        rows=[r for r in val if r['category']==category]
        print('CATEGORY',category,len(rows),dict(sorted(collections.Counter(pattern(r['target']) for r in rows).items())))
    print('AUDIT_VALIDATION_PATTERNS_DONE CPU_ONLY NO_TRAINING NO_FILE_WRITTEN')
if __name__=='__main__': main()
