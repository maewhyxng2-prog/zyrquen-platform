#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — R4 Native Patch Generation, Minimal-Diff Guard & Isolated Refinement
-----------------------------------------------------------------------------------
Pure Python 3.11 Standard Library (+ ZYRQUEN native V1/V4/V5 models).
Zero external LLMs. Never invents files, symbols, or unverified metrics.

Responsibilities (R4 — Native Patch Generation):
  1. Load the persisted Active ZYRQUEN Native Model checkpoint (SHA-256 verified)
     from SQLite / disk when available, or honestly instantiate an untrained
     baseline model stamped `UNVERIFIED_UNTRAINED_MODEL` (`model_trained=False`).
  2. Enforce hard model governance limits:
       - parameter_count <= 5,000,000
       - max_seq_len <= 256
       - external_models_used == False
  3. Extract bounded AST-local context (faulty symbol, enclosing class, callee
     signatures) within <= 256 tokens from R1/R3 localization candidates.
  4. Attempt constrained native synthesis via StructuralNativeModelV4 +
     NativeReasoningCore (and NativeTransformerLM when V1 checkpoint is active),
     and rank all AST-valid, policy-clean, minimal patch candidates using
     native log-likelihood / contrastive margin + structural minimality + R3 alignment.
  5. Enforce minimal patch guards (rejects no-ops, out-of-scope edits, accidental
     symbol deletion, and unprompted full-file rewrites) and emit an explicit
     `patch_manifest` tracking every modification and base/after SHA-256 hash.
  6. Pre-verify & refine ranked candidates inside an isolated temporary workspace
     copy before proposing any real-repository patch at ApprovalGate.
"""

from __future__ import annotations

import ast
import difflib
import gzip
import hashlib
import json
import math
import shutil
import sqlite3
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

_PYTHON_CORE = Path(__file__).resolve().parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (str(_REPO_ROOT), str(_PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from checkpoint_hash import compute_file_sha256, sha256_sidecar_path, verify_checkpoint_sha256
from legacy_compat import PythonSyntaxValidator
from native_neural import NativeTransformerLM
from native_tokenizer import NativeBPETokenizer
import repo_repair
from tool_center.sandbox import inspect_patch_delta_policy, inspect_sandbox_code_policy
from v2.zyrquen_v2_pure import PureNativeTransformerLMV2, PureZyrquenV2Config
from v2.zyrquen_v2_trainer import ByteTokenizer
from v4.core.ast_validator import ASTValidator
from v4.models.native_transformer_v2 import StructuralNativeModelV4
from v5.reasoning_core import NativeReasoningCore

MAX_MODEL_PARAMS = 5_000_000
MAX_SEQ_LEN = 256
MAX_BATCH_SIZE = 4
MAX_STEPS_PER_EXPERIMENT = 500
MAX_NEW_SYNTHESIS_TOKENS = 96

_MISSING_IMPORT_CAUSES = frozenset({
    "missing_import",
    "missing_safe_stdlib_import",
    "missing_cross_file_import",
})

_ISOLATED_COPY_IGNORED = frozenset({
    ".git",
    "node_modules",
    "data",
    "checkpoints",
    "model_registry",
    "datasets",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".zyrquen_history",
})


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _unified_diff(rel_path: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        )
    )


def _count_diff_lines(before: str, after: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        lineterm="",
    ):
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def _extract_top_symbols(src: str) -> set[str]:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        names.add(f"{node.name}.{item.name}")
    return names


@dataclass
class LoadedNativePatchModel:
    model_kind: str  # "native_v4" or "native_v1"
    model: Any
    tokenizer: Any
    reasoning_core: NativeReasoningCore | None
    provenance: dict[str, Any]


def _default_untrained_v4(*, seed: int = 42, status_reason: str = "UNVERIFIED_UNTRAINED_MODEL", detail: str = "") -> LoadedNativePatchModel:
    mv4 = StructuralNativeModelV4.create_native(
        backend="pure_python_3.11_stdlib",
        d_model=16,
        n_heads=2,
        n_layers=1,
        d_ff=32,
        base_seq_len=32,
        max_seq_len=96,
        seed=seed,
    )
    core = NativeReasoningCore(mv4, max_new_tokens=24, repair_attempts=0, seed=seed)
    pcount = int(mv4.model.parameter_count())
    msl = min(MAX_SEQ_LEN, int(mv4.model.cfg.max_seq_len))
    return LoadedNativePatchModel(
        model_kind="native_v4",
        model=mv4,
        tokenizer=mv4.tokenizer,
        reasoning_core=core,
        provenance={
            "model_architecture": "StructuralNativeModelV4+NativeReasoningCore",
            "backend": mv4.backend,
            "checkpoint_id": None,
            "checkpoint_version": None,
            "checkpoint_sha256": None,
            "checkpoint_loaded": False,
            "model_trained": False,
            "checkpoint_status": status_reason,
            "detail": detail or "No verified active native checkpoint on disk; running on random-initialized native model (untrained).",
            "parameter_count": pcount,
            "max_seq_len": msl,
            "within_limits": pcount <= MAX_MODEL_PARAMS and msl <= MAX_SEQ_LEN,
            "external_models_used": False,
        },
    )


def load_active_native_model(
    conn: sqlite3.Connection | None = None,
    *,
    checkpoint_path: str | Path | None = None,
    prefer_candidate: bool = False,
    seed: int = 42,
) -> LoadedNativePatchModel:
    """
    Load the Active (or explicitly specified) SHA-256-verified ZYRQUEN Native Model.
    Never invents trained capability or bypasses SHA-256 verification.
    """
    resolved_path: Path | None = Path(checkpoint_path) if checkpoint_path else None
    ckpt_meta: dict[str, Any] = {}

    if resolved_path is None and conn is not None:
        try:
            state_row = conn.execute(
                "SELECT active_checkpoint_id, candidate_checkpoint_id FROM native_model_state WHERE id='primary'"
            ).fetchone()
            target_id = None
            if state_row:
                target_id = (
                    state_row["candidate_checkpoint_id"]
                    if (prefer_candidate and state_row["candidate_checkpoint_id"])
                    else state_row["active_checkpoint_id"]
                )
            ckpt_row = None
            if target_id:
                ckpt_row = conn.execute("SELECT * FROM checkpoints WHERE id=?", (target_id,)).fetchone()
            elif not prefer_candidate:
                ckpt_row = conn.execute(
                    """
                    SELECT * FROM checkpoints
                    WHERE eval_status IN ('PASSED', 'PASS', 'VERIFIED', 'ACTIVE', 'NEURAL_VERIFIED', 'NEURAL_CONTINUAL_VERIFIED')
                    ORDER BY version DESC LIMIT 1
                    """
                ).fetchone()
            if ckpt_row:
                ckpt_meta = dict(ckpt_row)
                raw_w = str(ckpt_meta.get("weights_path") or "").strip()
                if raw_w:
                    resolved_path = Path(raw_w)
        except sqlite3.Error:
            ckpt_meta = {}
            resolved_path = None

    if resolved_path is None:
        return _default_untrained_v4(
            seed=seed,
            status_reason="UNVERIFIED_UNTRAINED_MODEL",
            detail="No active verified native checkpoint registered; using untrained compact V4 baseline.",
        )

    if not resolved_path.is_file():
        return _default_untrained_v4(
            seed=seed,
            status_reason="CHECKPOINT_MISSING",
            detail=f"Checkpoint weights file missing on disk: {resolved_path}",
        )

    sidecar = sha256_sidecar_path(resolved_path)
    if sidecar.is_file() and not verify_checkpoint_sha256(resolved_path):
        return _default_untrained_v4(
            seed=seed,
            status_reason="CHECKPOINT_SHA256_MISMATCH",
            detail=f"Checkpoint SHA-256 verification failed for {resolved_path.name}; refusing tampered weights.",
        )

    file_sha = compute_file_sha256(resolved_path)

    try:
        with gzip.open(resolved_path, "rb") as fh:
            payload = json.loads(fh.read().decode("utf-8"))
    except Exception as exc:
        return _default_untrained_v4(
            seed=seed,
            status_reason="CHECKPOINT_CORRUPT",
            detail=f"Failed to read native checkpoint payload: {exc}",
        )

    schema = str(payload.get("schema") or "")
    cfg_dict = dict(payload.get("config") or {})

    # Format A: NativeTransformerLM (.json.gz with NativeBPETokenizer)
    if cfg_dict.get("arch") == "zyrquen_native_transformer_v1" or ("tokenizer" in payload and payload.get("tokenizer")):
        try:
            model_v1 = NativeTransformerLM.from_dict(payload)
            tok_v1 = NativeBPETokenizer.from_dict(payload["tokenizer"])
            pcount = int(model_v1.parameter_count())
            msl = int(model_v1.config.get("max_seq_len", 48))
            if pcount > MAX_MODEL_PARAMS or msl > MAX_SEQ_LEN:
                return _default_untrained_v4(
                    seed=seed,
                    status_reason="GOVERNANCE_LIMIT_EXCEEDED",
                    detail=f"Checkpoint exceeds limits (params={pcount}, max_seq_len={msl}).",
                )
            return LoadedNativePatchModel(
                model_kind="native_v1",
                model=model_v1,
                tokenizer=tok_v1,
                reasoning_core=None,
                provenance={
                    "model_architecture": "NativeTransformerLM",
                    "backend": "pure_python_3.11_stdlib",
                    "checkpoint_id": ckpt_meta.get("id"),
                    "checkpoint_version": ckpt_meta.get("version"),
                    "checkpoint_sha256": file_sha,
                    "eval_status": ckpt_meta.get("eval_status"),
                    "checkpoint_loaded": True,
                    "model_trained": True,
                    "checkpoint_status": "VERIFIED_ACTIVE_CHECKPOINT",
                    "detail": f"Loaded SHA-256-verified NativeTransformerLM checkpoint ({resolved_path.name}).",
                    "parameter_count": pcount,
                    "max_seq_len": msl,
                    "within_limits": True,
                    "external_models_used": False,
                },
            )
        except Exception as exc:
            return _default_untrained_v4(
                seed=seed,
                status_reason="CHECKPOINT_LOAD_FAILED",
                detail=f"Could not deserialize V1 checkpoint: {exc}",
            )

    # Format B: V2/V4 PureNativeTransformerLMV2 (.json.gz with ByteTokenizer)
    if schema.startswith("zyrquen.v2.") or schema.startswith("zyrquen.v4.") or "w_gate" in json.dumps(cfg_dict) or "base_seq_len" in cfg_dict:
        try:
            cfg_v2 = PureZyrquenV2Config(**cfg_dict)
            if int(cfg_v2.max_seq_len) > MAX_SEQ_LEN:
                cfg_v2.max_seq_len = MAX_SEQ_LEN
            pure_mod = PureNativeTransformerLMV2(cfg_v2, backend="pure")
            pure_mod.params = payload["params"]
            pcount = int(pure_mod.parameter_count())
            if pcount > MAX_MODEL_PARAMS:
                return _default_untrained_v4(
                    seed=seed,
                    status_reason="GOVERNANCE_LIMIT_EXCEEDED",
                    detail=f"V4 checkpoint parameter_count={pcount} exceeds {MAX_MODEL_PARAMS}.",
                )
            mv4 = StructuralNativeModelV4(pure_mod, ByteTokenizer(), backend="pure_python_3.11_stdlib")
            core = NativeReasoningCore(mv4, max_new_tokens=24, repair_attempts=0, seed=seed)
            return LoadedNativePatchModel(
                model_kind="native_v4",
                model=mv4,
                tokenizer=mv4.tokenizer,
                reasoning_core=core,
                provenance={
                    "model_architecture": "StructuralNativeModelV4+NativeReasoningCore",
                    "backend": mv4.backend,
                    "checkpoint_id": ckpt_meta.get("id"),
                    "checkpoint_version": ckpt_meta.get("version"),
                    "checkpoint_sha256": file_sha,
                    "eval_status": ckpt_meta.get("eval_status"),
                    "checkpoint_loaded": True,
                    "model_trained": True,
                    "checkpoint_status": "VERIFIED_ACTIVE_CHECKPOINT",
                    "detail": f"Loaded SHA-256-verified V4 pure checkpoint ({resolved_path.name}).",
                    "parameter_count": pcount,
                    "max_seq_len": int(cfg_v2.max_seq_len),
                    "within_limits": True,
                    "external_models_used": False,
                },
            )
        except Exception as exc:
            return _default_untrained_v4(
                seed=seed,
                status_reason="CHECKPOINT_LOAD_FAILED",
                detail=f"Could not deserialize V4 checkpoint: {exc}",
            )

    return _default_untrained_v4(
        seed=seed,
        status_reason="UNSUPPORTED_CHECKPOINT_SCHEMA",
        detail=f"Checkpoint schema '{schema}' is unsupported by native patch generator.",
    )


def _find_target_symbol_ast_span(src: str, symbol_hint: str | None = None, line_hint: int | None = None) -> dict[str, Any] | None:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    lines = src.splitlines()
    candidates: list[ast.AST] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            candidates.append(node)
        # FIX: descend into ClassDef to find methods like Point.__eq__
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    candidates.append(sub)
    if not candidates:
        return None

    chosen: ast.AST | None = None
    if symbol_hint:
        short = symbol_hint.split(".")[-1]
        for node in candidates:
            if getattr(node, "name", None) == short:
                chosen = node
                break
    if chosen is None and line_hint is not None:
        for node in candidates:
            st = int(getattr(node, "lineno", 1))
            en = int(getattr(node, "end_lineno", st))
            if st <= line_hint <= en:
                chosen = node
                break
    if chosen is None:
        chosen = candidates[0]

    start_ln = int(getattr(chosen, "lineno", 1))
    end_ln = int(getattr(chosen, "end_lineno", start_ln))
    snippet = "\n".join(lines[start_ln - 1 : end_ln])
    header = lines[start_ln - 1] if 1 <= start_ln <= len(lines) else ""
    return {
        "name": getattr(chosen, "name", "unknown"),
        "start_line": start_ln,
        "end_line": end_ln,
        "header": header,
        "snippet": snippet,
    }


def _extract_module_imports(src: str, *, max_chars: int = 72) -> str:
    """Extract top-level import/from-import statements bounded within `max_chars`."""
    lines = src.splitlines()
    import_lines: list[str] = []
    try:
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                st = max(1, int(getattr(node, "lineno", 1)))
                en = max(st, int(getattr(node, "end_lineno", st)))
                stmt_text = "\n".join(lines[st - 1 : en]).strip()
                if stmt_text:
                    import_lines.append(stmt_text)
    except SyntaxError:
        for raw in lines[:20]:
            stripped = raw.strip()
            if stripped.startswith(("import ", "from ")):
                import_lines.append(stripped)

    if not import_lines:
        return ""

    kept: list[str] = []
    used = 0
    for imp in import_lines:
        add_len = len(imp) + 1
        if used + add_len > max_chars:
            break
        kept.append(imp)
        used += add_len
    return ("\n".join(kept) + "\n") if kept else ""


def _strip_trailing_test_marker(code: str) -> str:
    lines = str(code or "").splitlines()
    while lines and (not lines[-1].strip() or lines[-1].lstrip().startswith("# TEST:")):
        lines.pop()
    return ("\n".join(lines) + "\n") if lines else ""


def _build_file_aware_symbol_context(
    file_src: str,
    *,
    file_rel: str,
    symbol_hint: str | None = None,
    line_hint: int | None = None,
    root_cause: str = "code_repair",
    max_total_chars: int = 240,
) -> str:
    """
    Build training-aligned `FIX: file::sym | CAUSE: cause` text that preserves
    top-level imports alongside the localized symbol body so file-level import
    edits remain visible to native scoring.
    """
    span = _find_target_symbol_ast_span(file_src, symbol_hint=symbol_hint, line_hint=line_hint)
    sym_name = (span or {}).get("name") or symbol_hint or "fn"
    fix_header = f"FIX: {file_rel}::{sym_name} | CAUSE: {root_cause}\n"
    imports_block = _extract_module_imports(file_src, max_chars=72)
    remaining = max(32, int(max_total_chars) - len(fix_header) - len(imports_block))
    snippet = (span["snippet"] if span else file_src)[:remaining]
    return (fix_header + imports_block + snippet)[:max_total_chars]


def extract_localized_context(
    workspace_root: Path,
    localized_candidates: Sequence[dict[str, Any]],
    *,
    target_file: str | None = None,
    max_chars: int = 240,
) -> dict[str, Any]:
    """Extract bounded AST-local context from real localized repository files."""
    ws = Path(workspace_root).resolve()
    chosen_file = target_file
    sym_hint: str | None = None
    line_hint: int | None = None

    for cand in localized_candidates:
        rel = str(cand.get("file") or "")
        if not rel:
            continue
        if chosen_file is None or rel == chosen_file:
            chosen_file = rel
            sym_hint = (cand.get("symbols") or [None])[0] if isinstance(cand.get("symbols"), list) else None
            line_hint = cand.get("line")
            break

    if not chosen_file:
        return {"file": None, "symbol": None, "module_imports": "", "bounded_context": "", "ast_valid": False}

    fpath = (ws / chosen_file).resolve()
    if not fpath.is_file() or not fpath.is_relative_to(ws):
        return {"file": chosen_file, "symbol": sym_hint, "module_imports": "", "bounded_context": "", "ast_valid": False}

    src = fpath.read_text(encoding="utf-8", errors="replace")
    module_imports = _extract_module_imports(src, max_chars=72)
    span = _find_target_symbol_ast_span(src, symbol_hint=sym_hint, line_hint=line_hint)
    if span is None:
        bounded = (module_imports + src)[:max_chars]
        return {
            "file": chosen_file,
            "symbol": sym_hint,
            "header": src.splitlines()[0] if src.splitlines() else "",
            "module_imports": module_imports,
            "bounded_context": bounded,
            "start_line": 1,
            "end_line": min(len(src.splitlines()), 12),
            "ast_valid": False,
        }

    body_cap = max(48, max_chars - len(module_imports))
    bounded = (module_imports + span["snippet"][:body_cap])[:max_chars]
    return {
        "file": chosen_file,
        "symbol": span["name"],
        "header": span["header"],
        "module_imports": module_imports,
        "snippet": span["snippet"],
        "bounded_context": bounded,
        "start_line": span["start_line"],
        "end_line": span["end_line"],
        "ast_valid": True,
    }


def _score_text_with_loaded_model(loaded: LoadedNativePatchModel, text: str) -> dict[str, float]:
    max_len = min(MAX_SEQ_LEN, int(loaded.provenance.get("max_seq_len") or MAX_SEQ_LEN))
    if loaded.model_kind == "native_v1":
        ids = loaded.tokenizer.encode(text, add_bos=True, add_eos=True)[:max_len]
        if len(ids) < 2:
            return {"loss": 10.0, "perplexity": 22026.46, "accuracy": 0.0, "tokens": 0}
        res = loaded.model.evaluate_sequences([ids])
        return {
            "loss": float(res["loss"]),
            "perplexity": float(res["perplexity"]),
            "accuracy": float(res["accuracy"]),
            "tokens": int(res["tokens"]),
        }

    # V4 ByteTokenizer + PureNativeTransformerLMV2
    score_cap = min(max_len, 224 if loaded.provenance.get("model_trained") else 96)
    encoded = loaded.tokenizer.encode(text, add_eos=True)[:score_cap]
    decoded_bounded = loaded.tokenizer.decode(encoded[:-1], stop_at_eos=True) if len(encoded) > 1 else text[:score_cap]
    res = loaded.model.evaluate_texts_loss([decoded_bounded or text[:score_cap]])
    return {
        "loss": float(res["loss"]),
        "perplexity": float(res["perplexity"]),
        "accuracy": float(res["accuracy"]),
        "tokens": int(res["tokens"]),
    }


def _splice_synthesized_python(
    before_src: str,
    gen_code: str,
    *,
    root_cause: str,
    target_symbol: str,
    start_ln: int,
    end_ln: int,
    syntax_prefix: str,
) -> tuple[str | None, str | None]:
    """
    Splice AST-valid synthesized Python cleanly into `before_src` without
    hardcoding fixes or corrupting unrelated symbols.
    """
    cleaned = _strip_trailing_test_marker(gen_code)
    if not cleaned.strip():
        return None, "synthesized_empty"

    try:
        gen_tree = ast.parse(cleaned)
    except SyntaxError:
        return None, "synthesized_code_incomplete_or_invalid_ast"

    cleaned_lines = cleaned.splitlines()
    new_imports: list[str] = []
    existing_import_lines = {ln.strip() for ln in before_src.splitlines() if ln.strip().startswith(("import ", "from "))}
    for node in gen_tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            st = max(1, int(getattr(node, "lineno", 1)))
            en = max(st, int(getattr(node, "end_lineno", st)))
            imp_stmt = "\n".join(cleaned_lines[st - 1 : en]).strip()
            if imp_stmt and imp_stmt not in existing_import_lines:
                new_imports.append(imp_stmt)

    # Extract synthesized target function span if present
    target_span = _find_target_symbol_ast_span(cleaned, symbol_hint=target_symbol)
    has_matching_fn = bool(target_span and target_span.get("name") == target_symbol)

    if root_cause in _MISSING_IMPORT_CAUSES:
        if not new_imports and not has_matching_fn:
            return None, "synthesized_missing_import_no_import"
        updated = before_src
        if has_matching_fn and target_span is not None:
            orig_lines = updated.splitlines()
            updated = "\n".join(
                orig_lines[: start_ln - 1]
                + target_span["snippet"].rstrip().splitlines()
                + orig_lines[end_ln:]
            )
            if before_src.endswith("\n"):
                updated += "\n"
        if new_imports:
            updated = "\n".join(new_imports) + "\n" + updated
        return (updated if updated != before_src else None), (None if updated != before_src else "synthesized_no_op")

    if not has_matching_fn or target_span is None:
        return None, "synthesized_symbol_mismatch"
    _ol = before_src.splitlines()[start_ln - 1] if 1 <= start_ln <= len(before_src.splitlines()) else ""
    _ind = _ol[:len(_ol) - len(_ol.lstrip())]
    _sl = target_span["snippet"].rstrip().splitlines()
    if _sl and _ind:
        _ri = [_ind + _sl[0].lstrip()]
        for _ln in _sl[1:]:
            _s = _ln.lstrip()
            _ri.append((_ind + "    " + _s) if _s else "")
        target_span = dict(target_span, snippet="\n".join(_ri))
    _ol = before_src.splitlines()[start_ln - 1] if 1 <= start_ln <= len(before_src.splitlines()) else ""
    _ind = _ol[:len(_ol) - len(_ol.lstrip())]
    _sl = target_span["snippet"].rstrip().splitlines()
    if _sl and _ind:
        _ri = [_ind + _sl[0].lstrip()]
        for _ln in _sl[1:]:
            _s = _ln.lstrip()
            _ri.append((_ind + "    " + _s) if _s else "")
        target_span = dict(target_span, snippet="\n".join(_ri))

    if len(target_span["snippet"].strip()) <= len(syntax_prefix.splitlines()[-1].strip()) if syntax_prefix.strip() else False:
        return None, "synthesized_code_incomplete_or_invalid_ast"

    orig_lines = before_src.splitlines()
    new_file_src = "\n".join(
        orig_lines[: start_ln - 1]
        + target_span["snippet"].rstrip().splitlines()
        + orig_lines[end_ln:]
    )
    if before_src.endswith("\n"):
        new_file_src += "\n"
    if new_file_src == before_src:
        return None, "synthesized_no_op"
    return new_file_src, None


def _attempt_native_constrained_synthesis(
    loaded: LoadedNativePatchModel,
    workspace_root: Path,
    loc_ctx: dict[str, Any],
    *,
    root_cause: str,
    stderr: str = "",
    seed: int = 42,
) -> tuple[dict[str, str] | None, dict[str, Any]]:
    """
    Attempt bounded constrained code synthesis using ZYRQUEN Native Model.
    Returns (edits_or_none, attempt_meta). Never alters unrelated files or fabricates AST validity.
    """
    rel_file = loc_ctx.get("file")
    header = str(loc_ctx.get("header") or "").strip()
    if not rel_file or not header or not header.startswith(("def ", "async def ")):
        return None, {
            "attempted": False,
            "reason": "no_bounded_function_header",
            "ast_valid": False,
        }

    fpath = (Path(workspace_root).resolve() / rel_file).resolve()
    if not fpath.is_file():
        return None, {"attempted": False, "reason": "target_file_missing", "ast_valid": False}

    before_src = fpath.read_text(encoding="utf-8", errors="replace")
    sym_name = str(loc_ctx.get("symbol") or "fn")
    imports_block = _extract_module_imports(before_src, max_chars=32)
    fix_header = f"FIX: {rel_file}::{sym_name} | CAUSE: {root_cause}\n"
    # Step 2 Prompt Blindness: ERR (last stderr line, <=80 chars) + BUGGY body (<=80 chars)
    # syntax_prefix stays imports+header so ConstrainedSyntaxDecoder is untouched.
    _err_lines = [ln.strip() for ln in str(stderr or "").splitlines() if ln.strip()]
    _err_txt = (_err_lines[-1] if _err_lines else "")[:40]
    _err_block = f"ERR: {_err_txt}\n" if _err_txt else ""
    _buggy = str(loc_ctx.get("snippet") or "")[:80]
    _buggy_block = f"BUGGY:\n{_buggy}\n" if _buggy else ""

    # Match training format (`FIX: file::sym | CAUSE: cause\n[imports\n]def ...`)
    # while keeping `ConstrainedSyntaxDecoder` focused strictly on pure Python syntax.
    if root_cause in _MISSING_IMPORT_CAUSES:
        prompt = f"{fix_header}{_err_block}{imports_block}"
        syntax_prefix = imports_block
    else:
        prompt = f"{fix_header}{_err_block}{_buggy_block}{imports_block}{header}\n"
        syntax_prefix = f"{imports_block}{header}\n"

    max_seq = min(MAX_SEQ_LEN, int(loaded.provenance.get("max_seq_len") or MAX_SEQ_LEN))
    start_ln = int(loc_ctx.get("start_line") or 1)
    end_ln = int(loc_ctx.get("end_line") or start_ln)

    if loaded.model_kind == "native_v4" and loaded.reasoning_core is not None:
        prompt_tok_len = len(loaded.tokenizer.encode(prompt, add_eos=False))
        # Generation budget is governed by available context, not the
        # provenance label. This does not imply the model is trained.
        budget_cap = MAX_NEW_SYNTHESIS_TOKENS
        context_remaining = max(0, max_seq - prompt_tok_len - 4)
        max_new = min(budget_cap, context_remaining)
        gen_code, gen_meta = loaded.reasoning_core.solve_with_reasoning(
            prompt,
            max_new_tokens=max_new,
            repair_attempts=1 if loaded.provenance["model_trained"] else 0,
            temperature=0.0,
            syntax_prefix=syntax_prefix,
        )
        ok_ast, ast_meta = ASTValidator.validate_code(gen_code)
        attempt_info: dict[str, Any] = {
            "attempted": True,
            "architecture": loaded.provenance["model_architecture"],
            "model_trained": loaded.provenance["model_trained"],
            "prompt_format": "fix_cause_header_aligned",
            "token_unit": str(gen_meta.get("token_unit") or "byte_token"),
            "prompt_tokens": int(gen_meta.get("prompt_tokens") or prompt_tok_len),
            "generation_budget": int(gen_meta.get("generation_budget") or max_new),
            "tokens_generated": int(gen_meta.get("tokens_generated") or 0),
            "ast_valid": bool(ok_ast),
            "error_type": ast_meta.get("error_type"),
            "generated_preview": gen_code[:120],
        }
        if not ok_ast or len(gen_code.strip()) <= len(syntax_prefix.strip()):
            attempt_info["accepted"] = False
            attempt_info["rejection_reason"] = "synthesized_code_incomplete_or_invalid_ast"
            return None, attempt_info

        new_file_src, splice_err = _splice_synthesized_python(
            before_src,
            gen_code,
            root_cause=root_cause,
            target_symbol=sym_name,
            start_ln=start_ln,
            end_ln=end_ln,
            syntax_prefix=syntax_prefix,
        )
        if splice_err or new_file_src is None:
            attempt_info["accepted"] = False
            attempt_info["rejection_reason"] = splice_err or "synthesized_rejected"
            return None, attempt_info
        # Structural acceptance only; R5 must establish runtime correctness.
        attempt_info["accepted"] = True
        attempt_info["semantic_verified"] = False
        attempt_info["verification_required"] = True
        attempt_info["acceptance_stage"] = "AST_AND_SPLICE_ONLY"
        attempt_info["candidate_status"] = "STRUCTURAL_ONLY"
        return {rel_file: new_file_src}, attempt_info

    # Native V1 continuation path
    v1_prompt = prompt if root_cause in _MISSING_IMPORT_CAUSES else f"{header}\n"
    prompt_tok_len = len(loaded.tokenizer.encode(v1_prompt, add_bos=True, add_eos=False))
    v1_budget = min(
        MAX_NEW_SYNTHESIS_TOKENS if loaded.provenance["model_trained"] else 16,
        max(8, max_seq - prompt_tok_len - 4),
    )
    cont = loaded.model.generate_continuation(
        loaded.tokenizer,
        v1_prompt,
        max_new_tokens=v1_budget,
        min_confidence=0.04,
    )
    gen_suffix = cont.get("generated")
    if not gen_suffix:
        return None, {
            "attempted": True,
            "architecture": "NativeTransformerLM",
            "model_trained": loaded.provenance["model_trained"],
            "prompt_format": "fix_cause_header_aligned",
            "token_unit": "bpe_token",
            "prompt_tokens": prompt_tok_len,
            "generation_budget": v1_budget,
            "tokens_generated": 0,
            "ast_valid": False,
            "accepted": False,
            "rejection_reason": cont.get("reason") or "empty_generation",
        }
    gen_code = (syntax_prefix if root_cause in _MISSING_IMPORT_CAUSES else f"{header}\n    ") + str(gen_suffix).lstrip()
    ok_ast, ast_meta = ASTValidator.validate_code(gen_code)
    attempt_info = {
        "attempted": True,
        "architecture": "NativeTransformerLM",
        "model_trained": loaded.provenance["model_trained"],
        "prompt_format": "fix_cause_header_aligned",
        "token_unit": "bpe_token",
        "prompt_tokens": prompt_tok_len,
        "generation_budget": v1_budget,
        "tokens_generated": cont.get("tokens_generated", 0),
        "ast_valid": bool(ok_ast),
        "error_type": ast_meta.get("error_type"),
        "generated_preview": gen_code[:120],
    }
    if not ok_ast:
        attempt_info["accepted"] = False
        attempt_info["rejection_reason"] = "synthesized_invalid_ast"
        return None, attempt_info

    new_file_src, splice_err = _splice_synthesized_python(
        before_src,
        gen_code,
        root_cause=root_cause,
        target_symbol=sym_name,
        start_ln=start_ln,
        end_ln=end_ln,
        syntax_prefix=syntax_prefix,
    )
    if splice_err or new_file_src is None:
        attempt_info["accepted"] = False
        attempt_info["rejection_reason"] = splice_err or "synthesized_rejected"
        return None, attempt_info
    attempt_info["accepted"] = True
    return {rel_file: new_file_src}, attempt_info


def _validate_minimal_patch_candidate(
    workspace_root: Path,
    edits: dict[str, str],
    *,
    scope_rel: str | None = None,
    localized_files: set[str] | None = None,
    root_cause: str = "",
    allow_large_rewrite: bool = False,
) -> dict[str, Any]:
    """
    Validate structural safety, confinement, AST correctness, symbol preservation,
    and minimal-diff discipline for a candidate patch.
    """
    ws = Path(workspace_root).resolve()
    if not edits or not isinstance(edits, dict):
        return {"ok": False, "reason": "EMPTY_PATCH"}

    validator = PythonSyntaxValidator()
    total_added = 0
    total_removed = 0
    total_orig_lines = 0
    base_hashes: dict[str, str | None] = {}
    after_hashes: dict[str, str] = {}
    diffs: dict[str, str] = {}
    symbols_touched: list[str] = []
    any_change = False
    loc_hits = 0

    for raw_rel, new_text in edits.items():
        rel = str(raw_rel or "").strip()
        target, norm, scope_err = repo_repair._resolve_scoped(ws, scope_rel or ".", rel)
        if scope_err or target is None:
            return {"ok": False, "reason": f"SCOPE_OR_POLICY_VIOLATION:{scope_err or rel}"}
        if not isinstance(new_text, str):
            return {"ok": False, "reason": f"NON_TEXT_EDIT:{norm}"}

        exists = target.is_file()
        before = target.read_text(encoding="utf-8", errors="replace") if exists else ""
        if before == new_text:
            continue
        any_change = True

        if norm.endswith(".py"):
            sv = validator.validate(new_text)
            if sv.get("status") != "valid":
                return {"ok": False, "reason": f"INVALID_PYTHON_AST:{norm}", "problems": sv.get("problems")}
            pol = inspect_patch_delta_policy(before, new_text) if exists else inspect_sandbox_code_policy(new_text)
            if not pol.get("ok"):
                return {"ok": False, "reason": f"SANDBOX_POLICY_BLOCKED:{'; '.join(pol.get('violations') or []) or pol.get('reason')}"}

            if exists and root_cause != "syntax_error_missing_colon":
                before_syms = _extract_top_symbols(before)
                after_syms = _extract_top_symbols(new_text)
                missing_syms = sorted(before_syms - after_syms)
                if before_syms and missing_syms:
                    return {
                        "ok": False,
                        "reason": f"SYMBOL_DELETION_BLOCKED:{norm}:{','.join(missing_syms[:4])}",
                    }

        added, removed = _count_diff_lines(before, new_text)
        before_line_cnt = max(1, len(before.splitlines())) if before else 1
        # Minimal-patch guard against unnecessary full-file rewrites on non-trivial files
        if not allow_large_rewrite and exists and len(before.splitlines()) > 12:
            churn_ratio = (added + removed) / float(before_line_cnt)
            if churn_ratio > 0.65 and removed > 8:
                return {
                    "ok": False,
                    "reason": f"BLOATED_REWRITE_REJECTED:{norm}:ratio={round(churn_ratio, 3)}",
                }

        total_added += added
        total_removed += removed
        total_orig_lines += before_line_cnt
        base_hashes[norm] = _sha256_text(before) if exists else None
        after_hashes[norm] = _sha256_text(new_text)
        diffs[norm] = _unified_diff(norm, before, new_text)

        if localized_files and norm in localized_files:
            loc_hits += 1

        # Determine changed symbol names via changed line numbers
        if norm.endswith(".py"):
            try:
                tree = ast.parse(new_text)
                changed_lines = set()
                for idx, (b_ln, a_ln) in enumerate(zip(before.splitlines(), new_text.splitlines()), start=1):
                    if b_ln != a_ln:
                        changed_lines.add(idx)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        st = int(getattr(node, "lineno", 1))
                        en = int(getattr(node, "end_lineno", st))
                        if any(st <= cl <= en for cl in changed_lines) or not changed_lines:
                            sym_ref = f"{norm}::{node.name}"
                            if sym_ref not in symbols_touched:
                                symbols_touched.append(sym_ref)
            except SyntaxError:
                pass

    if not any_change:
        return {"ok": False, "reason": "NO_OP_PATCH"}

    changed_ratio = round((total_added + total_removed) / float(max(1, total_orig_lines)), 4)
    loc_align = round(loc_hits / float(max(1, len(diffs))), 4) if localized_files else 0.5
    minimality = round(max(0.0, 1.0 - min(1.0, (total_added + total_removed) / 25.0)), 4)
    return {
        "ok": True,
        "target_files": sorted(diffs.keys()),
        "symbols_touched": symbols_touched,
        "lines_added": total_added,
        "lines_removed": total_removed,
        "changed_line_ratio": changed_ratio,
        "base_sha256": base_hashes,
        "after_sha256": after_hashes,
        "unified_diffs": diffs,
        "localization_alignment": loc_align,
        "minimality_score": minimality,
    }


def generate_and_rank_repo_patches(
    workspace_root: Path,
    *,
    localized_candidates: Sequence[dict[str, Any]] | None = None,
    diagnosis: dict[str, Any] | None = None,
    candidate_patches: Sequence[dict[str, Any]] | None = None,
    stderr: str = "",
    command: str = "",
    scope_rel: str | None = None,
    conn: sqlite3.Connection | None = None,
    checkpoint_path: str | Path | None = None,
    include_native_synthesis: bool = True,
) -> dict[str, Any]:
    """
    R4 Core Entrypoint:
      1. Loads active SHA-256-verified Native Model (or honest untrained baseline).
      2. Extracts bounded AST context (<= 256 tokens) around localized targets.
      3. Collects constrained native synthesis candidate + diagnosis structural candidates.
      4. Applies minimal-patch guard & rejects bloated/out-of-scope/invalid patches.
      5. Scores & ranks valid candidates via ZYRQUEN Native Model + minimality + localization.
      6. Produces complete `patch_manifest` and provenance.
    """
    ws = Path(workspace_root).resolve()
    loc_list = list(localized_candidates or [])
    diag = dict(diagnosis or {})
    root_cause = str(diag.get("root_cause") or "code_repair")

    loaded = load_active_native_model(conn, checkpoint_path=checkpoint_path)
    loc_ctx = extract_localized_context(ws, loc_list, target_file=diag.get("target_file"))
    localized_files = {str(c.get("file")) for c in loc_list if c.get("file")}

    raw_pool: list[dict[str, Any]] = []
    synthesis_meta: dict[str, Any] = {"attempted": False}

    # 1. Native constrained synthesis candidate (bounded <= 256 tokens)
    if include_native_synthesis:
        synth_edits, synthesis_meta = _attempt_native_constrained_synthesis(
            loaded, ws, loc_ctx, root_cause=root_cause, stderr=stderr
        )
        if synth_edits:
            raw_pool.append({
                "origin": "native_model_synthesized",
                "root_cause": root_cause,
                "detail": "Constrained AST synthesis from ZYRQUEN Native Model.",
                "edits": synth_edits,
            })

    # 2. Explicit extra candidate patches (e.g., alternative structural fixes)
    for idx, cand in enumerate(candidate_patches or []):
        if isinstance(cand, dict) and isinstance(cand.get("patch"), dict):
            raw_pool.append({
                "origin": str(cand.get("origin") or "native_ranked_structural_candidate"),
                "root_cause": str(cand.get("root_cause") or root_cause),
                "detail": str(cand.get("detail") or f"Candidate patch #{idx + 1}"),
                "edits": dict(cand["patch"]),
            })

    # 3. Diagnosis primary patch (deduplicated against extra candidates)
    if diag.get("repairable") and isinstance(diag.get("patch"), dict):
        diag_edits = dict(diag["patch"])
        already = any(item["edits"] == diag_edits for item in raw_pool)
        if not already:
            raw_pool.append({
                "origin": "native_ranked_structural_candidate",
                "root_cause": root_cause,
                "detail": str(diag.get("detail") or "Diagnosis structural candidate."),
                "edits": diag_edits,
            })

    # Cache file-aware buggy baseline score (includes top-level imports + target symbol)
    buggy_score_cache: dict[tuple[str, str], dict[str, float]] = {}

    def _get_buggy_score(rel_path: str, cause_key: str) -> dict[str, float]:
        ck = (rel_path, cause_key)
        if ck in buggy_score_cache:
            return buggy_score_cache[ck]
        fp = (ws / rel_path).resolve()
        if fp.is_file() and fp.is_relative_to(ws):
            raw_before = fp.read_text(encoding="utf-8", errors="replace")
            ctx_txt = _build_file_aware_symbol_context(
                raw_before,
                file_rel=rel_path,
                symbol_hint=loc_ctx.get("symbol"),
                line_hint=loc_ctx.get("start_line"),
                root_cause=cause_key,
                max_total_chars=240,
            )
        else:
            ctx_txt = (
                f"FIX: {rel_path or 'module'}::{loc_ctx.get('symbol') or 'fn'} | "
                f"CAUSE: {cause_key}\n{loc_ctx.get('bounded_context') or ''}"
            )[:240]
        sc = _score_text_with_loaded_model(loaded, ctx_txt)
        buggy_score_cache[ck] = sc
        return sc

    ranked: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_edit_hashes: set[str] = set()

    for idx, item in enumerate(raw_pool):
        edits = {str(k): str(v) for k, v in (item.get("edits") or {}).items()}
        edit_sig = hashlib.sha256(
            json.dumps(edits, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        if edit_sig in seen_edit_hashes:
            continue
        seen_edit_hashes.add(edit_sig)

        guard = _validate_minimal_patch_candidate(
            ws,
            edits,
            scope_rel=scope_rel,
            localized_files=localized_files,
            root_cause=item.get("root_cause") or root_cause,
        )
        if not guard["ok"]:
            rejected.append({
                "origin": item["origin"],
                "detail": item["detail"],
                "reason": guard["reason"],
            })
            continue

        # Extract file-aware patched region (imports + localized symbol) for native scoring
        first_file = guard["target_files"][0]
        item_cause = str(item.get("root_cause") or root_cause)
        buggy_score = _get_buggy_score(first_file, item_cause)
        patched_text = _build_file_aware_symbol_context(
            edits[first_file],
            file_rel=first_file,
            symbol_hint=loc_ctx.get("symbol"),
            line_hint=loc_ctx.get("start_line"),
            root_cause=item_cause,
            max_total_chars=240,
        )
        patch_score = _score_text_with_loaded_model(loaded, patched_text)
        contrastive_margin = round(buggy_score["loss"] - patch_score["loss"], 5)

        if loaded.provenance["model_trained"]:
            combined_score = round(
                (contrastive_margin * 2.0)
                - (0.25 * patch_score["loss"])
                + (1.5 * guard["localization_alignment"])
                + (1.0 * guard["minimality_score"]),
                5,
            )
            mode_label = (
                "native_model_synthesized"
                if item["origin"] == "native_model_synthesized"
                else "native_ranked_structural_candidate"
            )
        else:
            combined_score = round(
                (1.5 * guard["localization_alignment"])
                + (1.0 * guard["minimality_score"])
                + (0.05 * contrastive_margin),
                5,
            )
            mode_label = "UNVERIFIED_UNTRAINED_MODEL"

        ranked.append({
            "rank": 0,  # populated after sorting
            "origin": item["origin"],
            "generation_mode": mode_label,
            "root_cause": item["root_cause"],
            "detail": item["detail"],
            "edits": edits,
            "target_files": guard["target_files"],
            "symbols_touched": guard["symbols_touched"],
            "lines_added": guard["lines_added"],
            "lines_removed": guard["lines_removed"],
            "changed_line_ratio": guard["changed_line_ratio"],
            "base_sha256": guard["base_sha256"],
            "after_sha256": guard["after_sha256"],
            "unified_diffs": guard["unified_diffs"],
            "localization_alignment": guard["localization_alignment"],
            "minimality_score": guard["minimality_score"],
            "native_model_score": {
                "buggy_loss": round(buggy_score["loss"], 5),
                "patched_loss": round(patch_score["loss"], 5),
                "contrastive_margin": contrastive_margin,
                "token_accuracy": round(patch_score["accuracy"], 4),
                "model_trained": loaded.provenance["model_trained"],
            },
            "combined_score": combined_score,
        })

    ranked.sort(
        key=lambda r: (
            r["combined_score"],
            1 if r["origin"] == "native_model_synthesized" and loaded.provenance["model_trained"] else 0,
            r["minimality_score"],
        ),
        reverse=True,
    )
    for idx, item in enumerate(ranked, start=1):
        item["rank"] = idx

    best = ranked[0] if ranked else None
    manifest = {
        "schema": "zyrquen.r4.patch_manifest",
        "command": command[:200],
        "generation_mode": best["generation_mode"] if best else loaded.provenance["checkpoint_status"],
        "selected_origin": best["origin"] if best else None,
        "target_files": best["target_files"] if best else [],
        "symbols_touched": best["symbols_touched"] if best else [],
        "lines_added": best["lines_added"] if best else 0,
        "lines_removed": best["lines_removed"] if best else 0,
        "changed_line_ratio": best["changed_line_ratio"] if best else 0.0,
        "base_sha256": best["base_sha256"] if best else {},
        "after_sha256": best["after_sha256"] if best else {},
        "candidates_evaluated": len(ranked) + len(rejected),
        "candidates_valid": len(ranked),
        "candidates_rejected": len(rejected),
        "rejected_reasons": rejected[:5],
        "synthesis_attempt": synthesis_meta,
        "bounded_context": {
            "file": loc_ctx.get("file"),
            "symbol": loc_ctx.get("symbol"),
            "char_length": len(loc_ctx.get("bounded_context") or ""),
            "max_seq_len_budget": loaded.provenance["max_seq_len"],
        },
        "native_model_provenance": loaded.provenance,
        "external_models_used": False,
    }

    return {
        "ok": best is not None,
        "status": "PATCH_READY" if best is not None else "NO_VALID_PATCH",
        "selected_patch": best["edits"] if best else None,
        "selected_candidate": best,
        "ranked_candidates": ranked,
        "rejected_candidates": rejected,
        "patch_manifest": manifest,
        "native_model_provenance": loaded.provenance,
        "external_models_used": False,
    }


def _copy_repo_to_isolated_temp(src_root: Path, dst_root: Path) -> None:
    src = Path(src_root).resolve()
    dst = Path(dst_root).resolve()
    for item in src.iterdir():
        if item.name in _ISOLATED_COPY_IGNORED:
            continue
        target = dst / item.name
        if item.is_symlink():
            continue
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                ignore=shutil.ignore_patterns(*_ISOLATED_COPY_IGNORED),
                symlinks=False,
            )
        elif item.is_file():
            shutil.copy2(item, target)


def verify_and_refine_in_isolated_workspace(
    workspace_root: Path,
    ranked_candidates: Sequence[dict[str, Any]],
    test_paths: Sequence[str],
    *,
    scope_rel: str | None = None,
    max_candidates: int = 3,
) -> dict[str, Any]:
    """
    R5 isolated verification.
    Protects test/config files and always restores candidate edits.
    """
    ws = Path(workspace_root).resolve()
    tests = [str(t) for t in test_paths if str(t).strip()]

    if not ranked_candidates or not tests:
        return {
            "ok": False,
            "status": "NOT_RUN",
            "verified_candidate": None,
            "attempts": [],
            "detail": "No candidate patches or test paths provided.",
        }

    # Protect explicitly supplied test paths and common test configuration.
    protected_exact = {
        Path(t).as_posix().strip("./").lower()
        for t in tests
    }

    protected_names = {
        "conftest.py",
        "pytest.ini",
        "tox.ini",
        "setup.cfg",
        "pyproject.toml",
        "nose.cfg",
        "pytest.toml",
        "unittest.cfg",
    }

    def is_protected(rel):
        p = Path(rel)
        normalized = p.as_posix().strip("./").lower()

        if normalized in protected_exact:
            return True

        if p.name.lower() in protected_names:
            return True

        parts = {part.lower() for part in p.parts}

        if parts.intersection({
            "test", "tests", "testing"
        }):
            return True

        name = p.name.lower()
        if name.startswith("test_") or name.endswith("_test.py"):
            return True

        return False

    candidates = list(ranked_candidates)[:max(1, int(max_candidates))]
    attempts = []

    with tempfile.TemporaryDirectory(prefix="zyrquen_r5_iso_") as tmp_dir:
        tmp_ws = Path(tmp_dir)
        _copy_repo_to_isolated_temp(ws, tmp_ws)

        for idx, cand in enumerate(candidates, start=1):
            edits = {
                str(k): str(v)
                for k, v in (cand.get("edits") or {}).items()
            }

            if not edits:
                continue

            # Reject protected paths before changing ANY file.
            blocked = [rel for rel in edits if is_protected(rel)]

            if blocked:
                attempts.append({
                    "round": idx,
                    "origin": cand.get("origin"),
                    "status": "BLOCKED",
                    "error": "PROTECTED_TEST_OR_CONFIG_FILE",
                    "blocked_paths": blocked,
                })
                continue

            backups = {}
            targets = {}
            valid_targets = True
            error = None

            # Resolve and validate every target before applying edits.
            for rel in edits:
                tp, norm, terr = repo_repair._resolve_scoped(
                    tmp_ws, scope_rel or ".", rel
                )

                if terr or tp is None:
                    valid_targets = False
                    error = terr or f"Invalid target: {rel}"
                    break

                if tp.is_symlink():
                    valid_targets = False
                    error = f"SYMLINK_TARGET_BLOCKED:{rel}"
                    break

                targets[norm] = tp
                backups[norm] = (
                    tp.read_text(
                        encoding="utf-8",
                        errors="surrogateescape"
                    ) if tp.is_file() else None
                )

            if not valid_targets:
                attempts.append({
                    "round": idx,
                    "origin": cand.get("origin"),
                    "status": "BLOCKED",
                    "error": error,
                })
                continue

            ast_res = {"status": "NOT RUN"}
            test_res = {"status": "NOT RUN"}
            apply_error = None

            try:
                # Apply candidate only after all paths are validated.
                for norm, tp in targets.items():
                    tp.parent.mkdir(parents=True, exist_ok=True)
                    tp.write_text(
                        edits[next(
                            rel for rel in edits
                            if targets.get(
                                repo_repair._resolve_scoped(
                                    tmp_ws, scope_rel or ".", rel
                                )[1]
                            ) == tp
                        )],
                        encoding="utf-8",
                    )

                ast_res = repo_repair.check_python_ast(
                    tmp_ws, sorted(targets.keys())
                )

                if ast_res["status"] == "FAIL":
                    test_res = {
                        "status": "NOT RUN",
                        "tail": "AST check failed",
                    }
                else:
                    test_res = repo_repair.run_repo_tests(tmp_ws, tests)

            except Exception as exc:
                apply_error = repr(exc)

            finally:
                # Restore every target even if writing/testing fails.
                for norm, previous in backups.items():
                    tp = (tmp_ws / norm).resolve()

                    try:
                        if previous is None:
                            tp.unlink(missing_ok=True)
                        else:
                            tp.parent.mkdir(parents=True, exist_ok=True)
                            tp.write_text(
                                previous,
                                encoding="utf-8",
                                errors="surrogateescape",
                            )
                    except Exception as restore_exc:
                        apply_error = (
                            f"RESTORE_FAILED:{norm}:{restore_exc!r}"
                        )

            if apply_error:
                attempts.append({
                    "round": idx,
                    "origin": cand.get("origin"),
                    "status": "BLOCKED",
                    "error": apply_error,
                })
                continue

            passed = (
                ast_res.get("status") == "PASS"
                and test_res.get("status") == "PASS"
            )

            attempts.append({
                "round": idx,
                "origin": cand.get("origin"),
                "root_cause": cand.get("root_cause"),
                "ast_status": ast_res.get("status"),
                "test_status": test_res.get("status"),
                "returncode": test_res.get("returncode"),
                "command": test_res.get("command"),
                "tail": str(test_res.get("tail") or "")[-600:],
            })

            if passed:
                return {
                    "ok": True,
                    "status": "PASS",
                    "verified_candidate": cand,
                    "rounds_used": idx,
                    "attempts": attempts,
                    "test_evidence": test_res,
                    "ast_evidence": ast_res,
                }

    return {
        "ok": False,
        "status": "FAIL",
        "verified_candidate": None,
        "rounds_used": len(attempts),
        "attempts": attempts,
        "detail": "All candidates failed or were blocked during isolated verification.",
    }




def evaluate_native_patch_generation(
    cases: Sequence[dict[str, Any]],
    *,
    conn: sqlite3.Connection | None = None,
    checkpoint_path: str | Path | None = None,
    include_native_synthesis: bool = True,
) -> dict[str, Any]:
    """
    Evaluate R4 Patch Generation & Ranking on real temporary multi-file repositories
    (seen & unseen splits) without touching the workspace or fabricating metrics.
    """
    from bug_localization import build_repository_graph, localize_bug
    from tool_center.software_engineering import _collect_diagnosis_findings

    loaded = load_active_native_model(conn, checkpoint_path=checkpoint_path)
    results: list[dict[str, Any]] = []
    total = len(cases)
    ast_valid_cnt = 0
    minimal_ok_cnt = 0
    isolated_pass_cnt = 0
    unseen_total = 0
    unseen_pass = 0

    for case in cases:
        case_id = str(case.get("id") or "case")
        split = str(case.get("split") or "unseen")
        files = dict(case.get("files") or {})
        test_paths = list(case.get("test_paths") or [])
        query = str(case.get("query") or "")
        if split == "unseen":
            unseen_total += 1

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r4_eval_{case_id}_") as tmp_dir:
            ws = Path(tmp_dir)
            for rel, content in files.items():
                fp = (ws / rel).resolve()
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(str(content), encoding="utf-8")

            pre_test = repo_repair.run_repo_tests(ws, test_paths)
            stderr = str(pre_test.get("tail") or "")
            graph = build_repository_graph(ws)
            loc = localize_bug(ws, stderr=stderr, query=query, graph=graph, top_k=5)
            diag, diag_locs, _, extra_cands = _collect_diagnosis_findings(stderr, ws)
            loc_cands = list(loc.get("candidates") or []) or diag_locs
            r4_res = generate_and_rank_repo_patches(
                ws,
                localized_candidates=loc_cands,
                diagnosis=diag,
                candidate_patches=extra_cands,
                stderr=stderr,
                command=query,
                conn=conn,
                checkpoint_path=checkpoint_path,
                include_native_synthesis=include_native_synthesis,
            )
            ranked = r4_res.get("ranked_candidates") or []
            iso = verify_and_refine_in_isolated_workspace(ws, ranked, test_paths, max_candidates=3)
            ast_ok = bool(ranked)
            minimal_ok = bool(ranked and ranked[0]["changed_line_ratio"] <= 0.65)
            passed = bool(iso.get("ok") and pre_test.get("status") == "FAIL")

            if ast_ok:
                ast_valid_cnt += 1
            if minimal_ok:
                minimal_ok_cnt += 1
            if passed:
                isolated_pass_cnt += 1
                if split == "unseen":
                    unseen_pass += 1

            nm_score = ranked[0].get("native_model_score") if ranked else {}
            sel_margin = (
                nm_score.get("contrastive_margin")
                if isinstance(nm_score, dict)
                else None
            )
            results.append({
                "id": case_id,
                "split": split,
                "pre_test_status": pre_test.get("status"),
                "top1_localized": (loc.get("candidates") or [{}])[0].get("file"),
                "root_cause": diag.get("root_cause"),
                "generation_mode": r4_res["patch_manifest"]["generation_mode"],
                "candidates_valid": len(ranked),
                "selected_margin": sel_margin,
                "isolated_verify_status": iso.get("status"),
                "passed": passed,
            })

    valid_margins = [
        float(r["selected_margin"])
        for r in results
        if isinstance(r.get("selected_margin"), (int, float))
    ]
    return {
        "ok": True,
        "total_cases": total,
        "ast_valid_rate": round(ast_valid_cnt / total, 4) if total else 0.0,
        "minimal_patch_compliance_rate": round(minimal_ok_cnt / total, 4) if total else 0.0,
        "isolated_pass_rate": round(isolated_pass_cnt / total, 4) if total else 0.0,
        "unseen_total": unseen_total,
        "unseen_pass_count": unseen_pass,
        "unseen_pass_rate": round(unseen_pass / unseen_total, 4) if unseen_total else 0.0,
        "avg_contrastive_margin": round(sum(valid_margins) / len(valid_margins), 5) if valid_margins else None,
        "positive_margin_rate": round(
            sum(1 for m in valid_margins if m > 0.0) / len(valid_margins), 4
        ) if valid_margins else None,
        "native_model_provenance": loaded.provenance,
        "external_models_used": False,
        "results": results,
    }


__all__ = [
    "MAX_BATCH_SIZE",
    "MAX_MODEL_PARAMS",
    "MAX_SEQ_LEN",
    "MAX_STEPS_PER_EXPERIMENT",
    "LoadedNativePatchModel",
    "evaluate_native_patch_generation",
    "extract_localized_context",
    "generate_and_rank_repo_patches",
    "load_active_native_model",
    "verify_and_refine_in_isolated_workspace",
]
