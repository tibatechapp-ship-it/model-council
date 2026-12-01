# Fixed vs adaptive first-order portfolio evaluation

Run:

```bash
uv run --locked python -m benchmarks.first_order_selection.adaptive_portfolio --repeats 7 --output adaptive-portfolio-results.json
```

The runner compares the production formula-level entailment entry points:
FIFO, weighted, and the adaptive two-lane portfolio. It uses 12 generated
universally quantified implication-chain cases with 0, 8, or 24 unrelated
ground premises. Every run is required to return `entailed_verified` and a
certificate accepted by the independent replay verifier; otherwise the
benchmark fails rather than silently counting an invalid result.

The adaptive controller divides the same configured resolution-step and
clause budgets between weighted and FIFO. Fixed baselines receive the full
configured budget. This is a deliberate total-budget comparison, but it means
the adaptive lane has less budget per attempt. The runner records wall time,
search steps, Python allocation peak, strategy switches, and raw samples.

## Interpretation limits

This is a public generated microbenchmark, not blind, held-out, or independently
curated. Its corpus covers implication chains and irrelevant ground-premise
noise only. The per-case "best baseline" is chosen after measuring both fixed
policies and is an oracle comparator, not a deployable strategy. Timing on
shared CI hardware is noisy; results are descriptive and not significance
tests. No universal speedup or general reasoning advantage may be claimed.

A positive result is only evidence for these problem families. Before adopting
the portfolio as a default, add independently authored held-out families,
non-entailment/countermodel tasks, branching, equality, factoring, nested
functions, and adversarial resource-bound cases; then run paired repetitions
on stable hardware.
