# First-order given-clause benchmark

This benchmark compares the real bounded first-order search with the FIFO
baseline and the aged weighted selection policy.

Run from the repository root after installing the project:

```bash
python -m pip install -e ".[dev]"
python benchmarks/first_order_selection/run.py --repeats 15 --output benchmark-results.json
```

The fixed corpus contains actual first-order clause sets: direct and multi-step
refutations, branching and nested-function cases, a saturated non-refutation,
irrelevant clauses alongside a contradiction, same-polarity factoring, equality
superposition, multi-argument unification, and variable-only saturation. It also generates deterministic linear chains
of increasing depth and versions with unrelated premises. The suite is a
transparent public challenge/tuning corpus, not a blind or independently
curated held-out benchmark. The runner invokes the
production search implementation and independently replays every certificate
it receives.

The JSON preserves raw samples and reports medians for wall-clock time,
generated inference steps, and Python allocation peak measured by
`tracemalloc`. It additionally reports paired per-case timing ratios and step-count
differences, their median absolute deviations (MAD), and a geometric mean of
per-case median ratios. These are descriptive summaries, not confidence
intervals, significance tests, or universal performance claims. The default local run and CI both use 15 paired repetitions. CI runs on shared hosted hardware, so these are repeated descriptive measurements rather than a controlled fixed-hardware study. The memory metric is **not** process RSS. The runner records
the Python/platform/revision metadata and explicit search budgets.

Do not interpret a single run as proof of superiority. Repeat on the same
hardware and Python build, compare per-problem results (not only aggregate
medians), and retain the raw JSON. Timing is intentionally not a CI pass/fail
threshold because shared runners are noisy. CI preserves its raw JSON artifact; longer measurements on stable hardware are still required before drawing broad conclusions.
