"""Sandbox static analysis and policy definitions for restricted Python execution."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Literal

SandboxMode = Literal["snippet", "workspace"]

# External / non-native Python or web LLM modules blocked by policy.
DEFAULT_PROHIBITED_PYTHON_DOTTED_PREFIXES: tuple[str, ...] = (
    "openai",
    "anthropic",
    "google.genai",
    "google.generativeai",
    "vertexai",
    "langchain",
    "llamaindex",
    "llama_index",
    "transformers",
    "diffusers",
    "accelerate",
    "peft",
    "bitsandbytes",
    "vllm",
    "ollama",
    "litellm",
    "cohere",
    "mistralai",
    "groq",
    "together",
    "fireworks",
    "replicate",
    "huggingface_hub",
    "datasets",
    "tokenizers",
    "tiktoken",
    "torch",
    "tensorflow",
    "keras",
    "jax",
    "flax",
)

DEFAULT_PROHIBITED_PYTHON_LLM_MODULES: frozenset[str] = frozenset(
    {
        "openai",
        "anthropic",
        "vertexai",
        "langchain",
        "llamaindex",
        "llama_index",
        "transformers",
        "diffusers",
        "accelerate",
        "peft",
        "bitsandbytes",
        "vllm",
        "ollama",
        "litellm",
        "cohere",
        "mistralai",
        "groq",
        "together",
        "fireworks",
        "replicate",
        "huggingface_hub",
        "datasets",
        "tokenizers",
        "tiktoken",
        "torch",
        "tensorflow",
        "keras",
        "jax",
        "flax",
    }
)

# OS / process / network / dynamic-execution modules blocked globally.
BASE_BLOCKED_MODULES: frozenset[str] = frozenset(
    {
        "subprocess",
        "os",
        "socket",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "telnetlib",
        "ctypes",
        "multiprocessing",
        "pty",
        "fcntl",
        "termios",
        "resource",
        "signal",
        "shutil",
        "glob",
        "importlib",
        "pkgutil",
        "modulefinder",
        "runpy",
        "code",
        "codeop",
        "builtins",
        "__builtin__",
        "sys",
        "pickle",
        "marshal",
        "shelve",
        "dbm",
        "sqlite3",
        "zipimport",
        "webbrowser",
        "antigravity",
    }
)

# Modules needed by unittest/fixture helpers in workspace mode (while still
# excluding pathlib/io from unrestricted global snippet execution unless needed).
WORKSPACE_ALLOWED_STDLIB_MODULES: frozenset[str] = frozenset(
    {
        "pathlib",
        "io",
        "json",
        "unittest",
        "dataclasses",
        "typing",
        "re",
        "math",
        "collections",
        "itertools",
        "functools",
        "datetime",
        "copy",
        "tempfile",
    }
)

SNIPPET_BLOCKED_MODULES: frozenset[str] = frozenset(
    BASE_BLOCKED_MODULES | {"pathlib", "io"}
)

WORKSPACE_BLOCKED_MODULES: frozenset[str] = frozenset(
    BASE_BLOCKED_MODULES - WORKSPACE_ALLOWED_STDLIB_MODULES
)

BLOCKED_BUILTINS_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "breakpoint",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "memoryview",
        "classmethod",
        "staticmethod",
    }
)

BLOCKED_ATTRIBUTE_NAMES: frozenset[str] = frozenset(
    {
        "__subclasses__",
        "__bases__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__code__",
        "__closure__",
        "__dict__",
        "__import__",
        "__loader__",
        "__spec__",
        "__wrapped__",
        "f_globals",
        "f_locals",
        "f_builtins",
        "f_back",
        "gi_frame",
        "gi_code",
        "cr_frame",
        "cr_code",
        "ag_frame",
        "ag_code",
        "system",
        "popen",
        "execv",
        "execve",
        "execl",
        "execlp",
        "execle",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnlpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "spawnvpe",
        "fork",
        "forkpty",
        "kill",
        "killpg",
        "setsid",
        "setuid",
        "setgid",
        "chroot",
        "chmod",
        "chown",
        "symlink",
        "link",
        "unlink",
        "remove",
        "rmdir",
        "rename",
        "replace",
        "loads",
        "dumps",
        "load",
        "dump",
    }
)


@dataclass(frozen=True)
class PolicyConfig:
    """Configuration for static AST policy checking."""

    mode: SandboxMode = "snippet"
    prohibited_dotted_prefixes: tuple[str, ...] = DEFAULT_PROHIBITED_PYTHON_DOTTED_PREFIXES
    prohibited_llm_modules: frozenset[str] = DEFAULT_PROHIBITED_PYTHON_LLM_MODULES
    allow_relative_imports: bool = False
    allow_wildcard_imports: bool = False
    allow_dunder_attributes: bool = False


def get_blocked_modules_for_mode(mode: SandboxMode) -> frozenset[str]:
    """Return blocked module names for 'snippet' or 'workspace' mode."""
    if mode == "workspace":
        return WORKSPACE_BLOCKED_MODULES
    return SNIPPET_BLOCKED_MODULES


def _is_prohibited_module(
    module_name: str,
    blocked_modules: frozenset[str],
    prohibited_prefixes: tuple[str, ...],
    prohibited_llm_modules: frozenset[str],
) -> tuple[bool, bool]:
    """Return (is_violation, is_external_llm_violation) for a module name."""
    normalized = module_name.strip()
    if not normalized:
        return False, False

    top_level = normalized.split(".", 1)[0]
    if normalized in blocked_modules or top_level in blocked_modules:
        return True, False

    if normalized in prohibited_llm_modules or top_level in prohibited_llm_modules:
        return True, True

    for prefix in prohibited_prefixes:
        if normalized == prefix or normalized.startswith(f"{prefix}."):
            return True, True

    return False, False


def _attribute_chain_parts(node: ast.AST) -> list[str]:
    """Extract dotted chain names from an Attribute/Name expression if static."""
    parts: list[str] = []
    current: ast.AST | None = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
        parts.reverse()
        return parts
    return []


class _SandboxPolicyVisitor(ast.NodeVisitor):
    """AST visitor enforcing restricted-subprocess policy rules."""

    def __init__(self, config: PolicyConfig) -> None:
        self.config = config
        self.blocked_modules = get_blocked_modules_for_mode(config.mode)
        self.violations: list[str] = []
        self.external_models_used: bool = False
        self.aliased_blocked_names: dict[str, str] = {}

    def _record(self, msg: str, *, is_llm: bool = False) -> None:
        if msg not in self.violations:
            self.violations.append(msg)
        if is_llm:
            self.external_models_used = True

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            violation, is_llm = _is_prohibited_module(
                alias.name,
                self.blocked_modules,
                self.config.prohibited_dotted_prefixes,
                self.config.prohibited_llm_modules,
            )
            if violation:
                self._record(f"Blocked import '{alias.name}' in {self.config.mode} mode.", is_llm=is_llm)
            if alias.asname:
                if violation:
                    self.aliased_blocked_names[alias.asname] = alias.name
                elif alias.name in self.blocked_modules or alias.name.split(".", 1)[0] in self.blocked_modules:
                    self.aliased_blocked_names[alias.asname] = alias.name
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if (node.level or 0) > 0 and not self.config.allow_relative_imports:
            self._record(f"Relative import (level={node.level}) is not allowed in sandbox.")

        module_name = node.module or ""
        if module_name:
            mod_violation, mod_is_llm = _is_prohibited_module(
                module_name,
                self.blocked_modules,
                self.config.prohibited_dotted_prefixes,
                self.config.prohibited_llm_modules,
            )
            if mod_violation:
                self._record(
                    f"Blocked import from '{module_name}' in {self.config.mode} mode.",
                    is_llm=mod_is_llm,
                )

        for alias in node.names:
            if alias.name == "*" and not self.config.allow_wildcard_imports:
                self._record(
                    f"Wildcard import '*' from '{module_name or '<relative>'}' is not allowed."
                )
                continue

            qualified = f"{module_name}.{alias.name}" if module_name else alias.name
            sym_violation, sym_is_llm = _is_prohibited_module(
                qualified,
                self.blocked_modules,
                self.config.prohibited_dotted_prefixes,
                self.config.prohibited_llm_modules,
            )
            if sym_violation:
                self._record(f"Blocked imported symbol '{qualified}'.", is_llm=sym_is_llm)

            if alias.name in BLOCKED_ATTRIBUTE_NAMES or alias.name in BLOCKED_BUILTINS_CALLS:
                self._record(f"Blocked symbol reference '{qualified}'.")

            if alias.asname and (sym_violation or alias.name in self.blocked_modules):
                self.aliased_blocked_names[alias.asname] = qualified

        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name):
            if func.id in BLOCKED_BUILTINS_CALLS:
                self._record(f"Blocked call to '{func.id}()'.")
            elif func.id in self.aliased_blocked_names:
                self._record(
                    f"Blocked call via restricted alias '{func.id}' ({self.aliased_blocked_names[func.id]})."
                )
        elif isinstance(func, ast.Attribute):
            chain = _attribute_chain_parts(func)
            if chain and chain[0] in self.aliased_blocked_names:
                self._record(
                    f"Blocked call '{'.'.join(chain)}' via restricted alias '{chain[0]}'."
                )
            if func.attr in BLOCKED_ATTRIBUTE_NAMES:
                self._record(f"Blocked attribute call '.{func.attr}()'.")
            if len(chain) >= 2 and chain[0] in {"builtins", "__builtins__", "os", "sys", "subprocess"}:
                self._record(f"Blocked call '{'.'.join(chain)}()'.")

        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        attr = node.attr
        if attr in BLOCKED_ATTRIBUTE_NAMES:
            self._record(f"Blocked access to restricted attribute '{attr}'.")
        elif (
            not self.config.allow_dunder_attributes
            and attr.startswith("__")
            and attr.endswith("__")
        ):
            self._record(f"Blocked dunder attribute access '{attr}'.")

        chain = _attribute_chain_parts(node)
        if chain and chain[0] in self.aliased_blocked_names:
            self._record(
                f"Blocked attribute chain '{'.'.join(chain)}' on restricted alias '{chain[0]}'."
            )

        self.generic_visit(node)


def inspect_sandbox_code_policy(
    code: str,
    *,
    mode: SandboxMode = "snippet",
    config: PolicyConfig | None = None,
) -> tuple[bool, list[str], bool]:
    """Inspect Python source statically against restricted-subprocess policy.

    Returns:
        (allowed, violations, external_models_used)
    """
    effective_config = config or PolicyConfig(mode=mode)
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        line = exc.lineno if exc.lineno is not None else "?"
        return False, [f"SyntaxError at line {line}: {exc.msg}"], False

    visitor = _SandboxPolicyVisitor(effective_config)
    visitor.visit(tree)
    violations = visitor.violations
    return len(violations) == 0, violations, visitor.external_models_used
