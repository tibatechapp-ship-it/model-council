# Adaptive selection: generated validation corpus

The frozen `structural-adaptive-v0` candidate is evaluated on a second corpus
of generated clause structures, separate from the 15-case public tuning corpus.
It varies unrelated unit/binary premises, chains of different lengths,
branching clauses, factoring opportunities, equality, multi-argument
unification, and saturation without a refutation.

This is **not a blind or independently curated holdout**: the cases are
publicly authored in this repository after the candidate was frozen. The run
is an exploratory generalization check only. The policy remains benchmark-only;
no production default or theorem-prover completeness claim changes.

Each adaptive timing includes the structural preflight overhead. Every returned
refutation certificate is independently replayed. A `no_refutation_found`
status is not treated as a proof of satisfiability or non-entailment.
