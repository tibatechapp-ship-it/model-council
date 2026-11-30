"""Independent, blinded evaluation utilities for MODEL-COUNCIL."""

from model_council.evaluation.paired import (
    EvaluationError,
    evaluate_jsonl,
    evaluate_records,
)

__all__ = ["EvaluationError", "evaluate_jsonl", "evaluate_records"]
