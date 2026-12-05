import random

from jsonschema import Draft202012Validator

from tools.generate_coding_learnability_dataset import (
    FAMILY_PLAN,
    RECORD_SCHEMA,
    ZyrquenTokenizer,
    _candidate,
    _run_buggy_fixed_contract,
    _validate_record,
)


def test_each_disjoint_template_family_builds_and_passes_real_reference_contracts():
    Draft202012Validator.check_schema(RECORD_SCHEMA)
    validator = Draft202012Validator(RECORD_SCHEMA)
    tokenizer = ZyrquenTokenizer()

    for family_index, plan in enumerate(FAMILY_PLAN):
        candidate = _candidate(
            plan,
            random.Random(90_000 + family_index),
            f"smoke_{family_index}",
            tokenizer,
        )
        assert _validate_record(candidate, validator) == []
        passed, detail = _run_buggy_fixed_contract(candidate)
        assert passed, f"{plan.name}: {detail}"
        assert candidate["token_length"] <= 256


def test_template_families_are_assigned_to_only_one_split():
    assert len({plan.name for plan in FAMILY_PLAN}) == len(FAMILY_PLAN)
    assert len({plan.name: plan.split for plan in FAMILY_PLAN}) == len(FAMILY_PLAN)