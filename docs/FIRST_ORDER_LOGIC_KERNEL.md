# First-Order Logic Kernel

## Implemented scope

The kernel provides typed first-order syntax, term substitution, occurs-check
unification, capture-avoiding formula substitution, and one binary resolution
inference operation.

A separate checker in
`model_council.engine.first_order_resolution_verifier` independently
reconstructs the right-clause variable standardization and validates:
- parent clause indices and complementary pivot literals;
- predicate and arity agreement;
- that the recorded substitution actually unifies the pivot arguments;
- exact equality of the recorded resolvent with the independently reconstructed
  resolvent;
- absence of a complementary literal pair in the resulting clause.

The checker does not call the inference generator and rejects forged indices,
pivot labels, substitutions, and resolvents in its adversarial tests.

## Explicit limitations

This is still not a first-order theorem prover. It does not implement
formula-to-CNF conversion, implication elimination, negation normal form,
prenex conversion, Skolemization, factoring, fair saturation, proof search, or
an independent checker for a complete derivation chain.

A valid single inference is not a proof of a theorem. There is no general
first-order model finder, arithmetic, induction, or natural-language
formalization. The checker validates soundness of one recorded step; it does
not prove completeness or theoremhood.

The next stage is a provenance-carrying clausification pipeline, followed by
bounded proof search that emits derivation records which can be replayed by an
independent checker.
