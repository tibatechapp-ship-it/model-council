# Cross-context relation-law synthesis

## Experiment design

This stage connects verified support minimization to relation-law induction.
It accepts named, isolated training contexts and separate holdout contexts.

1. Candidate relation symbols are taken from the intersection of binary
   predicate signatures across training contexts only.
2. Reflexivity, symmetry, and transitivity schemas are instantiated from that
   training-only signature.
3. Each candidate must have an independently replayed proof and a minimized
   sufficient premise support in at least the configured number of training
   contexts.
4. The exact candidate is then checked afresh against each holdout context.
   Holdout data does not generate, rank, or alter candidates.

## Interpretation

A `held_out_verified` result means every supplied holdout context produced an
independently replayed proof. It is evidence for this finite experiment only.
A verified finite countermodel in any holdout context marks the candidate
`held_out_refuted`. Missing symbols, search limits, or unresolved outcomes
remain `held_out_unknown`.

Support minimization is deletion-based. The support is sufficient when its
proof replays; its minimality may remain unconfirmed if removal checks cannot
be settled. No minimum-cardinality claim is made.

## Limitations

The candidate language is still a fixed relation-law schema, not unrestricted
induction over arbitrary mathematical statements. Predicate symbols must be
aligned explicitly across contexts; matching names do not establish matching
real-world semantics. The system does not parse natural language, establish
novelty, or prove a law outside the exact formal contexts and checked holdout
suite. A future stage should learn richer candidate structures from recurring
support shapes, then preregister a blind benchmark before evaluation.
