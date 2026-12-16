"""Localization fix - NEW diagnostic harness code, no model weights, no Gold."""
import ast
from pathlib import Path

def normalize_candidates(raw):
    """Accept symbol OR symbols, list OR single, dict OR list. Returns list[dict]."""
    if raw is None: return []
    if isinstance(raw, dict):
        # single candidate dict
        items=[raw]
    elif isinstance(raw, list):
        items=raw
    else:
        raise ValueError("localized_candidates must be dict or list")
    out=[]
    for it in items:
        if not isinstance(it, dict): raise ValueError(f"candidate must be dict, got {type(it)}")
        sym = it.get("symbol") or it.get("symbols") or it.get("target") or it.get("name")
        # symbols may be list
        if isinstance(sym, list):
            for s in sym: out.append({"file": it.get("file"), "symbol": s, "line": it.get("line",0)})
        elif isinstance(sym, str):
            out.append({"file": it.get("file"), "symbol": sym, "line": it.get("line",0)})
        else:
            raise ValueError(f"candidate missing symbol/symbols: {it!r}")
    return out

def resolve_target(source_text, requested_symbol):
    """Find FunctionDef/ClassDef/Method with exact name. Returns dict or error. Never substitutes another symbol."""
    tree=ast.parse(source_text)
    for node in ast.walk(tree):
        if isinstance(node,(ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name==requested_symbol:
            typ="class" if isinstance(node, ast.ClassDef) else "function"
            return {"symbol": node.name, "type": typ, "lineno": node.lineno, "end_lineno": getattr(node,"end_lineno",None), "ok": True}
    # methods: search inside classes
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub,(ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name==requested_symbol:
                    return {"symbol": sub.name, "type":"method","owner":node.name,"lineno":sub.lineno,"end_lineno":getattr(sub,"end_lineno",None),"ok":True}
    return {"symbol": requested_symbol, "ok": False, "error": "TARGET_NOT_FOUND"}

def validate_resolved(requested, resolved):
    if not resolved.get("ok"): return False, "LOCALIZATION_FAIL: "+resolved.get("error","")
    if resolved["symbol"]!=requested: return False, f"LOCALIZATION_MISMATCH requested={requested} resolved={resolved['symbol']} - STOP, do not substitute"
    return True, "LOCALIZATION_PASS"
