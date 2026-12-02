# First-Order Resolution Search and Certificates

## Implemented scope

`build_first_order_resolution_refutation` performs bounded first-order
search over a supplied clause set. The inference set includes:

- Binary first-order resolution with variable standardization apart.
- First-order factoring.
- Equality resolution for unifiable negative equality literals.
- Positive-equality superposition/paramodulation into target-term positions.

Search is bounded by generated inference steps, known clauses, term depth, and
literals per clause. It also uses bounded forward/backward subsumption checks.
When a resource or term bound prunes a possible inference, the result is
`unknown`; the engine does not turn that cutoff into a negative answer.

A generated certificate records parent references and the full inference
record for every derived clause. `verify_first_order_resolution_refutation`
checks the digest of the exact input clauses, independently replays each
inference type, and requires the declared final clause to be empty.

`prove_first_order_entailment` clausifies the premises plus the negated
conclusion, runs bounded proof search, and returns `entailed_verified` only
after independent replay accepts the complete refutation certificate.

## Finite countermodel path

When proof search does not produce a refutation, the entailment path may search
finite structures under explicit domain, interpretation, and assignment
budgets. A found model is passed to a separate checker that verifies the
complete function/predicate interpretation against every clause and assignment.

- `not_entailed_verified` requires a finite model certificate that passes
  independent checking.
- `no_refutation_found` is not a countermodel. It means the resolution search
  exhausted its bounded active search space without a refutation; the finite
  model search also did not return a verified countermodel.
- `unknown` preserves resource exhaustion or term-bound uncertainty.
- A failed model-certificate check is reported separately as
  `model_certificate_rejected`.

The finite-model search is not a general satisfiability procedure. It searches
only finite domains up to the configured maximum (at most five), and a model
may exist only at a larger or infinite domain.

## Critical interpretation

- `entailed_verified` means a valid refutation of the Skolem-CNF of premises
  plus negated conclusion was independently replayed.
- `not_entailed_verified` means an independently checked finite countermodel
  exists for that formalized entailment.
- `unknown` means a resource bound prevented a verified conclusion.
- `no_refutation_found` is not proof of non-entailment, satisfiability, or
  inconsistency.

The proof and finite-model certificates are checked against the generated
clause set, but the clausification transformations themselves do not yet have
a separate independent equisatisfiability checker. Results are conditional on
the clausifier correctly representing the supplied formal formulas.

The search does not claim fair saturation, first-order completeness, arithmetic
reasoning, induction, or a complete natural-language formalization layer.
Equality inference support does not make the search complete.

## Verification boundary

The proof checker replays the exact certificate and checks every inference.
The finite-model checker independently evaluates the candidate interpretation.
Neither checker validates the natural-language-to-formula translation, the
truth of the supplied premises, or the suitability of the formalization for a
real-world question.
