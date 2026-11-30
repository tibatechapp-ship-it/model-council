# First-Order Factoring

## Implemented rule

First-order factoring unifies two literals in the same clause when they have
the same predicate, polarity, and arity. It applies the unifier to the clause
and removes one of the now-duplicate literals.

The search engine now interleaves factoring with binary resolution. A factoring
step is recorded as a distinct inference type, references the same parent
clause twice, and carries its own substitution and resolvent.

## Independent verification

The checker independently validates:
- distinct, in-range literal positions;
- matching predicate, polarity, and arity;
- the recorded substitution actually unifies both selected literals;
- exact reconstruction of the factor clause;
- rejection of tautological results and cyclic substitutions.

Full proof-certificate replay dispatches to the factoring checker or the
resolution checker according to the inference record type.

## Completeness boundary

Factoring is required for refutation completeness of standard first-order
resolution. Its addition closes an important gap in the previous binary-only
search, but does not by itself make this implementation a complete first-order
prover. Equality reasoning, superposition/equality resolution, fair scheduling
and subsumption strategies, and an independent model finder remain absent.
Resource bounds can still return `unknown`. Search exhaustion is not reported
as a countermodel or as non-entailment.
