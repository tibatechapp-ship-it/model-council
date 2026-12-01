"""Tests for the bounded v2.3.1 reference-set reconstruction."""
import pytest

from benchmarks.popper_adapter.domain2_reference_audit import (
    EXPECTED_COUNTS,
    audit_case,
)


@pytest.mark.parametrize("case", ("B", "C", "D"))
def test_reference_audit_reconstructs_expected_v231_counts(case):
    report = audit_case(case)
    assert report["candidate_count"] == 56
    assert report["reference_candidate_count"] == EXPECTED_COUNTS[case]
    assert report["count_matches_v231"] is True
    assert report["popper_invoked"] is False
    assert report["unbounded_proof"] is False


def test_reference_audit_preserves_exact_candidate_identity():
    reports = {case: audit_case(case) for case in ("B", "C", "D")}
    for report in reports.values():
        retained = [
            row["candidate_id"]
            for row in report["rows"]
            if row["reference_retained"]
        ]
        assert retained == report["retained_candidate_ids"]
        assert len(set(retained)) == len(retained)
        assert all(
            not row["rejection_reasons"]
            for row in report["rows"]
            if row["reference_retained"]
        )
