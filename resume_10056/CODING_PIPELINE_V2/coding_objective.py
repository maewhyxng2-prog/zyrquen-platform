"""Coding objective & coding-first evaluation helpers for ZYRQUEN V2."""

import ast
import importlib
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

REPO = Path("/content/zq")
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "python_core") not in sys.path:
    sys.path.insert(0, str(REPO / "python_core"))

import v2.run_zyrquen_v2_experiment as exp_mod


def _fallback_extract_fn(txt: str) -> str:
    return txt or ""


def _fallback_run_sandbox(code_str: str, test_code: str) -> Tuple[bool, str]:
    ns: Dict[str, Any] = {}
    try:
        exec(code_str or "", ns)
        if test_code:
            exec(test_code, ns)
        return True, "ok"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _fallback_classify_err(ok: bool, msg: str) -> str:
    if ok:
        return "passed"
    for et in ("SyntaxError", "NameError", "TypeError", "AssertionError"):
        if et in str(msg):
            return et
    return "other"


def resolve_sandbox_tools() -> Tuple[
    Callable[[str], str],
    Callable[[str, str], Tuple[bool, str]],
    Callable[[bool, str], str],
]:
    extract_fn = getattr(exp_mod, "extract_first_python_function", None)
    run_fn = getattr(exp_mod, "run_code_in_sandbox", None)
    cls_fn = getattr(exp_mod, "classify_sandbox_failure", None)

    if not (callable(extract_fn) and callable(run_fn) and callable(cls_fn)):
        for mod_name in ("v2.zyrquen_v2_suite", "v2.native_pipeline", "v2.zyrquen_v2_longctx_bench"):
            try:
                sub = importlib.import_module(mod_name)
            except Exception:
                continue
            if not callable(extract_fn) and callable(getattr(sub, "extract_first_python_function", None)):
                extract_fn = getattr(sub, "extract_first_python_function")
            if not callable(run_fn) and callable(getattr(sub, "run_code_in_sandbox", None)):
                run_fn = getattr(sub, "run_code_in_sandbox")
            if not callable(cls_fn) and callable(getattr(sub, "classify_sandbox_failure", None)):
                cls_fn = getattr(sub, "classify_sandbox_failure")

    return (
        extract_fn if callable(extract_fn) else _fallback_extract_fn,
        run_fn if callable(run_fn) else _fallback_run_sandbox,
        cls_fn if callable(cls_fn) else _fallback_classify_err,
    )


def split_python_function_prompt_target(func_code: str) -> Tuple[str, str]:
    """Split a valid Python function into prompt prefix and target completion without mutating code semantics."""
    ast.parse(func_code)
    lines = func_code.splitlines(keepends=True)
    if len(lines) < 2:
        raise ValueError("Function snippet must contain header and body line")
    header = lines[0]
    body = "".join(lines[1:])
    ret_idx = body.find("return ")
    if ret_idx != -1:
        cut = ret_idx + len("return ")
        return header + body[:cut], body[cut:]
    return header, body


def build_coding_pairs(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build verified (prompt, target) pairs from AST-valid Python records."""
    pairs: List[Dict[str, Any]] = []
    for rec in records:
        if not rec.get("is_python_ast_valid"):
            continue
        code = rec.get("text") or rec.get("code") or ""
        prompt, target = split_python_function_prompt_target(code)
        pairs.append({
            "id": rec.get("id", ""),
            "family": rec.get("family", ""),
            "prompt": prompt,
            "target": target,
            "full_code": code,
        })
    return pairs


def evaluate_completion_loss(model: Any, tokenizer: Any, pairs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute loss over target completions without altering model weights."""
    if not pairs or not hasattr(model, "evaluate_texts"):
        return {"pair_count": 0, "avg_target_loss": None, "per_pair": []}
    per_pair = []
    losses = []
    for item in pairs:
        res = model.evaluate_texts(tokenizer, [item["target"]])
        loss_val = float(res["loss"])
        losses.append(loss_val)
        per_pair.append({"id": item["id"], "family": item["family"], "loss": loss_val})
    return {
        "pair_count": len(pairs),
        "avg_target_loss": sum(losses) / len(losses),
        "per_pair": per_pair,
    }


def evaluate_coding_split(
    split_name: str,
    tasks: List[Any],
    generate_fn: Callable[[str], str],
    loss_texts_fn: Callable[[List[str]], float],
) -> Dict[str, Any]:
    """Evaluate a task split on raw syntax (ast.parse) and sandbox execution without code repair."""
    extract_fn, run_sandbox, classify_err = resolve_sandbox_tools()
    task_results = []
    syn_pass = 0
    exec_pass = 0

    for task in tasks:
        raw_text = generate_fn(task.prompt)
        extracted = extract_fn(raw_text)

        ast_ok = False
        ast_err = None
        ast_line = None
        ast_col = None
        try:
            ast.parse(extracted)
            ast_ok = True
        except SyntaxError as exc:
            ast_err = str(exc)
            ast_line = exc.lineno
            ast_col = exc.offset

        exec_ok, exec_msg = run_sandbox(extracted, getattr(task, "test_code", ""))
        err_type = classify_err(bool(exec_ok), exec_msg)

        if ast_ok:
            syn_pass += 1
        if exec_ok:
            exec_pass += 1

        task_results.append({
            "task_id": getattr(task, "task_id", ""),
            "family": getattr(task, "family", ""),
            "ast_parse_ok": ast_ok,
            "ast_error": ast_err,
            "ast_line": ast_line,
            "ast_col": ast_col,
            "sandbox_passed": bool(exec_ok),
            "sandbox_info": exec_msg,
            "error_type": err_type,
            "raw_output": raw_text,
            "extracted_code": extracted,
        })

    total = max(1, len(tasks))
    loss_inputs = [t.reference_solution if getattr(t, "reference_solution", None) else t.prompt for t in tasks]
    avg_loss = loss_texts_fn(loss_inputs) if tasks else None

    return {
        "split": split_name,
        "total": len(tasks),
        "syntax_valid_count": syn_pass,
        "syntax_valid_rate": syn_pass / total,
        "exec_pass_count": exec_pass,
        "exec_pass_rate": exec_pass / total,
        "avg_loss": avg_loss,
        "tasks": task_results,
    }


def coding_ranking_key(reg_eval: Dict[str, Any], unseen_eval: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """Rank strictly by execution & syntax capability first, never by loss alone."""
    reg_exec = float(reg_eval.get("exec_pass_rate", 0.0))
    unseen_exec = float(unseen_eval.get("exec_pass_rate", 0.0))
    reg_syn = float(reg_eval.get("syntax_valid_rate", 0.0))
    unseen_syn = float(unseen_eval.get("syntax_valid_rate", 0.0))
    return (
        min(reg_exec, unseen_exec),
        reg_exec + unseen_exec,
        min(reg_syn, unseen_syn),
        reg_syn + unseen_syn,
    )


def has_coding_execution_support(reg_eval: Dict[str, Any], unseen_eval: Dict[str, Any]) -> bool:
    """True only when regression and unseen have non-zero execution support."""
    return (
        float(reg_eval.get("exec_pass_rate", 0.0)) > 0.0
        and float(unseen_eval.get("exec_pass_rate", 0.0)) > 0.0
    )


def is_full_coding_pass(reg_eval: Dict[str, Any], unseen_eval: Dict[str, Any]) -> bool:
    """True only when syntax and execution reach 1.0 on both regression and unseen."""
    return (
        float(reg_eval.get("syntax_valid_rate", 0.0)) == 1.0
        and float(unseen_eval.get("syntax_valid_rate", 0.0)) == 1.0
        and float(reg_eval.get("exec_pass_rate", 0.0)) == 1.0
        and float(unseen_eval.get("exec_pass_rate", 0.0)) == 1.0
    )
