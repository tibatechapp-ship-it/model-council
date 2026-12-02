# The Deliberation Protocol

This document specifies the MODEL-COUNCIL deliberation protocol as
implemented by `engine/protocol.py` in v20.0.0.

## Overview

One question in, one auditable deliberation out. The protocol has four
phases; critique and revision repeat for a configurable number of rounds
(0-5, default 1).

```
        ┌────────────┐
        │  POSITION  │  every member answers independently
        └─────┬──────┘
              ▼
   ┌─────────────────────┐      rounds 1..N
   │      CRITIQUE       │  pseudonymised cross-review
   └─────┬───────────────┘
         ▼
   ┌─────────────────────┐
   │       REVISE        │  members fix their own answers
   └─────┬───────────────┘
         ▼ (after N rounds)
   ┌─────────────────────┐
   │        VOTE         │  rank others' finals, weighted Borda
   └─────────────────────┘
```

## Phase 1 - POSITION

Every active member receives:

- system: its identity and independence instruction ("do not guess what
  other members might say", "state uncertainty explicitly", "end with
  `Confidence: X/10`"),
- user: `TASK: POSITION` + the verbatim question.

**Guarantee:** no member sees any other member's output. The engine runs
these calls in parallel; order is preserved by member index.

The stated `Confidence: n/10` is parsed and stored per turn
(`MemberTurn.confidence` in `[0, 1]`).

## Phase 2 - CRITIQUE (round r)

Each member receives the *latest* answer of every other member,
pseudonymised and clipped at 6000 chars each:

```
ANSWERS FROM OTHER MEMBERS (anonymised):
[Member B]
...

[Member C]
...
```

and is asked for, per answer: Strengths / Weaknesses / Factual or logical
risks / Missing considerations, followed by a `KEY DISAGREEMENTS:` block.

The engine parses `[Member X]` sections back to concrete
`(critic, target)` pairs (`CritiqueTurn`) and collects disagreement axes
as attributed `(critic, target, axis)` triples.

**Guarantee:** brand names never enter cross-review prompts. A member
cannot tell which vendor produced `Member B`'s text from the prompt
alone.

## Phase 3 - REVISE (round r)

Each member receives its own latest answer plus the critiques it
*received* (target == self, current round) and is asked to keep what
survives scrutiny, fix what was correctly criticised, and state what
remains uncertain.

**Guarantee:** originals are never overwritten. `result.positions` keeps
the first-round answers; `result.revisions` records what changed.

## Phase 4 - VOTE

Each member receives the other members' *final* answers, pseudonymised,
and must answer exactly:

```
BALLOT: <letters, best first, comma-separated>
RATIONALE: <one line>
```

Parsing rules:

- self-references and unknown letters are dropped;
- duplicates are deduplicated;
- a ballot with no parsable `BALLOT:` block is **kept but ignored**
  (`counted=False`, `note` records the reason).

### Weighted Borda tally

With `n` council members, a ballot's first-ranked member earns `n-2`
points, the next `n-3`, ... down to 0. Each voter's points are multiplied
by the voter's `weight` (default 1.0). A winner is declared only when at
least three members are active and the highest weighted total is positive.
A two-member council has no positive Borda score and therefore returns
`winner = null`; lexical similarity and stable ordering must not manufacture
a winner from a zero-point tie.

For a positive-score tie, tie-breaking is (1) similarity to the rest of the
council (mean Jaccard), then (2) stable member order. A zero-score tie is
not tie-broken and has no winner.

**Guarantee:** self-votes are structurally impossible - the vote prompt
only contains other members' answers, and the tally rejects any
self-reference.

## Aggregation and reporting

- `consensus_score`: mean pairwise token-Jaccard similarity of final
  answers in `[0, 1]`. **This is a lexical heuristic, not proof of
  correctness.**
- `agreements.themes`: tokens present in at least two thirds of final
  answers (labelled with its method).
- `disagreements`: one `DisagreementItem` per below-threshold cluster
  pair, with severity `1 - similarity` and attributed critique axes.
- `uncertainties`: members reporting `Confidence <= 6/10` on their final
  answer, plus explicit `Caveat:`/`Uncertain...` lines.
- `transcript`: the verbatim, append-only record of everything above.

## Failure semantics

| Event | Behaviour |
| --- | --- |
| Member fails in any phase | Recorded in `result.errors` (phase + message), member excluded from later phases, session continues |
| All members fail | `status = failed`, no winner declared |
| Some members fail | `status = partial`, surviving members continue; fewer than 3 survivors means no Borda winner |
| Fewer than 2 active members at critique time | Critique/revision skipped, vote skipped, no winner |
| Fewer than 3 active members at tally time | No Borda winner is declared |
| More than 10 configured members | Rejected before execution; supported pseudonyms are A-J |
| Unparsable ballot | Ballot kept with `counted=False` |

## Limits (stated honestly)

- Similarity and themes are lexical: paraphrases reduce the score,
  shared vocabulary inflates it.
- Confidence numbers are self-reported by models and are not calibrated
  probabilities.
- The core protocol supports at most 10 members (pseudonyms A-J); larger
  councils are rejected before execution.
- Voting measures *convincingness among council members*, not ground
  truth. An opt-in evidence-retrieval module can fetch public sources and bind
  claims to exact excerpts, but semantic support, source authority,
  contradiction analysis, and independent fact-checking are not implemented
  by that retrieval boundary. Deliberation does not treat retrieved text or
  model agreement as proof.
