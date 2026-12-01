# Counterexample-guided relational Horn refinement

## Protocol

This stage adds a bounded CEGIS loop with three separated data roles:

1. **Training contexts** generate candidates and provide independently replayed
   support proofs.
2. **Refinement contexts** are a dedicated development set. Only a verified
   finite countermodel here can seed a refinement.
3. **Blind holdout contexts** are evaluated after refinement. They never select
   a parent, add a body atom, rank a candidate, or create a refinement trace.

The first pass searches one-atom rules. For each verified counterexample, the
second pass searches the existing two-atom grammar. A descendant is retained
only when it preserves the seed head, contains the seed body atom plus an
additional body atom, has verified training support, and is independently
proved in every refinement context. A bounded-search unknown is not accepted.

Each trace records the parent digest, verified countermodel digest, refinement
context, added body atom, and refined-rule digest. The result is deterministic
and includes a digest of all three context partitions and configured budgets.

## Blind evaluation

The final evaluation call receives refinement and blind contexts together, but
candidate generation still uses training contexts only. Results are separated
by context ID. Returned candidates retain only blind evidence; refinement
evidence is used only for the selection decision. Blind evidence cannot alter
the candidate set or refinement traces.

## Limits

This is a first executable refinement operator, not unrestricted CEGIS. It
adds one relational body atom within the existing maximum-two-atom grammar.
It does not yet extract witness assignments from countermodels or synthesize
new predicate symbols, equality guards, function terms, or arbitrary rewrites.
No novelty claim follows. Finite-model and resolution budgets still apply;
unknown remains inconclusive.
