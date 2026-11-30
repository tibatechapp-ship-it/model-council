from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads(
    (ROOT / "schemas" / "sealed-task-pack.schema.json").read_text(encoding="utf-8")
)


def valid_task(split: str = "public_dev") -> dict:
    sealed = split == "sealed_test"
    private = split == "private_validation"
    return {
        "task_id": "mc-math-0001",
        "domain": "mathematics",
        "task_version": "1.0.0",
        "prompt": "Compute the exact value of 2 + 2.",
        "expected_artifact": {"answer": "4"},
        "oracle": {
            "kind": "exact_reference",
            "review_status": "human_verified",
            "description": "Independently checked exact arithmetic reference.",
            "evidence_ref": None,
        },
        "grading_method": {"type": "exact_match", "grader_ref": None, "parameters": {}},
        "difficulty": "introductory",
        "source_provenance": {
            "kind": "original",
            "description": "Independently authored controlled task.",
            "source_uri": None,
            "permission_reference": None,
        },
        "created_at": "2026-11-30T00:00:00Z",
        "sealed_at": "2026-11-30T00:00:00Z" if sealed else None,
        "split": split,
        "leakage_policy": {
            "classification": (
                "sealed" if sealed else "confidential" if private else "public"
            ),
            "allowed_roles": ["evaluation_operator"],
            "must_not_enter_public_repo": sealed or private,
            "access_log_required": sealed or private,
            "rotation_on_leak": sealed,
        },
    }


def test_schema_is_valid_json_schema_2020_12():
    Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize("split", ["public_dev", "private_validation", "sealed_test"])
def test_valid_task_pack_splits(split: str):
    pack = {
        "pack_id": "mc-math-core",
        "pack_version": "1.0.0",
        "created_at": "2026-11-30T00:00:00Z",
        "split": split,
        "tasks": [valid_task(split)],
    }
    validator = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
    errors = list(validator.iter_errors(pack))
    assert errors == []


def test_sealed_task_cannot_be_declared_public_or_unlogged():
    task = valid_task("sealed_test")
    task["leakage_policy"]["must_not_enter_public_repo"] = False
    pack = {
        "pack_id": "mc-math-core",
        "pack_version": "1.0.0",
        "created_at": "2026-11-30T00:00:00Z",
        "split": "sealed_test",
        "tasks": [task],
    }
    errors = list(Draft202012Validator(SCHEMA).iter_errors(pack))
    assert errors


def test_task_split_must_match_pack_split():
    pack = {
        "pack_id": "mc-math-core",
        "pack_version": "1.0.0",
        "created_at": "2026-11-30T00:00:00Z",
        "split": "sealed_test",
        "tasks": [valid_task("public_dev")],
    }
    # The task split must agree with the pack-level split.
    assert list(Draft202012Validator(SCHEMA).iter_errors(pack))



def test_public_task_must_use_public_leakage_policy():
    task = valid_task("public_dev")
    task["leakage_policy"]["classification"] = "confidential"
    pack = {
        "pack_id": "mc-math-core",
        "pack_version": "1.0.0",
        "created_at": "2026-11-30T00:00:00Z",
        "split": "public_dev",
        "tasks": [task],
    }
    assert list(Draft202012Validator(SCHEMA).iter_errors(pack))
