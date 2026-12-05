"""Deterministically generate and functionally validate missing-return coding data."""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import random
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from jsonschema import Draft202012Validator

from apps.core.native.sft import encode_sft_pair
from apps.core.native.tokenizer import ZyrquenTokenizer
from python_core.tool_center.sandbox import run_workspace_unittest

SCHEMA_ID = "zyrquen.coding_learnability.record.v1"
MAX_SEQUENCE_TOKENS = 256
SANDBOX_TIMEOUT_SECONDS = 2.0
SANDBOX_MEMORY_MB = 128
EXPECTED_COUNTS = {"train": 1000, "val": 50, "unseen": 100}

RECORD_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": SCHEMA_ID,
    "type": "object",
    "required": [
        "task_id", "task_family", "category", "template_family", "split",
        "instruction", "buggy_code", "fixed_code", "test_code", "support_files",
        "structure_sha256", "token_length",
    ],
    "properties": {
        "task_id": {"type": "string", "minLength": 1},
        "task_family": {"const": "missing_return"},
        "category": {"type": "string", "minLength": 1},
        "template_family": {"type": "string", "minLength": 1},
        "split": {"enum": ["train", "val", "unseen"]},
        "instruction": {"type": "string", "minLength": 1},
        "buggy_code": {"type": "string", "minLength": 1},
        "fixed_code": {"type": "string", "minLength": 1},
        "test_code": {"type": "string", "minLength": 1},
        "support_files": {
            "type": "object",
            "propertyNames": {"pattern": "^(?!/)(?!.*(?:^|/)\\.\\.(?:/|$)).+\\.py$"},
            "additionalProperties": {"type": "string"},
        },
        "structure_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "token_length": {"type": "integer", "minimum": 1, "maximum": MAX_SEQUENCE_TOKENS},
    },
    "additionalProperties": False,
}


@dataclass(frozen=True)
class FamilyPlan:
    name: str
    category: str
    split: str
    count: int


FAMILY_PLAN = (
    FamilyPlan("arithmetic_train_v2", "arithmetic", "train", 400),
    FamilyPlan("string_train_v2", "string", "train", 150),
    FamilyPlan("list_train_v2", "list", "train", 150),
    FamilyPlan("conditional_train_v2", "conditional", "train", 100),
    FamilyPlan("dictionary_train_v2", "dictionary", "train", 100),
    FamilyPlan("nested_train_v2", "nested_logic", "train", 100),
    FamilyPlan("arithmetic_val_v2", "arithmetic", "val", 10),
    FamilyPlan("string_val_v2", "string", "val", 8),
    FamilyPlan("list_val_v2", "list", "val", 8),
    FamilyPlan("conditional_val_v2", "conditional", "val", 8),
    FamilyPlan("dictionary_val_v2", "dictionary", "val", 8),
    FamilyPlan("nested_val_v2", "nested_logic", "val", 8),
    FamilyPlan("arithmetic_unseen_v2", "arithmetic", "unseen", 20),
    FamilyPlan("string_unseen_v2", "string", "unseen", 16),
    FamilyPlan("list_unseen_v2", "list", "unseen", 16),
    FamilyPlan("conditional_unseen_v2", "conditional", "unseen", 16),
    FamilyPlan("dictionary_unseen_v2", "dictionary", "unseen", 16),
    FamilyPlan("nested_unseen_v2", "nested_logic", "unseen", 16),
)

FAMILY_TO_SPLIT = {plan.name: plan.split for plan in FAMILY_PLAN}


class StructureNormalizer(ast.NodeTransformer):
    """Erase identifiers and literal values while preserving AST logic and operators."""

    _BUILTINS = {"abs", "len", "max", "min", "sorted", "sum"}

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = "FUNCTION"
        return self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id not in self._BUILTINS:
            node.id = "VARIABLE"
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = "ARGUMENT"
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        node.value = f"<constant:{type(node.value).__name__}>"
        return node


def _n(name: str) -> ast.Name:
    return ast.Name(id=name, ctx=ast.Load())


def _c(value: Any) -> ast.Constant:
    return ast.Constant(value=value)


def _binop(left: ast.expr, op: ast.operator, right: ast.expr) -> ast.BinOp:
    return ast.BinOp(left=left, op=op, right=right)


def _compare(left: ast.expr, op: ast.cmpop, right: ast.expr) -> ast.Compare:
    return ast.Compare(left=left, ops=[op], comparators=[right])


def _arithmetic_tree(rng: random.Random, names: list[str]) -> ast.expr:
    if len(names) == 1:
        return _n(names[0])
    split_at = rng.randrange(1, len(names))
    left = _arithmetic_tree(rng, names[:split_at])
    right = _arithmetic_tree(rng, names[split_at:])
    op = rng.choice((ast.Add(), ast.Sub(), ast.Mult()))
    return _binop(left, op, right)


def _predicate(rng: random.Random, depth: int) -> ast.expr:
    if depth <= 0 or rng.random() < 0.3:
        if rng.random() < 0.35:
            divisor = rng.choice((2, 3, 5))
            comparator = rng.choice((ast.Eq(), ast.NotEq()))
            return _compare(_binop(_n("x"), ast.Mod(), _c(divisor)), comparator, _c(0))
        comparator = rng.choice((ast.Gt(), ast.GtE(), ast.Lt(), ast.LtE(), ast.Eq(), ast.NotEq()))
        return _compare(_n("x"), comparator, _n("limit"))
    choice = rng.randrange(3)
    if choice == 0:
        return ast.UnaryOp(op=ast.Not(), operand=_predicate(rng, depth - 1))
    op = ast.And() if choice == 1 else ast.Or()
    return ast.BoolOp(op=op, values=[_predicate(rng, depth - 1), _predicate(rng, depth - 1)])


def _small_int_expr(rng: random.Random, names: tuple[str, ...]) -> ast.expr:
    name = _n(rng.choice(names))
    choice = rng.randrange(4)
    if choice == 0:
        return name
    if choice == 1:
        return ast.UnaryOp(op=ast.USub(), operand=name)
    op = rng.choice((ast.Add(), ast.Sub(), ast.Mult()))
    return _binop(name, op, _c(rng.choice((1, 2, 3, 4))))


def _build_family_expression(
    plan: FamilyPlan, rng: random.Random
) -> tuple[ast.expr, list[str], list[tuple[Any, ...]]]:
    if plan.category == "arithmetic":
        count = rng.choice((5, 6))
        names = list("abcdef"[:count])
        expr = _arithmetic_tree(rng, names)
        cases = [
            tuple(range(2, 2 + count)),
            tuple([-2, 3, -4, 5, 6, 7][:count]),
            tuple([0, 1, 2, 3, 4, 5][:count]),
        ]
        return expr, names, cases

    if plan.category == "string":
        operations = []
        for _ in range(rng.randint(2, 5)):
            method = rng.choice(("lower", "upper", "strip", "replace"))
            if method == "replace":
                operations.append((method, rng.choice(("a", "A", " ")), rng.choice(("x", "z", "_"))))
            else:
                operations.append((method,))
        expr: ast.expr = _n("s")
        for operation in operations:
            method = operation[0]
            args = [_c(value) for value in operation[1:]]
            expr = ast.Call(func=ast.Attribute(value=expr, attr=method, ctx=ast.Load()), args=args, keywords=[])
        return expr, ["s"], [(" AbA ",), ("A sample",), ("  xy  ",)]

    if plan.category == "list":
        transform = rng.randrange(5)
        if transform == 0:
            element: ast.expr = _n("x")
        elif transform == 1:
            element = ast.UnaryOp(op=ast.USub(), operand=_n("x"))
        else:
            op = (ast.Add(), ast.Sub(), ast.Mult())[transform - 2]
            element = _binop(_n("x"), op, _c(rng.choice((1, 2, 3))))
        generator = ast.comprehension(
            target=ast.Name(id="x", ctx=ast.Store()),
            iter=_n("xs"),
            ifs=[_predicate(rng, rng.randint(1, 3))],
            is_async=0,
        )
        expr = ast.ListComp(elt=element, generators=[generator])
        return expr, ["xs", "limit"], [([1, 2, 3, 4], 2), ([], 1), ([-2, 0, 3, 7], 0)]

    if plan.category == "dictionary":
        mode = rng.randrange(4)
        default = _c(rng.choice((0, 1, 2, 4)))
        base = ast.Call(
            func=ast.Attribute(value=_n("mapping"), attr="get", ctx=ast.Load()),
            args=[_n("key"), default],
            keywords=[],
        )
        if mode == 0:
            expr = base
            for _ in range(rng.randint(1, 4)):
                expr = _binop(expr, rng.choice((ast.Add(), ast.Sub(), ast.Mult())), _c(rng.choice((1, 2, 3))))
        elif mode == 1:
            second = ast.Call(
                func=ast.Attribute(value=_n("mapping"), attr="get", ctx=ast.Load()),
                args=[_n("key2"), _c(rng.choice((0, 1, 5)))],
                keywords=[],
            )
            expr = _binop(base, rng.choice((ast.Add(), ast.Sub(), ast.Mult())), second)
            for _ in range(rng.randint(0, 2)):
                expr = _binop(expr, rng.choice((ast.Add(), ast.Sub(), ast.Mult())), _c(rng.choice((1, 2, 3))))
            return expr, ["mapping", "key", "key2"], [({"a": 4, "b": 7}, "a", "b"), ({"a": -2}, "missing", "a"), ({}, "b", "a")]
        elif mode == 2:
            test = ast.Compare(left=_n("key"), ops=[ast.In()], comparators=[_n("mapping")])
            expr = ast.IfExp(test=test, body=base, orelse=_binop(base, rng.choice((ast.Add(), ast.Sub())), _c(rng.choice((1, 2, 3, 10)))))
        else:
            expr = _binop(base, rng.choice((ast.Add(), ast.Sub(), ast.Mult())), ast.Call(func=_n("len"), args=[_n("mapping")], keywords=[]))
            for _ in range(rng.randint(0, 2)):
                expr = _binop(expr, rng.choice((ast.Add(), ast.Sub())), _c(rng.choice((1, 2, 3))))
        cases = [({"a": 4, "b": 7}, "a"), ({"a": -2}, "missing"), ({}, "b")]
        return expr, ["mapping", "key"], cases

    if plan.category == "conditional":
        op = rng.choice((ast.Gt(), ast.GtE(), ast.Lt(), ast.LtE(), ast.Eq(), ast.NotEq()))
        test = _compare(_n("a"), op, _n("b"))
        expr = ast.IfExp(
            test=test,
            body=_small_int_expr(rng, ("a", "b", "c")),
            orelse=_small_int_expr(rng, ("a", "b", "c")),
        )
        return expr, ["a", "b", "c"], [(1, 2, 3), (5, 2, -1), (0, 0, 4)]

    if plan.category == "nested_logic":
        depth = 2
        expr: ast.expr = _small_int_expr(rng, ("a", "b", "c"))
        for _ in range(depth):
            left = _compare(_n(rng.choice(("a", "b", "c"))), rng.choice((ast.Gt(), ast.Lt(), ast.Eq())), _n(rng.choice(("a", "b", "c"))))
            right = _compare(_n(rng.choice(("a", "b", "c"))), rng.choice((ast.GtE(), ast.LtE(), ast.NotEq())), _n(rng.choice(("a", "b", "c"))))
            test = ast.BoolOp(op=rng.choice((ast.And(), ast.Or())), values=[left, right])
            expr = ast.IfExp(
                test=test,
                body=expr,
                orelse=_small_int_expr(rng, ("a", "b", "c")),
            )
        return expr, ["a", "b", "c"], [(1, 2, 3), (5, -2, 1), (0, 0, 0)]

    raise ValueError(f"unknown category: {plan.category}")


def _eval_expr(node: ast.expr, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.BinOp):
        left, right = _eval_expr(node.left, env), _eval_expr(node.right, env)
        operations: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
            ast.Add: lambda a, b: a + b,
            ast.Sub: lambda a, b: a - b,
            ast.Mult: lambda a, b: a * b,
            ast.Mod: lambda a, b: a % b,
        }
        return operations[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp):
        value = _eval_expr(node.operand, env)
        if isinstance(node.op, ast.USub):
            return -value
        if isinstance(node.op, ast.Not):
            return not value
        raise ValueError(f"unsupported unary operator: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_expr(node.left, env)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_expr(comparator, env)
            compare: dict[type[ast.cmpop], Callable[[Any, Any], bool]] = {
                ast.Eq: lambda a, b: a == b,
                ast.NotEq: lambda a, b: a != b,
                ast.Gt: lambda a, b: a > b,
                ast.GtE: lambda a, b: a >= b,
                ast.Lt: lambda a, b: a < b,
                ast.LtE: lambda a, b: a <= b,
            }
            if not compare[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BoolOp):
        values = [_eval_expr(value, env) for value in node.values]
        return all(values) if isinstance(node.op, ast.And) else any(values)
    if isinstance(node, ast.IfExp):
        branch = node.body if _eval_expr(node.test, env) else node.orelse
        return _eval_expr(branch, env)
    if isinstance(node, ast.Call):
        args = [_eval_expr(arg, env) for arg in node.args]
        if isinstance(node.func, ast.Name):
            functions: dict[str, Callable[..., Any]] = {
                "abs": abs, "len": len, "max": max, "min": min,
                "sorted": sorted, "sum": sum,
            }
            return functions[node.func.id](*args)
        if isinstance(node.func, ast.Attribute):
            owner = _eval_expr(node.func.value, env)
            methods = {"lower", "upper", "strip", "replace", "get"}
            if node.func.attr not in methods:
                raise ValueError(f"unsupported method: {node.func.attr}")
            return getattr(owner, node.func.attr)(*args)
    if isinstance(node, ast.ListComp) and len(node.generators) == 1:
        generator = node.generators[0]
        if not isinstance(generator.target, ast.Name):
            raise ValueError("unsupported list comprehension target")
        output = []
        for value in _eval_expr(generator.iter, env):
            nested_env = {**env, generator.target.id: value}
            if all(_eval_expr(condition, nested_env) for condition in generator.ifs):
                output.append(_eval_expr(node.elt, nested_env))
        return output
    raise ValueError(f"unsupported expression node: {type(node).__name__}")


def _function_ast(args: list[str], expression: ast.expr) -> ast.FunctionDef:
    return ast.FunctionDef(
        name="f",
        args=ast.arguments(
            posonlyargs=[],
            args=[ast.arg(arg=name) for name in args],
            vararg=None,
            kwonlyargs=[],
            kw_defaults=[],
            kwarg=None,
            defaults=[],
        ),
        body=[
            ast.Assign(targets=[ast.Name(id="r", ctx=ast.Store())], value=expression),
            ast.Return(value=ast.Name(id="r", ctx=ast.Load())),
        ],
        decorator_list=[],
    )


def _literal_call(args: tuple[Any, ...]) -> str:
    return f"f({', '.join(repr(value) for value in args)})"


def _test_code(cases: list[tuple[tuple[Any, ...], Any]]) -> str:
    assertions = [f"    assert {_literal_call(args)} == {expected!r}" for args, expected in cases]
    return "from solution import f\n\ndef test_reference_cases():\n" + "\n".join(assertions) + "\n"


def _structure_digest(fixed_code: str) -> str:
    tree = ast.parse(fixed_code, mode="exec")
    normalized = StructureNormalizer().visit(tree)
    ast.fix_missing_locations(normalized)
    signature = ast.dump(normalized, annotate_fields=True, include_attributes=False)
    return hashlib.sha256(signature.encode("utf-8")).hexdigest()


def _candidate(plan: FamilyPlan, rng: random.Random, candidate_id: str, tokenizer: ZyrquenTokenizer) -> dict[str, Any]:
    expression, arg_names, argument_cases = _build_family_expression(plan, rng)
    fixed_tree = ast.Module(body=[_function_ast(arg_names, expression)], type_ignores=[])
    ast.fix_missing_locations(fixed_tree)
    buggy_tree = copy.deepcopy(fixed_tree)
    function = buggy_tree.body[0]
    returned = function.body[-1]
    if not isinstance(returned, ast.Return) or returned.value is None:
        raise ValueError("generator did not produce the expected final return")
    function.body[-1] = ast.Expr(value=copy.deepcopy(returned.value))
    ast.fix_missing_locations(buggy_tree)

    fixed_code = ast.unparse(fixed_tree).strip() + "\n"
    buggy_code = ast.unparse(buggy_tree).strip() + "\n"
    instruction = "Add the missing return:\n" + buggy_code
    expression_for_oracle = fixed_tree.body[0].body[0].value
    cases = []
    for args in argument_cases:
        environment = dict(zip(arg_names, args))
        expected = _eval_expr(expression_for_oracle, environment)
        if expected is None:
            raise ValueError("reference oracle produced None")
        cases.append((args, expected))

    pair_x, _ = encode_sft_pair(
        tokenizer,
        instruction,
        fixed_code,
        max_seq_len=MAX_SEQUENCE_TOKENS,
    )
    record = {
        "task_id": candidate_id,
        "task_family": "missing_return",
        "category": plan.category,
        "template_family": plan.name,
        "split": plan.split,
        "instruction": instruction,
        "buggy_code": buggy_code,
        "fixed_code": fixed_code,
        "test_code": _test_code(cases),
        "support_files": {},
        "structure_sha256": _structure_digest(fixed_code),
        "token_length": len(pair_x),
    }
    return record


class _TestImportRewriter(ast.NodeTransformer):
    def __init__(self, module_name: str):
        self.module_name = module_name

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST:
        if node.module == "solution":
            node.module = self.module_name
        return node

    def visit_Import(self, node: ast.Import) -> ast.AST:
        for alias in node.names:
            if alias.name == "solution":
                alias.name = self.module_name
                alias.asname = "solution"
        return node


def _test_function_names(source: str) -> list[str]:
    tree = ast.parse(source, mode="exec")
    return [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]


def _test_module(source: str, module_name: str, expected_to_fail: bool) -> str:
    tree = _TestImportRewriter(module_name).visit(ast.parse(source, mode="exec"))
    ast.fix_missing_locations(tree)
    test_names = _test_function_names(source)
    if not test_names:
        raise ValueError("generated test_code has no test_* function")
    wrapper_methods = []
    for index, name in enumerate(test_names):
        if expected_to_fail:
            body = f"        with self.assertRaises(AssertionError):\n            {name}()"
        else:
            body = f"        {name}()"
        wrapper_methods.append(f"    def test_contract_{index}(self):\n{body}")
    return (
        "import unittest\n"
        + ast.unparse(tree)
        + "\n\nclass GeneratedContract(unittest.TestCase):\n"
        + "\n".join(wrapper_methods)
        + "\n"
    )


def _run_buggy_fixed_contract(record: dict[str, Any]) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="zyrquen_missing_return_") as temporary:
        workspace = Path(temporary)
        (workspace / "solution.py").write_text(record["fixed_code"], encoding="utf-8")
        (workspace / "buggy_solution.py").write_text(record["buggy_code"], encoding="utf-8")
        (workspace / "test_fixed.py").write_text(
            _test_module(record["test_code"], "solution", expected_to_fail=False), encoding="utf-8"
        )
        (workspace / "test_buggy.py").write_text(
            _test_module(record["test_code"], "buggy_solution", expected_to_fail=True), encoding="utf-8"
        )
        for name, contents in record["support_files"].items():
            destination = (workspace / name).resolve()
            if not destination.is_relative_to(workspace.resolve()) or destination.suffix != ".py":
                return False, f"invalid support file path: {name}"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contents, encoding="utf-8")
        result = run_workspace_unittest(
            workspace,
            pattern="test_*.py",
            timeout_s=SANDBOX_TIMEOUT_SECONDS,
            max_memory_mb=SANDBOX_MEMORY_MB,
            max_output_chars=3_000,
        )
    valid = (
        result.get("sandbox_isolated") is True
        and result.get("ok") is True
        and int(result.get("tests_run") or 0) >= 2
    )
    detail = ""
    if not valid:
        detail = str(result.get("stderr") or result.get("stdout") or result.get("status") or "sandbox failed")
    return valid, detail[:1_000]


def _validate_record(record: dict[str, Any], schema_validator: Draft202012Validator) -> list[str]:
    errors = [f"json_schema:{error.message}" for error in schema_validator.iter_errors(record)]
    sources = [record["buggy_code"], record["fixed_code"], record["test_code"], *record["support_files"].values()]
    try:
        for source in sources:
            tree = ast.parse(source, mode="exec")
            compile(tree, "<generated-coding-record>", "exec")
        fixed = ast.parse(record["fixed_code"], mode="exec").body[0]
        buggy = ast.parse(record["buggy_code"], mode="exec").body[0]
        if not isinstance(fixed, ast.FunctionDef) or not isinstance(fixed.body[-1], ast.Return):
            errors.append("ast:fixed_code_missing_final_return")
        if not isinstance(buggy, ast.FunctionDef) or not isinstance(buggy.body[-1], ast.Expr):
            errors.append("ast:buggy_code_not_missing_final_return")
        if isinstance(buggy, ast.FunctionDef) and any(isinstance(node, ast.Return) for node in ast.walk(buggy)):
            errors.append("ast:buggy_code_contains_return")
    except (SyntaxError, TypeError, ValueError) as exc:
        errors.append(f"ast_or_compile:{type(exc).__name__}:{exc}")
    if record["token_length"] > MAX_SEQUENCE_TOKENS:
        errors.append("token_length_exceeds_256")
    return errors


def _canonical_jsonl(rows: list[dict[str, Any]]) -> bytes:
    return "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for row in rows
    ).encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _audit_leakage(splits: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    structures: dict[str, str] = {}
    exact_records: set[str] = set()
    prompts = {split: set() for split in EXPECTED_COUNTS}
    duplicate_structures: list[dict[str, str]] = []
    duplicate_records: list[str] = []
    wrong_family_assignments: list[dict[str, str]] = []
    for split, rows in splits.items():
        for row in rows:
            digest = row["structure_sha256"]
            previous_split = structures.get(digest)
            if previous_split is not None:
                duplicate_structures.append({"structure_sha256": digest, "first_split": previous_split, "duplicate_split": split})
            else:
                structures[digest] = split
            exact_key = _sha256(
                json.dumps(
                    [row["instruction"], row["buggy_code"], row["fixed_code"], row["test_code"], row["support_files"]],
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode("utf-8")
            )
            if exact_key in exact_records:
                duplicate_records.append(exact_key)
            exact_records.add(exact_key)
            prompts[split].add(row["instruction"])
            if FAMILY_TO_SPLIT.get(row["template_family"]) != split:
                wrong_family_assignments.append({"task_id": row["task_id"], "split": split, "template_family": row["template_family"]})
    prompt_overlaps = {
        f"{left}/{right}": len(prompts[left] & prompts[right])
        for left, right in (("train", "val"), ("train", "unseen"), ("val", "unseen"))
    }
    return {
        "status": "PASS" if not duplicate_structures and not duplicate_records and not any(prompt_overlaps.values()) and not wrong_family_assignments else "FAIL",
        "structural_duplicate_count": len(duplicate_structures),
        "exact_duplicate_count": len(duplicate_records),
        "prompt_overlap_counts": prompt_overlaps,
        "wrong_family_assignment_count": len(wrong_family_assignments),
        "template_families_by_split": {
            split: sorted({row["template_family"] for row in rows}) for split, rows in splits.items()
        },
    }


def _generate_records(seed: int, max_attempt_multiplier: int) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], dict[str, Any]]:
    Draft202012Validator.check_schema(RECORD_SCHEMA)
    validator = Draft202012Validator(RECORD_SCHEMA)
    tokenizer = ZyrquenTokenizer()
    accepted = {split: [] for split in EXPECTED_COUNTS}
    rejected: list[dict[str, Any]] = []
    seen_structures: set[str] = set()
    reference_checked = {
        split: {"buggy_expected_fail": 0, "fixed_expected_pass": 0}
        for split in EXPECTED_COUNTS
    }
    generation_stats: dict[str, Any] = {}

    for family_index, plan in enumerate(FAMILY_PLAN):
        rng = random.Random(seed + (family_index + 1) * 100_003)
        attempts = 0
        accepted_for_family = 0
        rejected_start = len(rejected)
        while accepted_for_family < plan.count and attempts < plan.count * max_attempt_multiplier:
            attempts += 1
            candidate_id = f"{plan.name}_candidate_{attempts:05d}"
            try:
                record = _candidate(plan, rng, candidate_id, tokenizer)
                errors = _validate_record(record, validator)
                if errors:
                    rejected.append({"candidate_id": candidate_id, "split": plan.split, "template_family": plan.name, "reasons": errors, "record": record})
                    continue
                if record["structure_sha256"] in seen_structures:
                    rejected.append({"candidate_id": candidate_id, "split": plan.split, "template_family": plan.name, "reasons": ["structural_duplicate"], "record": record})
                    continue

                valid, detail = _run_buggy_fixed_contract(record)
                if not valid:
                    rejected.append({"candidate_id": candidate_id, "split": plan.split, "template_family": plan.name, "reasons": ["buggy_fixed_functional_contract_failed"], "detail": detail, "record": record})
                    continue

                record["task_id"] = f"{plan.split}_{len(accepted[plan.split]) + 1:04d}"
                seen_structures.add(record["structure_sha256"])
                accepted[plan.split].append(record)
                accepted_for_family += 1
                reference_checked[plan.split]["buggy_expected_fail"] += 1
                reference_checked[plan.split]["fixed_expected_pass"] += 1
            except Exception as exc:
                detail = str(exc)
                reason = (
                    "token_length_exceeds_256"
                    if "exceeds max_seq_len" in detail
                    else f"generation_or_validation_error:{type(exc).__name__}"
                )
                rejected.append({
                    "candidate_id": candidate_id,
                    "split": plan.split,
                    "template_family": plan.name,
                    "reasons": [reason],
                    "detail": detail[:1_000],
                })
        generation_stats[plan.name] = {
            "split": plan.split,
            "target": plan.count,
            "accepted": accepted_for_family,
            "attempts": attempts,
            "rejected": len(rejected) - rejected_start,
        }

    return accepted, rejected, {
        "families": generation_stats,
        "reference_checks": reference_checked,
    }


def generate_dataset(output_dir: Path, seed: int = 20261202, max_attempt_multiplier: int = 50) -> dict[str, Any]:
    output_dir = output_dir.absolute()
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(f"refusing to overwrite existing output: {output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)

    splits, rejected, stats = _generate_records(seed, max_attempt_multiplier)
    leakage_audit = _audit_leakage(splits)
    counts = {split: len(rows) for split, rows in splits.items()}
    exact_counts = counts == EXPECTED_COUNTS
    split_validation = {
        split: {
            "records": counts[split],
            **stats["reference_checks"][split],
            "status": (
                "PASS"
                if stats["reference_checks"][split]["buggy_expected_fail"] == counts[split]
                and stats["reference_checks"][split]["fixed_expected_pass"] == counts[split]
                else "FAIL"
            ),
        }
        for split in EXPECTED_COUNTS
    }
    validation_complete = all(item["status"] == "PASS" for item in split_validation.values())
    token_limit_ok = all(row["token_length"] <= MAX_SEQUENCE_TOKENS for rows in splits.values() for row in rows)
    missing_support = sum(
        1 for rows in splits.values() for row in rows
        if not isinstance(row.get("support_files"), dict)
        or (row.get("category") == "multi_file" and not row["support_files"])
    )
    acceptance = {
        "counts": "PASS" if exact_counts else "FAIL",
        "buggy_fail_fixed_pass": "PASS" if validation_complete and exact_counts else "FAIL",
        "leakage": leakage_audit["status"],
        "duplicates": "PASS" if not leakage_audit["structural_duplicate_count"] and not leakage_audit["exact_duplicate_count"] else "FAIL",
        "missing_support_files": "PASS" if missing_support == 0 else "FAIL",
        "token_limit": "PASS" if token_limit_ok else "FAIL",
    }
    acceptance_status = "PASS" if all(value == "PASS" for value in acceptance.values()) else "BLOCKED"

    payloads = {
        f"{split}.jsonl": _canonical_jsonl(splits[split])
        for split in EXPECTED_COUNTS
    }
    payloads["rejected_examples.jsonl"] = _canonical_jsonl(rejected)
    family_counts = {
        split: dict(sorted(Counter(row["template_family"] for row in rows).items()))
        for split, rows in splits.items()
    }
    report: dict[str, Any] = {
        "schema": "zyrquen.coding_learnability.generation_report.v1",
        "status": acceptance_status,
        "seed": seed,
        "task_family": "missing_return",
        "targets": EXPECTED_COUNTS,
        "actual_counts": counts,
        "family_counts": family_counts,
        "generation": stats,
        "reference_validation_by_split": split_validation,
        "acceptance": acceptance,
        "leakage_audit": leakage_audit,
        "rejected_count": len(rejected),
        "rejection_reasons": dict(sorted(Counter(reason for item in rejected for reason in item["reasons"]).items())),
        "max_sequence_tokens": MAX_SEQUENCE_TOKENS,
        "tokenizer": "ZyrquenTokenizer byte-level base vocabulary (no trained merges)",
        "sandbox": {
            "runtime": "python_core.tool_center.sandbox.run_workspace_unittest",
            "timeout_seconds": SANDBOX_TIMEOUT_SECONDS,
            "memory_limit_mb": SANDBOX_MEMORY_MB,
            "buggy_expected": "assertion failure",
            "fixed_expected": "all reference assertions pass",
        },
        "training_performed": False,
        "optimizer_called": False,
        "checkpoint_access": "NONE",
    }

    with tempfile.TemporaryDirectory(prefix=f".{output_dir.name}.stage-", dir=output_dir.parent) as stage_name:
        stage = Path(stage_name)
        for name, data in payloads.items():
            (stage / name).write_bytes(data)
        (stage / "generation_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        file_entries = {}
        for name in ("train.jsonl", "val.jsonl", "unseen.jsonl", "generation_report.json", "rejected_examples.jsonl"):
            data = (stage / name).read_bytes()
            file_entries[name] = {"sha256": _sha256(data), "size_bytes": len(data)}
            if name.endswith(".jsonl") and name != "rejected_examples.jsonl":
                file_entries[name]["records"] = counts[name.removesuffix(".jsonl")]
        manifest = {
            "schema": "zyrquen.coding_learnability.manifest.v1",
            "dataset_version": "coding-learnability-missing-return-v1",
            "record_schema": SCHEMA_ID,
            "seed": seed,
            "task_family": "missing_return",
            "expected_counts": EXPECTED_COUNTS,
            "actual_counts": counts,
            "family_counts": family_counts,
            "template_families_by_split": leakage_audit["template_families_by_split"],
            "leakage_audit": leakage_audit,
            "acceptance": acceptance,
            "reference_validation_by_split": split_validation,
            "status": acceptance_status,
            "dataset_integrity": "PENDING_FINAL_HASH_CHECK",
            "files": file_entries,
            "manifest_self_hash_note": "SHA-256 of manifest.json is reported by the generator; it is excluded from its own file map to avoid recursive hashing.",
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        integrity_ok = all(
            _sha256((stage / name).read_bytes()) == entry["sha256"]
            and (stage / name).stat().st_size == entry["size_bytes"]
            for name, entry in file_entries.items()
        )
        manifest["dataset_integrity"] = "PASS" if integrity_ok else "FAIL"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if output_dir.exists():
            raise FileExistsError(f"refusing to overwrite output created concurrently: {output_dir}")
        stage.rename(output_dir)

    output_hashes = {
        path.name: _sha256(path.read_bytes())
        for path in sorted(output_dir.iterdir())
        if path.is_file()
    }
    report["output_dir"] = str(output_dir)
    report["output_sha256"] = output_hashes
    report["manifest_status"] = "PASS" if integrity_ok else "FAIL"
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/coding_learnability_missing_return_v1_20261202"),
    )
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--max-attempt-multiplier", type=int, default=50)
    args = parser.parse_args()
    try:
        result = generate_dataset(args.output_dir, args.seed, args.max_attempt_multiplier)
    except Exception as exc:
        result = {
            "status": "ERROR",
            "error": f"{type(exc).__name__}: {exc}",
            "output_dir": str(args.output_dir),
            "training_performed": False,
            "optimizer_called": False,
            "checkpoint_access": "NONE",
        }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("status") == "PASS" and result.get("manifest_status") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())