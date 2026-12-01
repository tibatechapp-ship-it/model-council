""""Tests for provenance-bearing theorem catalogue records."""
import hashlib

import pytest

from model_council.engine.mathematical_reasoning import MathematicalFrame
from model_council.engine.theorem_catalogue import (
    RecordedProofCheck,
    TheoremCatalogue,
    TheoremSource,
    TheoremVersion,
    retrieve_theorems,
)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def source(*, content: str = "source snapshot v1") -> TheoremSource:
    return TheoremSource(
        source_id="analysis-text-chapter-4",
        kind="textbook",
        title="Real Analysis",
        locator="ISBN:example/chapter-4",
        version="2024-edition",
        content_sha256=digest(content),
    )


def theorem(**overrides) -> TheoremVersion:
    values = {
        "record_id": "evt@1",
        "theorem_id": "extreme_value_theorem",
        "version": "1.0.0",
        "statement": "A continuous function on a compact set attains extrema.",
        "domains": frozenset({"analysis"}),
        "required_conditions": frozenset({"continuous", "compact_domain"}),
        "source": source(),
    }
    values.update(overrides)
    return TheoremVersion(**values)


def frame(**overrides) -> MathematicalFrame:
    values = {
        "objective": "Check whether a maximum is attained.",
        "domain": "analysis",
        "goal_kind": "prove",
        "assumptions": ("continuous", "compact_domain"),
    }
    values.update(overrides)
    return MathematicalFrame(**values)


def test_retrieval_preserves_versioned_source_provenance():
    catalogue = TheoremCatalogue(records=(theorem(),))
    match = retrieve_theorems(frame(), catalogue)[0]
    assert match.status == "candidate_applicable"
    assert match.record_id == "evt@1"
    assert match.version == "1.0.0"
    assert match.source_id == "analysis-text-chapter-4"
    assert match.source_sha256 == digest("source snapshot v1")
    assert match.proof_check_status == "no_formal_proof_recorded"


def test_missing_precondition_fails_closed():
    match = retrieve_theorems(
        frame(assumptions=("continuous",)),
        TheoremCatalogue(records=(theorem(),)),
    )[0]
    assert match.status == "conditions_missing"
    assert match.missing_conditions == ("compact_domain",)


def test_domain_mismatch_is_not_hidden_by_matching_conditions():
    match = retrieve_theorems(
        frame(domain="number_theory"),
        TheoremCatalogue(records=(theorem(),)),
    )[0]
    assert match.status == "domain_mismatch"


def test_version_history_must_reference_existing_same_theorem():
    first = theorem()
    second = theorem(
        record_id="evt@2",
        version="2.0.0",
        supersedes_record_id="evt@1",
        statement="Updated statement with the same assumptions.",
    )
    catalogue = TheoremCatalogue(records=(first, second))
    assert len(catalogue.records) == 2
    with pytest.raises(ValueError, match="Unknown superseded"):
        TheoremCatalogue(records=(second,))
    with pytest.raises(ValueError, match="same theorem_id"):
        TheoremCatalogue(
            records=(
                first,
                theorem(
                    record_id="other@2",
                    theorem_id="different_theorem",
                    supersedes_record_id="evt@1",
                ),
            )
        )


def test_duplicate_record_ids_are_rejected():
    with pytest.raises(ValueError, match="unique"):
        TheoremCatalogue(records=(theorem(), theorem()))


def test_checker_report_is_bound_to_exact_statement_and_source_but_not_overclaimed():
    statement = "A continuous function on a compact set attains extrema."
    src = source()
    check = RecordedProofCheck(
        checker="Lean",
        checker_version="4.12.0",
        artifact_locator="proofs/evt.lean",
        artifact_sha256=digest("proof artifact"),
        checked_statement_sha256=digest(statement),
        checked_source_sha256=src.content_sha256,
        run_id="ci:run-123",
        result="accepted",
    )
    record = theorem(proof_check=check)
    match = retrieve_theorems(frame(), TheoremCatalogue(records=(record,)))[0]
    assert match.proof_check_status == "checker_reported_acceptance_unverified"
    with pytest.raises(ValueError, match="different theorem statement"):
        theorem(
            statement="A different statement.",
            proof_check=check,
        )


def test_checker_report_cannot_be_reused_after_source_snapshot_changes():
    src = source()
    check = RecordedProofCheck(
        checker="Lean",
        checker_version="4.12.0",
        artifact_locator="proofs/evt.lean",
        artifact_sha256=digest("proof artifact"),
        checked_statement_sha256=digest(
            "A continuous function on a compact set attains extrema."
        ),
        checked_source_sha256=src.content_sha256,
        run_id="ci:run-123",
        result="accepted",
    )
    with pytest.raises(ValueError, match="different source snapshot"):
        theorem(source=source(content="changed source snapshot"), proof_check=check)


def test_catalogue_rejects_supersession_cycles():
    first = theorem(supersedes_record_id="evt@2")
    second = theorem(
        record_id="evt@2",
        version="2.0.0",
        supersedes_record_id="evt@1",
        statement="Updated theorem statement.",
    )
    with pytest.raises(ValueError, match="acyclic"):
        TheoremCatalogue(records=(first, second))
