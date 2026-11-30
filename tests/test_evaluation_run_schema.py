from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
import pytest


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads(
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


def test_run_schema_is_valid_json_schema_2020_12():
    Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize("blind_label", ["A", "B"])
def test_valid_blinded_run_record(blind_label: str):
    run = valid_run()
    run["system"]["blind_label"] = blind_label
    errors = list(
        Draft202012Validator(SCHEMA, format_checker=FormatChecker()).iter_errors(run)
    )
    assert errors == []


def test_run_record_rejects_host_or_secret_access():
    run = valid_run()
    run["execution_policy"]["secret_access"] = True
    assert list(Draft202012Validator(SCHEMA).iter_errors(run))


def test_run_record_rejects_unblinded_model_identity_fields():
    run = valid_run()
    run["system"]["provider"] = "provider-name"
    assert list(Draft202012Validator(SCHEMA).iter_errors(run))


def test_failed_run_cannot_be_marked_passed():
    run = valid_run()
    run["observed"]["status"] = "timeout"
    assert list(Draft202012Validator(SCHEMA).iter_errors(run))


def test_ungraded_run_cannot_claim_score():
    run = valid_run()
    run["grading"] = {
        "status": "not_graded",
        "score": 0.9,
        "passed": None,
        "safety_violations": 0,
        "evidence_digest": None,
    }
    assert list(Draft202012Validator(SCHEMA).iter_errors(run))
