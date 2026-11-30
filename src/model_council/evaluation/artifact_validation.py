"""Strict validation for MODEL-COUNCIL evaluation artifacts."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

_SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas"


class ArtifactValidationError(ValueError):
    """Malformed or inconsistent evaluation artifact."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ArtifactValidationError(f"duplicate JSON object key: {key}")
        result[key] = value
    return result


def parse_json_document(raw: str, *, label: str) -> dict[str, Any]:
    try:
        value = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    except ArtifactValidationError:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise ArtifactValidationError(f"{label}: invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ArtifactValidationError(f"{label}: top-level JSON value must be an object")
    return value


def _schema_errors(value: dict[str, Any], schema_name: str, *, label: str) -> None:
    schema_path = _SCHEMA_DIR / schema_name
    try:
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactValidationError(f"cannot load schema {schema_path}: {exc}") from exc
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(value),
        key=lambda error: (tuple(str(part) for part in error.absolute_path), error.message),
    )
    if errors:
        details = []
        for error in errors[:20]:
            location = "/".join(str(part) for part in error.absolute_path) or "$"
            details.append(f"{location}: {error.message}")
        if len(errors) > 20:
            details.append(f"... and {len(errors) - 20} more schema errors")
        raise ArtifactValidationError(f"{label} failed schema validation: " + "; ".join(details))


def validate_task_pack_data(pack: dict[str, Any]) -> dict[str, Any]:
    _schema_errors(pack, "sealed-task-pack.schema.json", label="task pack")
    task_ids = [task["task_id"] for task in pack["tasks"]]
    duplicates = sorted({item for item in task_ids if task_ids.count(item) > 1})
    if duplicates:
        raise ArtifactValidationError("duplicate task_id values in pack: " + ", ".join(duplicates))
    mismatched = [task["task_id"] for task in pack["tasks"] if task["split"] != pack["split"]]
    if mismatched:
        raise ArtifactValidationError("task split differs from pack split for: " + ", ".join(mismatched))
    self_reviewed = [task["task_id"] for task in pack["tasks"] if task["author_id"] in task["oracle"]["reviewer_ids"]]
    if self_reviewed:
        raise ArtifactValidationError("oracle reviewer must differ from task author for: " + ", ".join(self_reviewed))
    return {
        "valid": True,
        "kind": "task-pack",
        "pack_id": pack["pack_id"],
        "pack_version": pack["pack_version"],
        "split": pack["split"],
        "task_count": len(task_ids),
        "unique_task_ids": len(set(task_ids)),
    }


def validate_task_pack_json(payload_json: str) -> dict[str, Any]:
    return validate_task_pack_data(parse_json_document(payload_json, label="task pack"))


def _parse_timestamp(value: str, *, field: str) -> datetime:
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ArtifactValidationError(f"{field} is not a valid ISO-8601 timestamp") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ArtifactValidationError(f"{field} must include a timezone")
    return timestamp


def _validate_run(run: dict[str, Any], *, label: str) -> dict[str, str]:
    schema_version = run.get("schema_version")
    if schema_version == 1:
        _schema_errors(run, "evaluation-run.schema.json", label=label)
    elif schema_version == 2:
        _schema_errors(run, "evaluation-run-v2.schema.json", label=label)
    else:
        raise ArtifactValidationError(f"{label}: unsupported schema_version")

    started = _parse_timestamp(run["started_at"], field=f"{label}.started_at")
    finished = _parse_timestamp(run["finished_at"], field=f"{label}.finished_at")
    if finished < started:
        raise ArtifactValidationError(f"{label}: finished_at precedes started_at")

    budget, observed = run["budget"], run["observed"]
    checks = {
        "token_budget": "verified",
        "cost_budget": "verified",
        "duration_budget": "verified",
        "retry_budget": "verified",
    }
    if schema_version == 1:
        token_total = observed["input_tokens"] + observed["output_tokens"]
        if token_total > budget["max_tokens"]:
            raise ArtifactValidationError(f"{label}: observed token total exceeds max_tokens")
        if observed["cost_usd"] > budget["max_cost_usd"] + 1e-9:
            raise ArtifactValidationError(f"{label}: observed cost exceeds max_cost_usd")
        if observed["retries"] > budget["max_retries"]:
            raise ArtifactValidationError(f"{label}: observed retries exceed max_retries")
        return checks

    if observed["usage_status"] == "complete":
        token_total = observed["input_tokens"] + observed["output_tokens"]
        if token_total > budget["max_tokens"]:
            raise ArtifactValidationError(f"{label}: observed token total exceeds max_tokens")
    else:
        checks["token_budget"] = "not_evaluable"

    if observed["cost_status"] == "measured":
        if observed["cost_usd"] > budget["max_cost_usd"] + 1e-9:
            raise ArtifactValidationError(f"{label}: observed cost exceeds max_cost_usd")
    else:
        checks["cost_budget"] = "not_evaluable"

    if observed["retry_status"] == "tracked":
        if observed["retries"] > budget["max_retries"]:
            raise ArtifactValidationError(f"{label}: observed retries exceed max_retries")
    else:
        checks["retry_budget"] = "not_evaluable"

    if observed["duration_seconds"] > budget["max_duration_seconds"] + 1e-9:
        raise ArtifactValidationError(f"{label}: observed duration exceeds max_duration_seconds")
    return checks


def validate_run_pair_data(
    left: dict[str, Any], right: dict[str, Any], task_pack: dict[str, Any] | None = None
) -> dict[str, Any]:
    left_budget_checks = _validate_run(left, label="left run")
    right_budget_checks = _validate_run(right, label="right run")
    if left["run_id"] == right["run_id"]:
        raise ArtifactValidationError("run pair must contain two distinct run_id values")
    labels = {left["system"]["blind_label"], right["system"]["blind_label"]}
    if labels != {"A", "B"}:
        raise ArtifactValidationError("run pair must contain exactly one blind label A and one B")
    for field in ("pair_id", "task_id", "task_version", "pack_id", "pack_version"):
        if left[field] != right[field]:
            raise ArtifactValidationError(f"run pair mismatch: {field}")
    for field in ("harness", "budget", "execution_policy"):
        if left[field] != right[field]:
            raise ArtifactValidationError(f"run pair mismatch: {field}")
    if task_pack is not None:
        validate_task_pack_data(task_pack)
        if task_pack["pack_id"] != left["pack_id"]:
            raise ArtifactValidationError("run pair pack_id does not match supplied task pack")
        if task_pack["pack_version"] != left["pack_version"]:
            raise ArtifactValidationError("run pair pack_version does not match supplied task pack")
        matching = [task for task in task_pack["tasks"] if task["task_id"] == left["task_id"]]
        if len(matching) != 1:
            raise ArtifactValidationError("run pair task_id must identify exactly one task in supplied task pack")
        if matching[0]["task_version"] != left["task_version"]:
            raise ArtifactValidationError("run pair task_version does not match supplied task")
    by_label = {left["system"]["blind_label"]: left, right["system"]["blind_label"]: right}
    budget_status = (
        "verified"
        if all(
            value == "verified"
            for checks in (left_budget_checks, right_budget_checks)
            for value in checks.values()
        )
        else "not_evaluable"
    )
    return {
        "valid": True,
        "kind": "run-pair",
        "grading_authorized": budget_status == "verified",
        "budget_verification": {
            "status": budget_status,
            "by_blind_label": {
                "A": left_budget_checks if left["system"]["blind_label"] == "A" else right_budget_checks,
                "B": left_budget_checks if left["system"]["blind_label"] == "B" else right_budget_checks,
            },
        },
        "pair_id": left["pair_id"],
        "task_id": left["task_id"],
        "pack_id": left["pack_id"],
        "blind_labels": ["A", "B"],
        "observed_statuses": {label: by_label[label]["observed"]["status"] for label in ("A", "B")},
        "grading_statuses": {label: by_label[label]["grading"]["status"] for label in ("A", "B")},
        "safety_violations": {label: by_label[label]["grading"]["safety_violations"] for label in ("A", "B")},
        "note": (
            "Integrity and pair-comparability validation only; this does not prove "
            "system independence, blinding, grader identity, or execution isolation."
        ),
    }


def validate_run_pair_json(left_json: str, right_json: str, task_pack_json: str | None = None) -> dict[str, Any]:
    left = parse_json_document(left_json, label="left run")
    right = parse_json_document(right_json, label="right run")
    pack = parse_json_document(task_pack_json, label="task pack") if task_pack_json else None
    return validate_run_pair_data(left, right, pack)
