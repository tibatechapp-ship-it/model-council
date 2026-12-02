"""Weighted Borda voting with transparent tie-breaking.

Rules (documented in docs/PROTOCOL.md):

* A member may **not** vote for itself.
* A ballot ranks other members best-first; the top-ranked member receives
  ``n - 2`` points, the next ``n - 3``, ... down to ``0`` ( ``n`` = council
  size including the voter).
* Invalid candidates, self-votes, and duplicate entries are removed before
  positions are assigned, so invalid entries cannot penalize later candidates.
* Ballots from unknown voters are ignored. Configured voter weights must be
  finite and non-negative.
* Each voter's points are multiplied by the voter's configured ``weight``.
* Positive-score ties are broken by consensus similarity, then stable member
  order. Zero-point ties and councils smaller than three have no winner.
"""

from __future__ import annotations

import math

from pydantic import BaseModel, Field

from model_council.engine.disagreement import jaccard


class Ballot(BaseModel):
    """One member's ranking of the others' final answers."""

    voter: str
    ranking: list[str] = Field(default_factory=list)
    rationale: str = ""
    counted: bool = True
    note: str | None = None


class VoteTally(BaseModel):
    """Aggregated, weighted Borda result."""

    method: str = "weighted-borda"
    points: dict[str, float] = Field(default_factory=dict)
    weighted_points: dict[str, float] = Field(default_factory=dict)
    winner: str | None = None
    tie_broken: bool = False
    ballots: list[Ballot] = Field(default_factory=list)
    ignored_ballots: int = 0
    decision_note: str | None = None


def tally_votes(
    ballots: list[Ballot],
    *,
    member_order: list[str],
    member_weights: dict[str, float],
    final_answers: dict[str, str] | None = None,
    tie_break_by_consensus: bool = True,
) -> VoteTally:
    """Aggregate ballots into a :class:`VoteTally`.

    Unknown voters are ignored. Invalid configured weights raise ValueError
    rather than silently biasing the result. Ranking entries that are unknown,
    self-referential, or repeated are filtered before Borda positions are
    assigned.
    """
    if len(set(member_order)) != len(member_order):
        raise ValueError("member_order must contain unique member names")

    for member, weight in member_weights.items():
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(
                f"weight for {member!r} must be finite and non-negative"
            )

    n = len(member_order)
    members = set(member_order)
    points = {name: 0.0 for name in member_order}
    weighted = {name: 0.0 for name in member_order}
    ignored = 0

    for ballot in ballots:
        if not ballot.counted or ballot.voter not in members:
            ignored += 1
            continue

        weight = member_weights.get(ballot.voter, 1.0)
        valid_ranking: list[str] = []
        seen: set[str] = set()
        for candidate in ballot.ranking:
            if candidate not in members or candidate == ballot.voter or candidate in seen:
                continue
            seen.add(candidate)
            valid_ranking.append(candidate)

        for position, candidate in enumerate(valid_ranking):
            earned = float(max(n - 2 - position, 0))
            points[candidate] += earned
            weighted[candidate] += earned * weight

    tally = VoteTally(
        points={k: round(v, 3) for k, v in points.items()},
        weighted_points={k: round(v, 3) for k, v in weighted.items()},
        ballots=ballots,
        ignored_ballots=ignored,
    )

    counted_ballots = [
        b for b in ballots if b.counted and b.voter in members
    ]
    if not counted_ballots or n < 3:
        tally.decision_note = (
            "No winner: weighted Borda requires at least three active members "
            "and at least one counted ballot from a council member."
        )
        return tally

    best = max(weighted.values())
    if best <= 0:
        tally.decision_note = (
            "No winner: counted ballots assigned no positive Borda points."
        )
        return tally
    leaders = [name for name, value in weighted.items() if value == best]
    if len(leaders) == 1:
        tally.winner = leaders[0]
        return tally

    if tie_break_by_consensus and final_answers:
        consensus = {
            name: _similarity_to_others(name, final_answers)
            for name in leaders
        }
        best_consensus = max(consensus.values())
        consensus_leaders = [
            name for name in leaders if consensus[name] == best_consensus
        ]
        if len(consensus_leaders) < len(leaders):
            leaders = consensus_leaders
            tally.tie_broken = len(leaders) == 1

    tally.winner = min(leaders, key=member_order.index)
    return tally


def _similarity_to_others(
    name: str, answers: dict[str, str]
) -> float:
    others = [a for member, a in answers.items() if member != name]
    if not others:
        return 0.0
    own = answers.get(name, "")
    return sum(jaccard(own, other) for other in others) / len(others)
