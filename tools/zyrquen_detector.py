import ast, pathlib

def check_repo(base: pathlib.Path):
    files = sorted([p for p in base.rglob("*.py") if ".git" not in p.parts and "__pycache__" not in p.parts])
    # 1. Kwarg cross-file
    all_funcs = {}
    file_imports = {}
    for p in files:
        rel = str(p.relative_to(base))
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="surrogateescape"))
        except:
            continue
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in n.args.args] + [a.arg for a in n.args.kwonlyargs]
                all_funcs.setdefault(n.name, []).append((rel, set(args), n.args.kwarg is not None))
        imports = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module:
                for a in n.names:
                    imports[a.asname or a.name] = (n.module, a.name)
        file_imports[rel] = imports
    kwarg_found = []
    for p in files:
        rel = str(p.relative_to(base))
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="surrogateescape"))
        except:
            continue
        local = {}
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = [a.arg for a in n.args.args] + [a.arg for a in n.args.kwonlyargs]
                local[n.name] = (set(args), n.args.kwarg is not None)
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                fname = n.func.id
                # FIX: import มาก่อน local method เพราะ method ต้องเรียกด้วย self.
                info = None
                if fname in file_imports.get(rel, {}):
                    _, orig = file_imports[rel][fname]
                    if orig in all_funcs:
                        _, a, k = all_funcs[orig][0]
                        info = (a, k)
                if not info:
                    info = local.get(fname)
                if not info and fname in file_imports.get(rel, {}):
                    _, orig = file_imports[rel][fname]
                    if orig in all_funcs:
                        _, a, k = all_funcs[orig][0]
                        info = (a, k)
                if info:
                    allowed, has_kwargs = info
                    if has_kwargs:
                        continue
                    for kw in n.keywords:
                        if kw.arg and kw.arg not in allowed:
                            kwarg_found.append({"type": "kwarg", "file": rel, "func": fname, "kwarg": kw.arg, "line": n.lineno})
    print(f"KWARG_REAL {len(kwarg_found)}")
    for f in kwarg_found:
        print(f)
    return kwarg_found

if __name__ == "__main__":
    import sys
    check_repo(pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/content/unseen_repo"))
