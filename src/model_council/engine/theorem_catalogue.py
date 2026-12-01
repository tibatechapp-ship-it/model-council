""""Provenance-bearing, versioned theorem catalogue.

Catalogue matches are retrieval hints only. Recorded checker output is
untrusted metadata until an independent verifier validates the artifact.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from model_council.engine.mathematical_reasoning import MathematicalFrame


def _sha256(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class TheoremSource(BaseModel):
    """Traceable source snapshot for a theorem statement."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1, max_length=120)
    kind: Literal["textbook", "paper", "formal_library", "internal"]
    title: str = Field(min_length=1, max_length=500)
    locator: str = Field(min_length=1, max_length=1000)
    version: str = Field(min_length=1, max_length=120)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class RecordedProofCheck(BaseModel):
    """A recorded checker run, not a self-authenticating proof certificate."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    checker: str = Field(min_length=1, max_length=120)
    checker_version: str = Field(min_length=1, max_length=120)
    artifact_locator: str = Field(min_length=1, max_length=1000)
    artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    checked_statement_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    checked_source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: str = Field(min_length=1, max_length=200)
    result: Literal["accepted", "rejected", "unknown"]


class TheoremVersion(BaseModel):
    """One immutable theorem statement version with source provenance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str = Field(min_length=1, max_length=160)
    theorem_id: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=80)
    statement: str = Field(min_length=1, max_length=4000)
    domains: frozenset[str] = Field(min_length=1)
    required_conditions: frozenset[str] = Field(default_factory=frozenset)
    source: TheoremSource
    supersedes_record_id: str | None = Field(default=None, max_length=160)
    proof_check: RecordedProofCheck | None = None

    @model_validator(mode="after")
    def bind_proof_check_to_statement_and_source(self) -> TheoremVersion:
        if self.proof_check is not None:
            if self.proof_check.checked_statement_sha256 != _sha256(self.statement):
                raise ValueError("Proof-check record is bound to a different theorem statement.")
            if self.proof_check.checked_source_sha256 != self.source.content_sha256:
                raise ValueError("Proof-check record is bound to a different source snapshot.")
        if self.supersedes_record_id == self.record_id:
            raise ValueError("A theorem version cannot supersede itself.")
        return self

    @property
    def proof_check_status(self) -> str:
        """Describe recorded metadata without claiming independent verification."""
        if self.proof_check is None:
            return "no_formal_proof_recorded"
        if self.proof_check.result == "accepted":
            return "checker_reported_acceptance_unverified"
        if self.proof_check.result == "rejected":
            return "checker_reported_rejection"
        return "checker_reported_unknown"


class TheoremCatalogue(BaseModel):
    """Immutable collection with validated version/supersession links."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    records: tuple[TheoremVersion, ...] = ()

    @model_validator(mode="after")
    def validate_version_graph(self) -> TheoremCatalogue:
        by_id = {record.record_id: record for record in self.records}
        if len(by_id) != len(self.records):
            raise ValueError("Theorem record identifiers must be unique.")

        for record in self.records:
            parent_id = record.supersedes_record_id
            if parent_id is None:
                continue
            parent = by_id.get(parent_id)
            if parent is None:
                raise ValueError(f"Unknown superseded theorem record: {parent_id}")
            if parent.theorem_id != record.theorem_id:
                raise ValueError("A theorem version may supersede only the same theorem_id.")

        for record in self.records:
            visited: set[str] = set()
            current = record
            while current.supersedes_record_id is not None:
                if current.record_id in visited:
                    raise ValueError("Theorem version history must be acyclic.")
                visited.add(current.record_id)
                current = by_id[current.supersedes_record_id]
        return self


class TheoremRetrieval(BaseModel):
    """Candidate applicability plus provenance and explicitly limited assurance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str
    theorem_id: str
    version: str
    status: Literal["candidate_applicable", "conditions_missing", "domain_mismatch"]
    satisfied_conditions: tuple[str, ...] = ()
    missing_conditions: tuple[str, ...] = ()
    source_id: str
    source_kind: str
    source_version: str
    source_sha256: str
    proof_check_status: str
    warning: str = (
        "Retrieval is not proof of applicability; recorded checker metadata "
        "is not independently verified by this catalogue."
    )


def retrieve_theorems(
    frame: MathematicalFrame,
    catalogue: TheoremCatalogue,
) -> tuple[TheoremRetrieval, ...]:
    """Retrieve candidates using declared domain/conditions without inference."""
    available = set(frame.givens) | set(frame.assumptions) | set(frame.structural_features)
    results: list[TheoremRetrieval] = []
    for record in catalogue.records:
        if frame.domain not in record.domains:
            status = "domain_mismatch"
            satisfied: tuple[str, ...] = ()
            missing: tuple[str, ...] = ()
        else:
            satisfied_set = record.required_conditions & available
            missing_set = record.required_conditions - available
            satisfied = tuple(sorted(satisfied_set))
            missing = tuple(sorted(missing_set))
            status = "candidate_applicable" if not missing else "conditions_missing"
        results.append(
            TheoremRetrieval(
                record_id=record.record_id,
                theorem_id=record.theorem_id,
                version=record.version,
                status=status,
                satisfied_conditions=satisfied,
                missing_conditions=missing,
                source_id=record.source.source_id,
                source_kind=record.source.kind,
                source_version=record.source.version,
                source_sha256=record.source.content_sha256,
                proof_check_status=record.proof_check_status,
            )
        )
    return tuple(results)
