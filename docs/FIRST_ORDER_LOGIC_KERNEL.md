# First-Order Logic Kernel

## Implemented scope

The current first-order kernel is a bounded reasoning pipeline, not a complete
first-order theorem prover. It includes:

- Typed first-order formula, literal, variable, and function-term structures.
- Occurs-check unification and capture-avoiding formula substitution.
- Implication/biconditional elimination, negation-normal-form conversion,
  bound-variable standardization, Skolemization, and provenance-bearing CNF.
- Bounded CNF distribution with explicit clause/literal budget failure.
- Bounded resolution search with first-order factoring, equality resolution,
  and positive-equality superposition/paramodulation.
- Replayable derivation certificates. The verifier rechecks each recorded
  inference and requires the declared final clause to be empty.
- Bounded finite-model search over finite domains, with a separate checker
  that validates a candidate interpretation against every clause and
  assignment.

The clausifier records the input digest, standardized variables, Skolem
symbols, and Skolem dependencies. The search does not treat a generated
certificate as proof until the independent replay verifier accepts it.

## Assurance states

- `entailed_verified`: a resolution refutation of the Skolem-CNF of the
  premises plus the negated conclusion was independently replayed.
- `not_entailed_verified`: a finite model of that clause set was found and
  independently checked. This is a concrete countermodel to the proposed
  entailment.
- `unknown`: search or finite-model exploration reached a declared resource
  bound without a verified conclusion.
- `no_refutation_found`: the bounded resolution search exhausted its active
  search space without deriving the empty clause. This is not proof of
  non-entailment or satisfiability.
- `clausification_budget_exceeded`, `certificate_rejected`, and
  `model_certificate_rejected` preserve distinct failure states.

## Explicit limitations

The implementation does not claim fair saturation or completeness for
first-order logic. Finite-model search checks only finite domains up to its
configured maximum (currently at most five); failure to find a finite model
does not prove that no larger or infinite model exists. The kernel does not
implement arithmetic decision procedures, induction, a general natural-
language formalization layer, or a Lean/Coq proof adapter.

The clausifier emits a digest and provenance metadata, but the equisatisfiability
of each clausification transformation is not yet replayed by a separate
independent checker. The proof and finite-model checkers start from the exact
generated clauses; their assurance is therefore conditional on the
clausifier's correctness.

A checked proof establishes a derivation from the exact formalized clauses.
It does not establish that an informal natural-language question was
formalized correctly, that the axioms are true, or that the search is complete.

## Regression coverage

The automated suite covers syntax validation, occurs-check unification,
capture avoidance, clausification and Skolem provenance, bounded proof search,
factoring, equality reasoning, finite-model certificates, forged inference
records, digest mismatch, resource cutoffs, and the distinction between
search exhaustion and a verified countermodel.
