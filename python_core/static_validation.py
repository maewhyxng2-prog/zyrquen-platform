"""Real Python static validation (syntax via the stdlib compiler front-end)."""

from __future__ import annotations

import ast
from typing import Any


class PythonSyntaxValidator:
    """Returns {"status": "valid"|"invalid", "problems": [...]}; never raises on bad source."""

    def validate(self, code_str: str) -> dict[str, Any]:
        try:
            ast.parse(code_str)
        except SyntaxError as exc:
            return {
                "status": "invalid",
                "problems": [
                    {"type": "SyntaxError", "message": exc.msg, "line": exc.lineno, "column": exc.offset}
                ],
            }
        except (ValueError, RecursionError, MemoryError) as exc:
            return {"status": "invalid", "problems": [{"type": type(exc).__name__, "message": str(exc)}]}
        return {"status": "valid", "problems": []}
