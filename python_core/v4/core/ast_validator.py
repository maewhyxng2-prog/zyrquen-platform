"""Real Python AST & Compile Validation Engine for ZYRQUEN V4."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ASTValidationResult:
    valid: bool
    compilable: bool
    error_type: Optional[str]
    error_msg: Optional[str]
    lineno: Optional[int]
    col_offset: Optional[int]
    num_nodes: int
    function_names: Tuple[str, ...] = field(default_factory=tuple)
    top_level_non_def_statements: int = 0
    incomplete_eof: bool = False

    def to_dict(self) -> Dict[str, Any]:
        payload = asdict(self)
        payload["function_names"] = list(self.function_names)
        return payload


_INCOMPLETE_MARKERS = (
    "was never closed",
    "expected an indented block",
    "unexpected eof",
    "eof while scanning",
    "unterminated",
)


class ASTValidator:
    """Real Python AST + bytecode compilation analyzer (zero mocks)."""

    @staticmethod
    def validate_code(code_str: str) -> Tuple[bool, Dict[str, Any]]:
        res = ASTValidator.inspect(code_str)
        return res.valid and res.compilable, res.to_dict()

    @staticmethod
    def inspect(code_str: str) -> ASTValidationResult:
        text = str(code_str or "")
        if not text.strip():
            return ASTValidationResult(
                valid=False,
                compilable=False,
                error_type="SyntaxError",
                error_msg="empty code",
                lineno=1,
                col_offset=0,
                num_nodes=0,
                incomplete_eof=True,
            )

        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            msg = str(exc.msg or "")
            lower_msg = msg.lower()
            incomplete = any(marker in lower_msg for marker in _INCOMPLETE_MARKERS)
            return ASTValidationResult(
                valid=False,
                compilable=False,
                error_type=type(exc).__name__,
                error_msg=msg,
                lineno=exc.lineno,
                col_offset=exc.offset,
                num_nodes=0,
                incomplete_eof=incomplete,
            )
        except Exception as exc:
            return ASTValidationResult(
                valid=False,
                compilable=False,
                error_type=type(exc).__name__,
                error_msg=str(exc),
                lineno=None,
                col_offset=None,
                num_nodes=0,
                incomplete_eof=False,
            )

        compilable = True
        compile_err_type: Optional[str] = None
        compile_err_msg: Optional[str] = None
        try:
            compile(tree, "<zyrquen_v4_ast>", "exec")
        except Exception as exc:
            compilable = False
            compile_err_type = type(exc).__name__
            compile_err_msg = str(exc)

        fn_names: List[str] = []
        non_def_count = 0
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_names.append(stmt.name)
            else:
                non_def_count += 1

        return ASTValidationResult(
            valid=True,
            compilable=compilable,
            error_type=compile_err_type,
            error_msg=compile_err_msg,
            lineno=None,
            col_offset=None,
            num_nodes=len(list(ast.walk(tree))),
            function_names=tuple(fn_names),
            top_level_non_def_statements=non_def_count,
            incomplete_eof=False,
        )
