# General Mathematical Reasoning Engine — foundation

## Purpose

The goal is not a larger bank of worked exercises. It is a structure-first
reasoning layer that can represent a problem independently of its wording,
retrieve candidate principles, propose explainable proof strategies, and
preserve explicit proof obligations. A strategy plan is not a solution.

## Reasoning contract

1. **Normalize the problem:** record the objective, domain, givens, assumptions,
   goal kind, structural features, and available representations.
2. **Expose structure:** the analyst declares features such as invariance,
   symmetry, an inductive parameter, existence requirements, equivalent
   formulations, or multiple representations. Surface wording is metadata,
   not the matching key.
3. **Retrieve theorems conditionally:** every catalogue entry declares its
   mathematical domain and required conditions. A missing condition prevents
   an applicable match. Domain mismatch is explicit. Catalogue retrieval is
   never proof that a theorem applies.
4. **Propose strategies:** decomposition is universal; specialized strategies
   are emitted only when their declared triggers are present. Each proposal
   records why it was selected.
5. **Attack the candidate:** check preconditions, boundary cases, counterexamples,
   hidden assumptions, and each inference.
6. **Report assurance honestly:** symbolic computation, numerical evidence,
   informal derivation, and machine-checked proof are distinct assurance levels.

## Implemented in this foundation

- Immutable Pydantic contracts for a surface-independent mathematical frame.
- Explainable strategy proposals for decomposition, reduction, invariants,
  symmetry, induction, contradiction, construction, representation changes,
  extremal reasoning, counterexample search, and structural analogy.
- Fail-closed theorem matching against explicit domains and preconditions.
- Mandatory audit checklist and a machine-readable planning_only_not_a_solution
  assurance label.
- A proof-obligation dependency graph with unique IDs, known-dependency checks,
  deterministic topological ordering, cycle rejection, and evidence references
  required before an obligation can be marked discharged.
- Regression tests for different surface descriptions sharing the same
  declared structure, missing theorem conditions, domain mismatch, proof graph
  cycles and dependencies, evidence requirements, and prevention of solution
  overclaims.

## Deterministic execution boundary\n\nThe repository also contains a provider-independent first-order proof path: typed formula clausification, bounded resolution/factoring/equality/superposition, independent certificate replay, and bounded finite-model checking. Its import boundary is guarded by `tests/test_logic_core_provider_independence.py`. See [LOGIC_FIRST_EXECUTION.md](LOGIC_FIRST_EXECUTION.md) for the trust model and exact assurance semantics. This does not solve unrestricted natural-language input or establish general mathematical discovery.\n\n## Critical limitations

This is a deterministic planning and contract layer, not an autonomous
mathematician. It does not infer structural features from arbitrary prose,
prove theorems, discover new mathematics, execute Lean, or establish far
transfer performance. Those capabilities require model-backed decomposition,
a curated theorem graph with proof provenance, formal proof checking, and
sealed cross-domain evaluation. No performance or superiority claim is made.

## Next engineering gates

- Add a provenance-bearing theorem/lemma graph and versioned definitions.
- Connect the problem analyst to populate the frame, with uncertainty attached
  to every inferred feature.
- Connect the proof-obligation DAG to provider-backed proof decomposition and
  a Lean 4 adapter with checker-version evidence.
- Build sealed source/target problem pairs whose wording and domain differ but
  whose mathematical structure is controlled.
- Score theorem applicability, strategy choice, proof validity, counterexample
  discovery, abstention, and transfer separately.
- Run blind paired comparisons against baselines and retain raw artifacts.
