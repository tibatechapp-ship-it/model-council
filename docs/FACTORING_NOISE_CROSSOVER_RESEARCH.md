# Factoring/noise crossover research

This benchmark holds the factoring refutation core constant while adding
unrelated unit or binary clauses at 0, 2, 4, 8, and 16 clauses. It compares
FIFO, weighted, and the frozen research-only structural adaptive policy.
The policy-selection overhead is included in adaptive elapsed time.

The sweep is synthetic and public, not a blind holdout. It is intended to
identify workload regimes where factoring-aware FIFO selection may become
expensive relative to weighted selection. It does not alter the production
resolver, claim a general performance win, or establish theorem-prover
completeness. Every returned refutation certificate is independently replayed.
