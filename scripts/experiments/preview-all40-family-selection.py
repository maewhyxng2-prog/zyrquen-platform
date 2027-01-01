"""CPU-only preview of all 40 families, 12 rows each.

Preparation only. NOT APPROVED TO TRAIN. Measure TARGETED2_BODY1 first.
No GPU, no torch, no training, no file written.
Run: python3 scripts/experiments/preview-all40-family-selection.py
"""
import ast, collections, json, random
from pathlib import Path
ROWS_PER_FAMILY=12
SEED=20270103
def data_path(name):
    p=Path('data/code_repair_v1')/name
    return p if p.exists() else Path(__file__).resolve().parents[2]/'data/code_repair_v1'/name
def load(p): return [json.loads(l) for l in open(p,encoding='utf-8') if l.strip()]
def pattern(t):
    fn=ast.parse(t).body[0]
    return '>'.join(type(n).__name__ for n in fn.body)
def main():
    train=load(data_path('train.jsonl')); val=load(data_path('validation.jsonl'))
    val_funcs={r['function_name'] for r in val}; val_prompts={r['prompt'] for r in val}
    families=sorted({r['family'] for r in train})
    rng=random.Random(SEED); selected=[]
    print('ALL40_PREVIEW seed',SEED,'families',len(families),'per_family',ROWS_PER_FAMILY,'status NOT_APPROVED_TO_TRAIN')
    for family in families:
        source=[r for r in train if r['family']==family and r['target'].lstrip().startswith('def ') and r['prompt'] not in val_prompts]
        rng.shuffle(source); source.sort(key=lambda r:r['function_name'] in val_funcs)
        assert len(source)>=ROWS_PER_FAMILY,(family,len(source))
        rows=source[:ROWS_PER_FAMILY]; selected.extend(rows)
        print('FAMILY',family,'available',len(source),'function_in_val',sum(r['function_name'] in val_funcs for r in rows),'pattern',pattern(rows[0]['target']))
    sizes=[len(r['target'].encode()) for r in selected]
    print('ALL40_PREVIEW_ROWS',len(selected))
    print('ALL40_PREVIEW_FUNCTION_IN_VAL',sum(r['function_name'] in val_funcs for r in selected),'/',len(selected))
    print('ALL40_PREVIEW_CATEGORIES',dict(sorted(collections.Counter(r['category'] for r in selected).items())))
    print('ALL40_PREVIEW_PATTERNS',dict(sorted(collections.Counter(pattern(r['target']) for r in selected).items())))
    print('ALL40_PREVIEW_TARGET_BYTES_AVG',round(sum(sizes)/len(sizes),1),'MAX',max(sizes))
    print('PREVIEW_DONE CPU_ONLY NOT_APPROVED_TO_TRAIN NO_FILE_WRITTEN')
if __name__=='__main__': main()
