# Meta-Encoding Design — Popper Gate 1

**Status:** research design / no-go analysis. No Popper task has been generated or executed from this proposal. No adapter or equivalence claim is made.

**Parent specification:** `POPPER_ADAPTER_SPEC.md` and `POPPER_TRANSLATION_FEASIBILITY.md`.
**Pinned Popper target:** v5.0.1, commit `578a4e26a22006b9325fe819486242f7fafc3195`.

## 1. First correction: Prolog syntax is not a Popper constraint interface

A Prolog integrity constraint such as:

```prolog
:- world(W), satisfies_premises(W), counterexample(W, Rule).
```

is executable Prolog syntax in an appropriate Prolog program. It must not be assumed that placing it in a Popper bias file, BK file, or examples file makes it a constraint on Popper's hypothesis search. Popper's documented task contract separates ground positive/negative examples, BK, and bias declarations. Any use of additional Prolog mechanisms must be verified against the pinned Popper implementation and its actual parser/runtime.

Likewise, a variable named `World` or a predicate named `satisfies_premises/2` does not create universal quantification over all interpretations. The finite universe must be enumerated or represented by a proven complete symbolic encoding.

## 2. Finite source universe

For a domain of size n, a world is an arbitrary binary relation:

`E ⊆ D × D`

There are exactly `2^(n*n)` such worlds. Across the declared source bound n=1,2,3,4, the number of worlds is:

| n | Worlds |
|---:|---:|
| 1 | 2 |
| 2 | 16 |
| 3 | 512 |
| 4 | 65,536 |
| **Total** | **66,066** |

For a source candidate rule r, a counterexample is a pair (W, a) such that:

1. W satisfies every premise in the selected B/C/D theory for every assignment of each premise's variables;
2. assignment a makes every body atom of r true in W;
3. the same assignment makes the head of r false in W.

A candidate is bounded-valid iff no such pair exists in any world of the declared domains. This is a finite model-checking definition; it is not an unbounded first-order entailment theorem.

The frozen source candidate universe contains 56 alpha-canonical candidates per case. This finite size makes exhaustive checking feasible, but does not by itself make a Popper encoding equivalent.

## 3. Reified data model (representation proposal only)

A transparent meta-level representation could use facts with explicit world identifiers:

```prolog
domain(world_n3, 3).
edge(world_n3, 0, 1).
edge(world_n3, 1, 2).
```

Candidate rules would also be reified as data, not executed as ordinary object-level clauses:

```prolog
candidate(rule_001).
body_atom(rule_001, 1, x, y).
body_atom(rule_001, 2, y, z).
head_atom(rule_001, x, z).
```

Assignments and premise satisfaction could then be evaluated by a meta-interpreter over these records. This is a representation sketch only. It does not yet specify how Popper would discover a source candidate, how the no-counterexample condition would constrain learning, or how the encoding would prevent extra/missing candidates.

## 4. The label-leakage trap

The following design is rejected:

1. run the source checker on all 56 candidates;
2. emit `pos(valid_rule(...))` and `neg(valid_rule(...))` from those checker verdicts;
3. ask Popper to learn `valid_rule/1`;
4. report Popper's fit as independent discovery of B/C/D.

This merely trains Popper on the answer being evaluated. Even if it reproduces every label, it demonstrates supervised imitation of the checker, not an independent solution of the source discovery task.

The same objection applies if the reference accepted-rule sets B=1, C=0, D=5 are encoded in BK, examples, or hidden generated facts.

## 5. Three distinct experimental tracks

### Track A — checker imitation (not an adapter)

Popper learns a classifier from source-checker labels over reified candidate descriptions.

- Useful question: can Popper approximate or exactly memorize the bounded checker labels?
- Required disclosure: labels originate from the source checker.
- Scientific status: supervised checker imitation.
- It cannot be reported as independent B/C/D solving or semantic equivalence.

### Track B — finite exhaustive meta-model checking (not Popper discovery)

A standalone generator enumerates all 66,066 worlds, checks premise satisfaction and candidate counterexamples, and produces a complete finite certificate per candidate.

- Useful question: can the source semantics be independently recomputed and audited over the declared bound?
- Required disclosure: this is exhaustive finite model checking.
- Scientific status: source-side finite verification.
- Popper is unnecessary unless a separately justified learning subproblem is defined.

### Track C — counterexample-guided Popper search (research hypothesis)

A hybrid loop may ask Popper to propose hypotheses from the exact source grammar, then use the independent finite checker to find counterexample worlds and refine the search.

This is the only proposed track that might retain a meaningful discovery role for Popper without giving it the final labels in advance. However, no valid Popper encoding is established yet.

Before implementation, prove:

1. **Proposal completeness:** every one of the 56 source candidates is representable as an admitted Popper hypothesis.
2. **Proposal soundness:** every Popper hypothesis in scope maps to exactly one valid source candidate, modulo the declared alpha-equivalence.
3. **Counterexample correctness:** the external checker returns a counterexample iff the source candidate is not bounded-valid.
4. **Refinement correctness:** each counterexample excludes precisely the incompatible candidate hypotheses, without excluding any bounded-valid source candidate.
5. **Termination/completeness:** the finite search/refinement process terminates and either returns the complete accepted set or a sound explicit incomplete/error status.
6. **No oracle leakage:** no source verdict or accepted-rule list is supplied as a training label or BK fact.
7. **Minimality preservation:** strict body-minimality and source exclusions are applied exactly as in v2.3.1, not approximated by a generic shortest-program preference.
8. **Independent size-4 audit:** the size-4 recheck remains independently executed and separately reported.

A CEGIS loop that only finds some valid rules is not equivalent to a complete enumeration of the source reference set. Completeness over all 56 candidates must be demonstrated.

## 6. Core proof obligations

| Obligation | Evidence required | Current state |
|---|---|---|
| World-space completeness | Bijection or exhaustive enumeration proof for all worlds at n=1..4 | Open |
| Assignment completeness | Exact coverage of all assignments used by premises and candidate rules | Open |
| Premise preservation | Encoded premise true iff source premise true in each world | Open |
| Counterexample preservation | Encoded witness iff source counterexample exists | Open |
| Candidate grammar preservation | Exact mapping for all 56 candidates, no extras or omissions | Open |
| Popper operational compatibility | Demonstrated using pinned Popper parser/runtime, not assumed from Prolog syntax | Open |
| Search completeness | Proof that Popper-guided search cannot omit a source-valid candidate | Open |
| Minimality preservation | Exact source strict-body-minimality and exclusions | Open |
| No label leakage | Auditable provenance of every Popper input fact/example | Open |
| Size-4 independent check | Separate source-independent checker evidence | Open |

## 7. Admission protocol

No B/C/D Popper task may be generated until the proposal passes a static audit:

- all input facts have provenance and a declared generator;
- no input fact encodes a source verdict;
- every source candidate has a round-trip representation;
- every Popper-admitted hypothesis maps back into the source grammar;
- the pinned Popper parser accepts the exact files used;
- counterexample and refinement behavior is independently tested;
- the complete finite accepted set is recoverable, not just one best-scoring hypothesis.

If any item fails or remains unproved, the adapter result remains `not_comparable`. Runtime failure is `execution_error`, not a semantic verdict.

## 8. Current decision

**Decision: do not implement the adapter yet.**

The reified world/candidate representation is a plausible data model, not a proven Popper translation. Track A is permitted only as a clearly labelled imitation experiment. Track B can strengthen source-side finite verification but is not a Popper comparison. Track C is the research path to investigate, subject to the proof obligations above.

No Popper B/C/D run, semantic equivalence, or comparative performance result is claimed by this document.
