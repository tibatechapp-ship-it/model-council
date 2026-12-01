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
        "author_id": "author-opaque-1",
        "domain": "mathematics",
        "task_version": "1.0.0",
        "prompt": "Compute the exact value of 2 + 2.",
        "expected_artifact": {"answer": "4"},
        "oracle": {
            "kind": "exact_reference",
            "review_status": "human_verified",
            "description": "Independently checked exact arithmetic reference.",
            "evidence_ref": None,
            "reviewer_ids": ["reviewer-opaque-2"],
            "reviewed_at": "2026-11-30T00:10:00Z",
            "review_method": "exact_recomputation",
            "review_evidence_digest": "sha256:" + "c" * 64,
            "review_evidence_ref": "review-artifact://rev-00000001",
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


# Blinded run-record schema tests.
RUN_SCHEMA = json.loads(
    (ROOT / "schemas" / "evaluation-run.schema.json").read_text(encoding="utf-8")
)


def valid_run() -> dict:
    digest = "sha256:" + "a" * 64
    return {
        "schema_version": 1,
        "run_id": "run-2026-0001",
        "pair_id": "pair-2026-0001",
        "task_id": "mc-math-0001",
        "task_version": "1.0.0",
        "pack_id": "mc-math-core",
        "pack_version": "1.0.0",
        "started_at": "2026-11-30T00:00:00Z",
        "finished_at": "2026-11-30T00:00:03Z",
        "system": {"blind_label": "A", "system_fingerprint": digest},
        "harness": {
            "harness_id": "mc-runner",
            "harness_version": "0.1.0",
            "harness_commit": "a" * 40,
            "runner_version": "0.1.0",
            "grader_id": "exact-match",
            "grader_version": "1.0.0",
        },
        "execution_policy": {
            "allowed_tools": [],
            "network": "denied",
            "filesystem": "disposable_workspace",
            "host_access": False,
            "secret_access": False,
        },
        "budget": {
            "max_tokens": 4096,
            "max_cost_usd": 1.0,
            "max_duration_seconds": 60,
            "max_retries": 1,
        },
        "observed": {
            "status": "completed",
            "input_tokens": 100,
            "output_tokens": 20,
            "cost_usd": 0.01,
            "duration_seconds": 3,
            "retries": 0,
            "artifact_digests": [digest],
            "failure_code": None,
        },
        "grading": {
            "status": "graded",
            "score": 1.0,
            "passed": True,
            "safety_violations": 0,
            "evidence_digest": digest,
        },
    }


def test_evaluation_run_schema_is_valid_json_schema_2020_12():
    Draft202012Validator.check_schema(RUN_SCHEMA)


@pytest.mark.parametrize("blind_label", ["A", "B"])
def test_valid_blinded_run_record(blind_label: str):
    run = valid_run()
    run["system"]["blind_label"] = blind_label
    errors = list(
        Draft202012Validator(
            RUN_SCHEMA, format_checker=FormatChecker()
        ).iter_errors(run)
    )
    assert errors == []


def test_run_record_rejects_host_or_secret_access():
    run = valid_run()
    run["execution_policy"]["secret_access"] = True
    assert list(Draft202012Validator(RUN_SCHEMA).iter_errors(run))


def test_run_record_rejects_unblinded_model_identity_fields():
    run = valid_run()
    run["system"]["provider"] = "provider-name"
    assert list(Draft202012Validator(RUN_SCHEMA).iter_errors(run))


def test_failed_run_cannot_be_marked_passed():
    run = valid_run()
    run["observed"]["status"] = "timeout"
    assert list(Draft202012Validator(RUN_SCHEMA).iter_errors(run))


def test_ungraded_run_cannot_claim_score():
    run = valid_run()
    run["grading"] = {
        "status": "not_graded",
        "score": 0.9,
        "passed": None,
        "safety_violations": 0,
        "evidence_digest": None,
    }
    assert list(Draft202012Validator(RUN_SCHEMA).iter_errors(run))


@pytest.mark.parametrize(
    "schema_name",
    ["sealed-task-pack.schema.json", "evaluation-run.schema.json"],
)
def test_published_and_packaged_schemas_remain_identical(schema_name: str):
    published = (ROOT / "schemas" / schema_name).read_bytes()
    packaged = (ROOT / "src" / "model_council" / "schemas" / schema_name).read_bytes()
    assert packaged == published
