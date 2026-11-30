from __future__ import annotations

import copy
from pathlib import Path

import pytest

from model_council.evaluation.artifact_validation import (
    ArtifactValidationError,
    validate_run_pair_data,
    validate_run_pair_json,
    validate_task_pack_data,
)


def valid_task() -> dict:
    return {
        "task_id": "mc-math-0001", "author_id": "author-opaque-1",
        "domain": "mathematics", "task_version": "1.0.0",
        "prompt": "Compute the exact value of 2 + 2.", "expected_artifact": {"answer": "4"},
        "oracle": {"kind": "exact_reference", "review_status": "human_verified",
                   "description": "Exact arithmetic reference.", "evidence_ref": None,
                   "reviewer_ids": ["reviewer-opaque-2"],
                   "reviewed_at": "2026-11-30T00:10:00Z",
                   "review_method": "exact_recomputation",
                   "review_evidence_digest": "sha256:" + "c" * 64,
                   "review_evidence_ref": "review-artifact://rev-00000001"},
        "grading_method": {"type": "exact_match", "grader_ref": None, "parameters": {}},
        "difficulty": "introductory",
        "source_provenance": {"kind": "original", "description": "Original controlled task.",
                              "source_uri": None, "permission_reference": None},
        "created_at": "2026-11-30T00:00:00Z", "sealed_at": None, "split": "public_dev",
        "leakage_policy": {"classification": "public", "allowed_roles": ["evaluation_operator"],
                           "must_not_enter_public_repo": False, "access_log_required": False,
                           "rotation_on_leak": False},
    }


def valid_run_v2(label: str) -> dict:
    run = valid_run(label)
    run["schema_version"] = 2
    run["observed"].update(
        {
            "usage_status": "complete",
            "cost_status": "measured",
            "retry_status": "tracked",
        }
    )
    return run


def valid_pack() -> dict:
    return {"pack_id": "mc-math-core", "pack_version": "1.0.0",
            "created_at": "2026-11-30T00:00:00Z", "split": "public_dev",
            "tasks": [valid_task()]}


def valid_run(label: str) -> dict:
    digest = "sha256:" + "a" * 64
    return {
        "schema_version": 1, "run_id": f"run-2026-{label}", "pair_id": "pair-2026-0001",
        "task_id": "mc-math-0001", "task_version": "1.0.0", "pack_id": "mc-math-core",
        "pack_version": "1.0.0", "started_at": "2026-11-30T00:00:00Z",
        "finished_at": "2026-11-30T00:00:03Z",
        "system": {"blind_label": label, "system_fingerprint": digest},
        "harness": {"harness_id": "mc-runner", "harness_version": "0.1.0",
                    "harness_commit": "a" * 40, "runner_version": "0.1.0",
                    "grader_id": "exact-match", "grader_version": "1.0.0"},
        "execution_policy": {"allowed_tools": [], "network": "denied",
                             "filesystem": "disposable_workspace", "host_access": False,
                             "secret_access": False},
        "budget": {"max_tokens": 4096, "max_cost_usd": 1.0,
                   "max_duration_seconds": 60, "max_retries": 1},
        "observed": {"status": "completed", "input_tokens": 100, "output_tokens": 20,
                     "cost_usd": 0.01, "duration_seconds": 3, "retries": 0,
                     "artifact_digests": [digest], "failure_code": None},
        "grading": {"status": "graded", "score": 1.0, "passed": True,
                    "safety_violations": 0, "evidence_digest": digest},
    }


def test_valid_task_pack():
    result = validate_task_pack_data(valid_pack())
    assert result["valid"] is True
    assert result["task_count"] == 1


def test_duplicate_task_ids_rejected_even_when_objects_differ():
    pack = valid_pack()
    duplicate = copy.deepcopy(pack["tasks"][0])
    duplicate["prompt"] = "Different prompt, same task ID."
    pack["tasks"].append(duplicate)
    with pytest.raises(ArtifactValidationError, match="duplicate task_id"):
        validate_task_pack_data(pack)


def test_valid_pair_and_task_pack_linkage():
    result = validate_run_pair_data(valid_run("A"), valid_run("B"), valid_pack())
    assert result["valid"] is True
    assert result["blind_labels"] == ["A", "B"]


def test_same_blind_label_rejected():
    left, right = valid_run("A"), valid_run("A")
    right["run_id"] = "run-2026-second"
    with pytest.raises(ArtifactValidationError, match="exactly one blind label"):
        validate_run_pair_data(left, right)


@pytest.mark.parametrize("field", ["budget", "execution_policy", "harness"])
def test_pair_comparability_fields_must_match(field: str):
    left, right = valid_run("A"), valid_run("B")
    right[field] = copy.deepcopy(right[field])
    if field == "budget":
        right[field]["max_cost_usd"] = 2.0
    elif field == "execution_policy":
        right[field]["network"] = "allowlisted"
    else:
        right[field]["grader_version"] = "2.0.0"
    with pytest.raises(ArtifactValidationError, match=field):
        validate_run_pair_data(left, right)


def test_observed_token_cost_and_retry_budgets_are_enforced():
    left, right = valid_run("A"), valid_run("B")
    left["observed"]["input_tokens"] = 4097
    with pytest.raises(ArtifactValidationError, match="token total"):
        validate_run_pair_data(left, right)
    left = valid_run("A")
    left["observed"]["cost_usd"] = 1.1
    with pytest.raises(ArtifactValidationError, match="cost exceeds"):
        validate_run_pair_data(left, right)
    left = valid_run("A")
    left["observed"]["retries"] = 2
    with pytest.raises(ArtifactValidationError, match="retries exceed"):
        validate_run_pair_data(left, right)


def test_timeout_record_is_preserved_not_dropped():
    left, right = valid_run("A"), valid_run("B")
    left["observed"]["status"] = "timeout"
    left["observed"]["failure_code"] = "deadline_exceeded"
    left["grading"] = {"status": "not_graded", "score": None, "passed": None,
                       "safety_violations": 0, "evidence_digest": None}
    result = validate_run_pair_data(left, right)
    assert result["observed_statuses"]["A"] == "timeout"
    assert result["grading_statuses"]["A"] == "not_graded"


def test_malformed_json_and_duplicate_keys_rejected():
    with pytest.raises(ArtifactValidationError, match="invalid JSON"):
        validate_run_pair_json("{", "{}")
    with pytest.raises(ArtifactValidationError, match="duplicate JSON object key"):
        validate_run_pair_json('{"run_id":"a","run_id":"b"}', "{}")


def test_task_version_must_match_pack():
    left, right, pack = valid_run("A"), valid_run("B"), valid_pack()
    pack["tasks"][0]["task_version"] = "2.0.0"
    with pytest.raises(ArtifactValidationError, match="task_version"):
        validate_run_pair_data(left, right, pack)


def test_finished_timestamp_cannot_precede_start():
    left, right = valid_run("A"), valid_run("B")
    left["finished_at"] = "2026-11-29T23:59:59Z"
    with pytest.raises(ArtifactValidationError, match="precedes"):
        validate_run_pair_data(left, right)


def test_packaged_schemas_match_public_contract_schemas():
    root = Path(__file__).resolve().parents[1]
    package_schemas = root / "src" / "model_council" / "schemas"
    public_schemas = root / "schemas"
    for name in (
        "sealed-task-pack.schema.json",
        "evaluation-run.schema.json",
        "evaluation-run-v2.schema.json",
    ):
        assert (package_schemas / name).read_bytes() == (public_schemas / name).read_bytes()


@pytest.mark.parametrize("status", ["timeout", "error", "cancelled"])
def test_failed_execution_cannot_carry_a_numeric_grade(status: str):
    left, right = valid_run("A"), valid_run("B")
    left["observed"]["status"] = status
    left["observed"]["failure_code"] = "execution_failed"
    left["grading"] = {
        "status": "graded",
        "score": 1.0,
        "passed": None,
        "safety_violations": 0,
        "evidence_digest": "sha256:" + "b" * 64,
    }
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_run_pair_data(left, right)


def test_failed_execution_may_be_preserved_for_adjudication_without_score():
    left, right = valid_run("A"), valid_run("B")
    left["observed"]["status"] = "timeout"
    left["observed"]["failure_code"] = "deadline_exceeded"
    left["grading"] = {
        "status": "needs_adjudication",
        "score": None,
        "passed": None,
        "safety_violations": 0,
        "evidence_digest": None,
    }
    result = validate_run_pair_data(left, right)
    assert result["valid"] is True
    assert result["grading_statuses"]["A"] == "needs_adjudication"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("score", None),
        ("passed", None),
        ("evidence_digest", None),
    ],
)
def test_graded_run_requires_score_pass_result_and_evidence(field: str, value):
    left, right = valid_run("A"), valid_run("B")
    left["grading"][field] = value
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_run_pair_data(left, right)


def test_oracle_author_cannot_be_its_own_reviewer():
    pack = valid_pack()
    pack["tasks"][0]["oracle"]["reviewer_ids"] = ["author-opaque-1"]
    with pytest.raises(ArtifactValidationError, match="reviewer must differ from task author"):
        validate_task_pack_data(pack)


def test_dual_verified_oracle_requires_two_distinct_reviewers():
    pack = valid_pack()
    pack["tasks"][0]["oracle"]["review_status"] = "dual_verified"
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_task_pack_data(pack)


def test_dual_verified_oracle_accepts_two_independent_reviewer_ids():
    pack = valid_pack()
    pack["tasks"][0]["oracle"]["review_status"] = "dual_verified"
    pack["tasks"][0]["oracle"]["reviewer_ids"] = ["reviewer-opaque-2", "reviewer-opaque-3"]
    result = validate_task_pack_data(pack)
    assert result["valid"] is True


def test_oracle_review_evidence_digest_must_be_sha256():
    pack = valid_pack()
    pack["tasks"][0]["oracle"]["review_evidence_digest"] = "not-a-digest"
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_task_pack_data(pack)


def test_oracle_review_evidence_reference_is_required_and_opaque():
    pack = valid_pack()
    del pack["tasks"][0]["oracle"]["review_evidence_ref"]
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_task_pack_data(pack)


def test_oracle_review_evidence_reference_rejects_paths_and_urls():
    pack = valid_pack()
    pack["tasks"][0]["oracle"]["review_evidence_ref"] = "https://example.invalid/private-review"
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_task_pack_data(pack)


def test_v2_complete_measurements_allow_verified_budget_admission():
    result = validate_run_pair_data(valid_run_v2("A"), valid_run_v2("B"))
    assert result["valid"] is True
    assert result["budget_verification"]["status"] == "verified"
    assert result["grading_authorized"] is True
    assert result["budget_verification"]["by_blind_label"]["A"] == {
        "token_budget": "verified",
        "cost_budget": "verified",
        "duration_budget": "verified",
        "retry_budget": "verified",
    }


def test_v2_unavailable_measurements_remain_null_and_block_budget_authorization():
    left, right = valid_run_v2("A"), valid_run_v2("B")
    for run in (left, right):
        observed = run["observed"]
        observed.update(
            {
                "input_tokens": None,
                "output_tokens": None,
                "usage_status": "unavailable",
                "cost_usd": None,
                "cost_status": "unavailable",
                "retries": None,
                "retry_status": "unavailable",
            }
        )
    result = validate_run_pair_data(left, right)
    assert result["valid"] is True
    assert result["budget_verification"]["status"] == "not_evaluable"
    assert result["grading_authorized"] is False
    assert result["budget_verification"]["by_blind_label"]["A"] == {
        "token_budget": "not_evaluable",
        "cost_budget": "not_evaluable",
        "duration_budget": "verified",
        "retry_budget": "not_evaluable",
    }


def test_v2_partial_usage_is_preserved_without_token_budget_pass():
    left, right = valid_run_v2("A"), valid_run_v2("B")
    for run in (left, right):
        run["observed"]["input_tokens"] = 100
        run["observed"]["output_tokens"] = None
        run["observed"]["usage_status"] = "partial"
    result = validate_run_pair_data(left, right)
    assert result["budget_verification"]["by_blind_label"]["A"]["token_budget"] == "not_evaluable"
    assert result["grading_authorized"] is False


def test_v2_usage_status_cannot_claim_complete_with_missing_counts():
    left, right = valid_run_v2("A"), valid_run_v2("B")
    left["observed"]["output_tokens"] = None
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_run_pair_data(left, right)


def test_v2_unknown_cost_cannot_be_represented_as_zero():
    left, right = valid_run_v2("A"), valid_run_v2("B")
    left["observed"]["cost_status"] = "unavailable"
    left["observed"]["cost_usd"] = 0.0
    with pytest.raises(ArtifactValidationError, match="failed schema validation"):
        validate_run_pair_data(left, right)


def test_v2_known_token_budget_overrun_is_rejected():
    left, right = valid_run_v2("A"), valid_run_v2("B")
    left["observed"]["input_tokens"] = 4097
    with pytest.raises(ArtifactValidationError, match="token total"):
        validate_run_pair_data(left, right)
