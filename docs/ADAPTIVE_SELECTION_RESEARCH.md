# Adaptive given-clause selection research

## Current candidate

`structural-adaptive-v0` is a benchmark-only policy. It chooses a strategy before
search from the shape of the initial clauses:

1. Prefer FIFO if any initial clause has a sound immediate factoring opportunity.
2. Prefer weighted selection if an equality literal is present.
3. Prefer weighted selection if any initial clause has multiple literals.
4. Otherwise retain FIFO.

The policy does not inspect search outcomes, proof status, or elapsed time when
choosing. Its preflight cost is measured and included in the adaptive timing.

## Evidence boundary

The policy was derived after observing the public 15-case FIFO/weighted corpus.
Its performance on that corpus is therefore tuning evidence and is expected to
be optimistic. It is not an independent holdout, not a statistical significance
test, and not evidence of a general theorem-proving improvement.

The candidate is isolated in the benchmark harness. It does not add an
`adaptive` option to the production resolver and does not change the
production default. Promotion requires a preregistered, independently authored
holdout with varied clause structures, multiple independent runs, correctness
checks, and explicit regression analysis. A no-winner outcome remains valid.
