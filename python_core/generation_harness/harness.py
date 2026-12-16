"""Target-aware context extraction - function/class/method. No Gold, no model weights."""
import ast
def extract_context(source_text, symbol):
    tree=ast.parse(source_text)
    # class first (for Point)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name==symbol:
            methods=[n.name for n in node.body if isinstance(n,(ast.FunctionDef, ast.AsyncFunctionDef))]
            seg=ast.get_source_segment(source_text, node) or ""
            return {"symbol":symbol,"type":"class","lineno":node.lineno,"end_lineno":getattr(node,"end_lineno",None),"methods":methods,"context":seg,"context_sha256":__import__("hashlib").sha256(seg.encode()).hexdigest(),"ok":True}
        if isinstance(node,(ast.FunctionDef, ast.AsyncFunctionDef)) and node.name==symbol:
            seg=ast.get_source_segment(source_text, node) or ""
            return {"symbol":symbol,"type":"function","lineno":node.lineno,"end_lineno":getattr(node,"end_lineno",None),"context":seg,"context_sha256":__import__("hashlib").sha256(seg.encode()).hexdigest(),"ok":True}
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub,(ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name==symbol:
                    seg=ast.get_source_segment(source_text, sub) or ""
                    cls_seg=ast.get_source_segment(source_text, node) or ""
                    return {"symbol":symbol,"type":"method","owner":node.name,"lineno":sub.lineno,"end_lineno":getattr(sub,"end_lineno",None),"context":seg,"class_context_lines":len(cls_seg.splitlines()),"context_sha256":__import__("hashlib").sha256(seg.encode()).hexdigest(),"ok":True}
    return {"symbol":symbol,"ok":False,"error":"no_bounded_function_header_or_class_not_found - STOP, do not guess"}
