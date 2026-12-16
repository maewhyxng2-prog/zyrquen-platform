import os, sys, json
import ast as _ast
def parse_test_list(v):
    if v is None: return []
    if isinstance(v, list): return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        s=v.strip()
        if not s: return []
        try:
            o=json.loads(s)
            return [str(x).strip() for x in o] if isinstance(o,list) else [str(o).strip()]
        except Exception: pass
        try:
            o=_ast.literal_eval(s)
            return [str(x).strip() for x in o] if isinstance(o,(list,tuple)) else [str(o).strip()]
        except Exception: pass
        return [s]
    return [str(v).strip()]
, hashlib, ...
