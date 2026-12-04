"""Real Isolated Subprocess Execution Sandbox & Failure Classifier for ZYRQUEN V4."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_PYTHON_CORE = Path(__file__).resolve().parents[2]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.zyrquen_v2_trainer import (  # noqa: E402
    ERROR_TYPES,
    CodingTask,
    EvalReport,
    extract_first_python_function,
)
from v4.core.ast_validator import ASTValidator  # noqa: E402

_ALL_FAILURE_BUCKETS: Tuple[str, ...] = ERROR_TYPES + ("RuntimeError",)


def classify_failure(passed: bool, info: str, error_type: Optional[str] = None) -> str:
    if passed:
        return "passed"
    if error_type and error_type in _ALL_FAILURE_BUCKETS:
        return error_type
    text = str(info or "")
    if text == "timeout":
        return "timeout"
    if "IndentationError" in text or "TabError" in text or "SyntaxError" in text:
        return "SyntaxError"
    for name in ("NameError", "TypeError", "AssertionError", "RuntimeError"):
        if name in text:
            return name
    return "other"


@dataclass
class V4EvalSummary:
    report: EvalReport
    ast_valid_rate: float
    syntax_valid_rate: float
    sandbox_exec_rate: float
    functional_pass_rate: float
    error_breakdown: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "avg_loss": self.report.avg_loss,
            "ast_valid_rate": round(self.ast_valid_rate, 4),
            "syntax_valid_rate": round(self.syntax_valid_rate, 4),
            "sandbox_exec_rate": round(self.sandbox_exec_rate, 4),
            "functional_pass_rate": round(self.functional_pass_rate, 4),
            "passed_count": self.report.passed_count,
            "total_count": self.report.total_count,
            "error_breakdown": dict(self.error_breakdown),
            "details": list(self.report.details),
        }


class ExecutionSandbox:
    """Real isolated subprocess execution engine (`python -I`, timeout enforced)."""

    @staticmethod
    def execute_code(
        code_str: str,
        test_code: str = "",
        timeout_sec: float = 2.0,
    ) -> Dict[str, Any]:
        cleaned = extract_first_python_function(code_str)
        ast_res = ASTValidator.inspect(cleaned)
        if not (ast_res.valid and ast_res.compilable):
            err_msg = f"{ast_res.error_type or 'SyntaxError'}: {ast_res.error_msg}"
            if ast_res.lineno is not None:
                err_msg += f" (line {ast_res.lineno})"
            return {
                "success": False,
                "sandbox_executed": False,
                "ast_valid": False,
                "syntax_valid": False,
                "output": "",
                "error_type": "SyntaxError",
                "traceback": err_msg,
                "cleaned_code": cleaned,
            }

        harness = (
            f"{cleaned}\n\n"
            f"# --- ZYRQUEN V4 Verification Harness ---\n"
            f"{test_code}\n"
            f"print('__ZYRQUEN_V4_SANDBOX_PASS__')\n"
        )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=True, encoding="utf-8"
        ) as tmp:
            tmp.write(harness)
            tmp.flush()
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", tmp.name],
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
            except subprocess.TimeoutExpired:
                return {
                    "success": False,
                    "sandbox_executed": True,
                    "ast_valid": True,
                    "syntax_valid": True,
                    "output": "",
                    "error_type": "timeout",
                    "traceback": "timeout",
                    "cleaned_code": cleaned,
                }
            except Exception as exc:
                return {
                    "success": False,
                    "sandbox_executed": False,
                    "ast_valid": True,
                    "syntax_valid": True,
                    "output": "",
                    "error_type": "other",
                    "traceback": str(exc)[:240],
                    "cleaned_code": cleaned,
                }

        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        passed = proc.returncode == 0 and "__ZYRQUEN_V4_SANDBOX_PASS__" in stdout
        msg = (stderr or stdout).strip()[-320:]
        err_cat = classify_failure(passed, msg)
        return {
            "success": passed,
            "sandbox_executed": True,
            "ast_valid": True,
            "syntax_valid": True,
            "output": stdout.strip(),
            "error_type": err_cat,
            "traceback": "" if passed else msg,
            "cleaned_code": cleaned,
        }

    @classmethod
    def evaluate_tasks(
        cls,
        tasks: Sequence[CodingTask],
        generate_fn: Callable[[str], Any],
        loss_fn: Optional[Callable[[List[str]], Optional[float]]] = None,
        *,
        timeout_sec: float = 2.0,
    ) -> V4EvalSummary:
        if not tasks:
            empty = EvalReport(
                avg_loss=None,
                exec_pass_rate=0.0,
                passed_count=0,
                total_count=0,
                details=[],
                error_breakdown={k: 0 for k in ERROR_TYPES},
            )
            return V4EvalSummary(empty, 0.0, 0.0, 0.0, 0.0, dict(empty.error_breakdown))

        loss_texts = [t.reference_solution or t.prompt for t in tasks]
        avg_loss = loss_fn(loss_texts) if loss_fn is not None else None

        details: List[Dict[str, Any]] = []
        ast_valid_cnt = 0
        syntax_valid_cnt = 0
        sandbox_exec_cnt = 0
        passed_cnt = 0

        for task in tasks:
            gen_out = generate_fn(task.prompt)
            if isinstance(gen_out, tuple):
                raw_code = str(gen_out[0])
                gen_ast_meta = gen_out[1] if len(gen_out) > 1 else {}
            else:
                raw_code = str(gen_out)
                gen_ast_meta = {}

            res = cls.execute_code(raw_code, task.test_code, timeout_sec=timeout_sec)
            if res["ast_valid"]:
                ast_valid_cnt += 1
            if res["syntax_valid"]:
                syntax_valid_cnt += 1
            if res["sandbox_executed"]:
                sandbox_exec_cnt += 1
            if res["success"]:
                passed_cnt += 1

            err_bucket = (
                "other"
                if res["error_type"] == "RuntimeError"
                else res["error_type"]
            )
            details.append(
                {
                    "task_id": task.task_id,
                    "family": task.family,
                    "category": task.category,
                    "passed": bool(res["success"]),
                    "ast_valid": bool(res["ast_valid"]),
                    "syntax_valid": bool(res["syntax_valid"]),
                    "sandbox_executed": bool(res["sandbox_executed"]),
                    "error_type": res["error_type"],
                    "bucket": err_bucket,
                    "info": res["traceback"] or "__ZYRQUEN_V4_SANDBOX_PASS__",
                    "raw_output": raw_code,
                    "extracted_code": res["cleaned_code"],
                    "decoder_ast_meta": gen_ast_meta,
                }
            )

        counts = Counter(d["bucket"] for d in details)
        breakdown = {k: int(counts.get(k, 0)) for k in ERROR_TYPES}
        total = len(tasks)
        report = EvalReport(
            avg_loss=avg_loss,
            exec_pass_rate=passed_cnt / total,
            passed_count=passed_cnt,
            total_count=total,
            details=details,
            error_breakdown=breakdown,
        )
        return V4EvalSummary(
            report=report,
            ast_valid_rate=ast_valid_cnt / total,
            syntax_valid_rate=syntax_valid_cnt / total,
            sandbox_exec_rate=sandbox_exec_cnt / total,
            functional_pass_rate=passed_cnt / total,
            error_breakdown=breakdown,
        )
