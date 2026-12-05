"""Language registry, static validation, code-contract analysis and build-validation gate.

Replaces the removed legacy `apps.core.intelligence.*` helpers with self-contained
implementations. Unsupported languages fail closed (never reported as valid).
"""

from __future__ import annotations

import json
from typing import Any

from static_validation import PythonSyntaxValidator


class ProgrammingLanguageRegistry:
    def __init__(self) -> None:
        self._langs: dict[str, tuple[str, ...]] = {"python": (".py",)}

    def register(self, name: str, extensions: tuple[str, ...]) -> None:
        self._langs[str(name).strip().lower()] = tuple(extensions)

    def is_registered(self, name: Any) -> bool:
        return str(name or "").strip().lower() in self._langs

    def language_for_path(self, path: str) -> str | None:
        low = str(path).lower()
        for name, exts in self._langs.items():
            if any(low.endswith(e) for e in exts):
                return name
        return None


class StaticValidationInterface:
    def __init__(self, registry: ProgrammingLanguageRegistry) -> None:
        self.registry = registry

    def validate(self, language: str, source: str) -> dict[str, Any]:
        lang = str(language or "").strip().lower()
        if not self.registry.is_registered(lang):
            return {"status": "unsupported", "language": lang, "problems": [{"message": f"Language '{lang}' not registered."}]}
        if lang == "python":
            return {"language": lang, **PythonSyntaxValidator().validate(source)}
        if lang == "json":
            try:
                json.loads(source)
            except json.JSONDecodeError as exc:
                return {"status": "invalid", "language": lang, "problems": [{"message": exc.msg, "line": exc.lineno, "column": exc.colno}]}
            return {"status": "valid", "language": lang, "problems": []}
        # No real static checker is available for this language: fail closed.
        return {
            "status": "unsupported",
            "language": lang,
            "problems": [{"message": f"No static validator implemented for '{lang}'."}],
        }


def _check_files(files: Any, reg: ProgrammingLanguageRegistry, language: str, problems: list[dict[str, Any]]) -> None:
    if not isinstance(files, list) or not files:
        problems.append({"field": "files", "message": "files must be a non-empty list."})
        return
    iface = StaticValidationInterface(reg)
    for i, f in enumerate(files):
        if not isinstance(f, dict) or not isinstance(f.get("path"), str) or not isinstance(f.get("content"), str):
            problems.append({"field": f"files[{i}]", "message": "each file needs string 'path' and 'content'."})
            continue
        path = f["path"]
        if path.startswith("/") or ".." in path.replace("\\", "/").split("/"):
            problems.append({"field": f"files[{i}].path", "message": "path escapes workspace."})
            continue
        lang = reg.language_for_path(path) or language
        res = iface.validate(lang, f["content"])
        if res["status"] == "invalid":
            problems.append({"field": f"files[{i}]", "message": "static validation failed", "details": res["problems"]})


def analyze_code_task(task: dict[str, Any], reg: ProgrammingLanguageRegistry) -> dict[str, Any]:
    problems: list[dict[str, Any]] = []
    if not str(task.get("task_id") or task.get("id") or "").strip():
        problems.append({"field": "task_id", "message": "task_id is required."})
    if not reg.is_registered(task.get("language")):
        problems.append({"field": "language", "message": "language missing or not registered."})
    if not str(task.get("instructions") or task.get("description") or "").strip():
        problems.append({"field": "instructions", "message": "instructions are required."})
    return {"status": "invalid_task" if problems else "valid_task", "problems": problems}


def analyze_code_output(output: dict[str, Any], reg: ProgrammingLanguageRegistry, expected_task_id: Any = None) -> dict[str, Any]:
    problems: list[dict[str, Any]] = []
    tid = str(output.get("task_id") or "").strip()
    if not tid:
        problems.append({"field": "task_id", "message": "task_id is required."})
    elif expected_task_id and tid != str(expected_task_id):
        problems.append({"field": "task_id", "message": f"task_id '{tid}' does not match expected '{expected_task_id}'."})
    language = str(output.get("language") or "").strip().lower()
    if not reg.is_registered(language):
        problems.append({"field": "language", "message": "language missing or not registered."})
    else:
        _check_files(output.get("files"), reg, language, problems)
    return {"status": "invalid_output" if problems else "valid_output", "problems": problems}


class BuildValidationUnavailable(RuntimeError):
    pass


class BuildValidationInterface:
    """Fail-closed: no deployment/build runner is enabled without explicit approval."""

    def validate(self, specification: dict[str, Any], manifest: dict[str, Any]) -> None:
        raise BuildValidationUnavailable("BuildValidationInterface is IN_DEVELOPMENT (fail-closed); no build runner enabled.")
