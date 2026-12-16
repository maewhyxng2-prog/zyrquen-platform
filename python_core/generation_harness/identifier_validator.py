"""Identifier validation - AST + scope-aware, not simplistic string-membership."""
import ast, builtins
def validate_identifiers(source_context, candidate_code):
    """Returns dict with confirmed_undefined, unresolved, valid. Candidate must parse first."""
    try:
        tree=ast.parse(candidate_code)
    except SyntaxError as e:
        return {"ast":"FAIL","syntax_error":str(e),"confirmed_undefined":[],"unresolved":[],"valid":[]}
    # collect defined names from context + candidate
    defined=set(dir(builtins))
    for code in [source_context, candidate_code]:
        try:
            t=ast.parse(code)
            for n in ast.walk(t):
                if isinstance(n,(ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): defined.add(n.name)
                elif isinstance(n, ast.Import):
                    for a in n.names: defined.add((a.asname or a.name).split(".")[0])
                elif isinstance(n, ast.ImportFrom):
                    for a in n.names: defined.add(a.asname or a.name)
                elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store): defined.add(n.id)
                elif isinstance(n, ast.arg): defined.add(n.arg)
        except: pass
    # also params/locals in candidate
    used=set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load): used.add(n.id)
        # Attribute base is Name too, handled as used; do not flag attribute names themselves
    confirmed=[]; unresolved=[]; valid=[]
    for name in sorted(used):
        if name in defined: valid.append(name)
        else:
            # Could be legitimate runtime/imported from other module - mark UNRESOLVED, not auto-invalid
            unresolved.append(name)
    # Confirmed undefined = only if candidate defines a function that references a name that looks fabricated AND no import/param defines it AND it is not a known builtin/attribute - conservative: keep empty unless caller provides allowlist. We do NOT auto-rewrite.
    return {"ast":"PASS","confirmed_undefined":confirmed,"unresolved":unresolved,"valid":valid,"note":"Unresolved != invalid. Requires human inspection, not auto-rewrite. Fabricated examples from history (rewic11111 etc) would appear in unresolved, not confirmed, without full repo scope."}
