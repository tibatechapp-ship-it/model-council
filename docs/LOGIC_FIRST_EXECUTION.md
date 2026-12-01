# Logic-first execution architecture

## Governing rule

The mathematical proof kernel must not require an LLM, model provider, API key,
network connection, or council vote. Models may optionally help translate
natural-language problems into typed formulas, suggest lemmas, or propose
search heuristics. Those outputs are untrusted candidate inputs: they cannot
establish theorem truth, discharge a proof obligation, or upgrade an assurance
status.

## Existing deterministic path

The current first-order path accepts typed `FirstOrderFormula` inputs and runs:

1. Formula clausification with explicit clause/literal budgets.
2. Bounded first-order resolution, factoring, equality resolution, and
   superposition, with selectable FIFO or weighted given-clause ordering.
3. Independent replay of every generated inference before returning
   `entailed_verified`.
4. Bounded finite-model search when refutation does not settle the question,
   followed by a separate finite-model verification pass.

The result contract distinguishes:
- `entailed_verified`: an empty-clause proof certificate was independently
  replayed successfully.
- `not_entailed_verified`: a finite model was independently checked.
- `no_refutation_found`: search ended without a refutation or checked model;
  this is not a proof of non-entailment.
- `unknown`: a resource or search bound prevented a conclusion.
- Rejected certificates remain rejected; they are never silently repaired.

This is a real deterministic symbolic path, not a model-generated answer.
Its scope is first-order logic within the implemented syntax and resource
bounds; it is not a universal theorem prover.

## Trust boundaries

- **Input interpretation:** converting arbitrary prose into a correct formula
  is a separate task. The current typed kernel does not claim to understand
  unrestricted natural language.
- **Search:** search proposes derivations; it does not certify its own output.
- **Verification:** the replay checker validates inference steps against the
  exact input digest. A checked finite model is a separate witness.
- **Theorem retrieval:** catalogue matches are candidates only. Preconditions
  must be explicit and proof evidence must be independently checked.
- **Models:** optional assistants can propose formulas, lemmas, or strategies.
  They cannot call a result verified or override a verifier rejection.
- **Quantum comparison:** no quantum advantage or superiority claim follows
  from this architecture. Any comparison requires a declared task family,
  equivalent correctness requirements, resource accounting, and reproducible
  baselines.

## Engineering invariants

1. The proof kernel imports no provider adapters or model SDKs.
2. The kernel accepts typed mathematical objects, not provider responses.
3. A proof result is promoted only by independent certificate replay.
4. A countermodel result is promoted only by independent model verification.
5. Exhaustion and budget limits remain explicit uncertainty.
6. Optional model assistance can be disabled without disabling proof search
   or verification.

## Next scientific gates

- Expand the typed language and prove soundness of each new inference rule.
- Connect theorem provenance and proof-obligation graphs to proof certificates.
- Add a separately isolated, version-pinned formal checker adapter; until an
  actual sandbox and checker run exist, do not claim Lean verification.
- Build sealed cross-domain benchmarks and compare exact correctness,
  proof-checking cost, memory, and runtime against symbolic and quantum
  baselines where meaningful.
- Measure discovery separately from proof verification: a new conjecture is
  not a theorem until independently proved or refuted.


## Proof-obligation evidence boundary

A proof-obligation graph may record that an evidence reference was submitted, but that reference is untrusted metadata. The graph therefore uses `evidence_submitted`, not `discharged`. A URL, filename, run label, or caller-provided string cannot certify a theorem. Discharge requires a future trusted verification integration that checks the exact claim and proof artifact, and records the checker identity/version and reproducible result. Until that exists, submitted evidence remains unresolved from the proof-assurance perspective.
