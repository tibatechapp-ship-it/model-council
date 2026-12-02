# Track C — Domain-2 Audit and Restart-Loop Gate

**Status:** source-side audit harness added; Popper restart loop not implemented or executed.
**Parent:** POPPER_META_ENCODING_DESIGN.md
**Pinned learner:** Popper v5.0.1, commit 578a4e26a22006b9325fe819486242f7fafc3195.

## 1. Keep the two finite spaces separate

This experiment deliberately keeps distinct:

- **16 worlds:** all binary relations on a two-element domain, because there are 2^(2×2)=16 interpretations.
- **56 candidates:** the frozen alpha-canonical source grammar for E/2 rules with one or two body atoms over variables x/y/z. This count is independent of the domain size.

The audit checks every candidate in the frozen grammar against the 16-world domain. A candidate is valid_bounded only after all 16 worlds have been exhausted. An invalid_bounded candidate may stop as soon as a concrete countermodel is found; the witness is retained.

## 2. Implemented source-side harness

Files:

- benchmarks/popper_adapter/domain2_candidate_audit.py
- tests/test_popper_domain2_candidate_audit.py

The harness:

1. reconstructs the 56 alpha-canonical candidates from the declared grammar;
2. checks each candidate separately for B, C, and D at domain size 2;
3. emits a stable candidate ID, bounded verdict, worlds examined, and countermodel when found;
4. records explicitly that Popper was not invoked and checker verdicts were not supplied to Popper.

This is Track B-style source-side finite auditing, and a prerequisite for Track C. It is not a Popper result, not a complete B/C/D source-bound result (the declared source bounds are 1–3 plus an independent size-4 audit), and not an unbounded proof.

Run locally with:

~~~bash
python -m benchmarks.popper_adapter.domain2_candidate_audit --case B --case C --case D --output domain2-audit.json
pytest -q tests/test_popper_domain2_candidate_audit.py
~~~

These commands are instructions; do not interpret them as evidence that they have already run in CI.

## 3. Restart-loop semantics: a countermodel is not automatically a Popper example

A countermodel contains a whole interpretation (the edge relation) and a variable assignment. Popper's ordinary positive/negative examples are ground tuples for a learned target predicate. Converting the former into the latter is not semantics-preserving by default.

In particular, adding a negative target tuple may exclude hypotheses for reasons unrelated to the specific source candidate/countermodel pair. That would be an unsound refinement.

The candidate restart loop may proceed only if the bridge can encode a candidate-specific nogood whose meaning is:

> Exclude this exact source candidate if and only if the independent checker has produced a valid countermodel for it.

The nogood must be generated from the candidate's canonical representation and witness provenance, not from a source valid label or accepted-rule list. The Popper bias parser/runtime must accept the generated constraint, and a round-trip audit must prove that it excludes precisely that candidate modulo alpha-equivalence.

A regenerated bias file followed by a fresh Popper process is therefore a restart-based refinement protocol, not an in-process interactive callback. Each round must record hashes of the task files, Popper version/commit, candidate mapping, countermodel, generated nogood, and process result.

## 4. Completeness is set equality, not one matching answer

Finding one valid candidate does not establish completeness. For each case, Track C must eventually demonstrate:

~~~text
Popper-proposed source candidates
  == all 56 candidates in the frozen source grammar
~~~

and, after external checking/refinement:

~~~text
returned accepted set
  == independently audited bounded-valid set
~~~

The exhaustive audit is a test oracle used after the learner run, not a source of labels or accepted candidates supplied to Popper. If Popper cannot enumerate the full grammar or the restart nogood cannot preserve the candidate set, report incomplete or not_comparable; do not patch the result using the audit's accepted set.

## 5. Admission gates before a Popper run

- [ ] All 56 candidates have a unique canonical source representation.
- [ ] Every Popper hypothesis maps to exactly one source candidate.
- [ ] Every source candidate is reachable by Popper under the frozen bias.
- [ ] Countermodels are independently reproducible.
- [ ] Countermodel-to-nogood mapping is candidate-specific and sound.
- [ ] A generated nogood excludes no other candidate.
- [ ] Restarted Popper runs do not receive source verdict labels.
- [ ] Search termination and full candidate coverage are demonstrated.
- [ ] The 1–3 primary and independent size-4 checks remain separate.
- [ ] B/C/D source reference reconstruction, including strict minimality, is unchanged.

Until these gates pass, Track C remains a research hypothesis. The new harness does not authorize generating or running B/C/D Popper tasks.
