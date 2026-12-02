# Adaptive First-Order Reasoning Portfolio v1

## What it does

The adaptive entry point, `prove_first_order_entailment_adaptive`, coordinates
the existing weighted and FIFO given-clause selection policies. It divides
the caller's resolution-step and clause budgets before execution, tries the
weighted lane first, and switches to FIFO only if the first lane returns an
inconclusive result.

A proof is accepted only when the existing independent resolution-certificate
replayer accepts it. A finite countermodel is decisive only when the existing
independent finite-model checker accepts it. A resource limit or exhausted
search is never converted into a negative answer.

## What it does not do

This is a deterministic two-policy portfolio, not a learned controller,
resumable shared search, novel inference rule, or theorem-discovery engine.
The two lanes currently restart clausification and finite-model search;
model-search limits apply per lane. The resolution-step and clause budgets
are divided across the lanes. The returned attempt trace makes the actual
strategy path and step consumption inspectable.

It does not parse natural-language mathematics, generate conjectures, or
claim that a conjecture is novel. Those require separate typed-input,
counterexample, provenance, and external-priority work.

## Acceptance criteria

- No more than the configured total resolution-step budget is allocated.
- The second lane runs only after an inconclusive first lane.
- An independently verified proof or finite countermodel stops the portfolio.
- Uncertainty remains explicit when either lane hits a resource bound.
- Each attempt and its assurance label are returned to the caller.

## Evaluation still required

CI tests validate the contract and representative paths. They do not establish
that the portfolio outperforms either policy alone. A held-out benchmark with
paired runs, fixed resource limits, multiple problem families, and recorded
wall-clock/memory measurements is required before claiming a performance gain.
