# Popper Honest Adapter — Specification v0.1

**Status:** specification and fixture only. No B/C/D adapter is implemented. No semantic-equivalence claim is made.

**Baseline:** MODEL-COUNCIL CEGIS v2.3.1 source model and Popper v5.0.1 (upstream commit `578a4e26a22006b9325fe819486242f7fafc3195`).

## 1. Purpose and non-goals

This document defines the source task that any future adapter must preserve and the admission gate for comparing it with Popper. It deliberately does not prescribe a lossy translation.

The Popper smoke run proves that the pinned upstream installation and one upstream example execute in CI. It does not prove that Popper can express the MODEL-COUNCIL B/C/D task.

Non-goals for this stage:

- implementing a translator or invoking Popper on B/C/D;
- treating a finite set of labelled examples as equivalent to universal rule validity;
- claiming theorem proving, unbounded soundness, or Popper superiority;
- modifying the pinned CEGIS v1/v2.1/v2.2 reference implementations.

## 2. Source task: what B, C, and D mean

The source language is a single binary relation `E/2`. A rule is represented as a pair `(body, head)`, where the body is a finite tuple of positive `E/2` atoms and the head is one positive `E/2` atom. Variables are drawn from `x,y,z`.

The three development problems are premise theories, not positive/negative examples:

| Case | Premise theory | Meaning |
|---|---|---|
| B | `E(x,y) ∧ E(y,z) → E(x,z)` | transitivity |
| C | `E(x,y) → E(y,x)` | symmetry |
| D | `E(x,y) ∧ E(y,z) → E(z,x)` | cyclic implication |

For a domain of size (n), an interpretation is an arbitrary binary relation (E \subseteq D \times D). A model of a premise theory is an interpretation in which the premise holds for every assignment of its variables.

A candidate rule is *bounded-sound at the source bound* when no counterexample assignment exists in any enumerated model of the premise theory for domain sizes 1, 2, or 3. The v2.3.1 reference construction then rechecks candidates using the second implementation at domain size 4. This is bounded evidence, not an unbounded proof.

The candidate search used by the source prototype is restricted: positive relational atoms only; one binary predicate; body size 1–2; one binary head; variables from `x,y,z`; duplicate body atoms excluded by combination enumeration; rules alpha-canonicalized under permutations of those variable names; the exact premise and rules whose head is already in the body are excluded from the reported minimal set. Minimality is relative to the source search space and bounded model set.

The B/C/D development report records bounded-reference sizes B=1, C=0, D=5. In particular, C's empty reference means recall is undefined; it is not a successful zero-error result and must not be converted into an all-negative Popper dataset.

## 3. Popper's input contract

Popper v5.0.1 is an inductive logic programming system. Its problem input consists of:

1. positive and negative ground examples of a target predicate;
2. background knowledge (BK);
3. a bias file defining the hypothesis language, including head/body predicates and constraints such as maximum variables/body size.

These roles are semantically distinct:

- examples label target instances;
- BK supplies relations available to candidate clauses;
- bias restricts which clauses Popper may consider.

A source premise such as transitivity is a universally quantified constraint on every interpretation of (E). It is not itself a positive ground example, a negative ground example, or ordinary extensional BK data.

## 4. Current translation decision

**Direct B/C/D translation status: `not_comparable`.**

No direct mapping is admitted at v0.1. A translation that turns the source premises into a finite list of `pos/1` and `neg/1` facts would change the task unless completeness of that labelled dataset and preservation of the source universal quantification were proved.

Likewise, placing a precomputed bounded-reference rule list into BK or examples would leak the answer being measured and would turn Popper into a learner over labels already computed by the source oracle. Such a run would not compare the original discovery tasks.

A future proposal may introduce an explicitly named *reformulated task*, but it must not be called an equivalent adapter until the gates below pass.

## 5. Required equivalence contract

For a proposed translation (T), define:

- (S): the source candidate-rule grammar and bounded semantics;
- (P=T(S)): the Popper task;
- (M_S): the source candidate interpretations admitted by (S);
- (M_P): the Popper hypotheses admitted by (P);
- (\phi): the declared correspondence between source rules and Popper hypotheses.

The adapter may return `equivalent` only after both directions are established over the declared shared scope:

1. **Source-to-Popper:** every source candidate accepted by the source semantics maps to a Popper hypothesis with the same meaning under (\phi).
2. **Popper-to-source:** every Popper hypothesis admitted in the comparison scope maps back to a valid source candidate with the same meaning.
3. **Verdict preservation:** for every candidate in the shared grammar, source bounded validity and the translated task's verdict agree.
4. **Search-space preservation:** no additional predicates, constants, function symbols, negation, recursion, or variable patterns are silently introduced or removed.
5. **Bound preservation:** domain sizes, quantification, and the size-4 independent recheck are explicitly represented or explicitly excluded from the claim.

Passing only a finite sample test is not a proof of these universal obligations. The report must state whether each obligation is proven, exhaustively checked over a finite declared universe, or still open.

## 6. Required result states

- `equivalent`: all required equivalence obligations pass for the declared scope, with reproducible evidence.
- `not_comparable`: a faithful mapping is unavailable, or a required equivalence obligation remains unproved.
- `invalid`: the source input is malformed or violates the source grammar.
- `execution_error`: the adapter/runtime failed; this is not a semantic verdict.

No fallback may silently coerce `not_comparable` into a Popper task.

## 7. Test plan — required before implementation

### Parsing and source-model tests

- Parse B, C, and D into the exact premise ASTs in the fixture.
- Reject unknown predicates, wrong arity, free/undeclared variables, empty premise lists, malformed atoms, and unsupported syntax as `invalid`.
- Confirm alpha-renaming of x/y/z leaves canonical source rules unchanged.
- Confirm body order normalization does not change rule identity, while preserving repeated-variable structure such as `E(x,x)`.
- Check the source model oracle against hand-constructed countermodels and satisfying interpretations.

### Semantic tests

- For each candidate rule, independently test whether there is an assignment satisfying every body atom while falsifying the head.
- Verify premise models independently from candidate-rule checks.
- Test both directions of verdict preservation over an exhaustive, explicitly bounded candidate universe before claiming finite-scope equivalence.
- Include counterexamples where a rule passes sizes 1–3 but fails at size 4; this guards against accidentally upgrading bounded evidence to a theorem.
- Keep the second checker cost and results separate from primary-verifier cost.

### Popper contract tests

- Verify generated examples, BK, and bias have distinct, correct roles.
- Verify all generated predicate arities, variable limits, and body limits match the declared source grammar.
- Verify that no precomputed source answer/reference set is smuggled into BK or examples.
- Verify empty positive/negative sets are handled explicitly; C's empty bounded reference must remain `not_comparable` unless a valid task encoding is independently established.
- Round-trip every admitted source rule through the proposed mapping and inverse mapping.
- Require Popper's returned hypothesis set to be checked by the source verifier and the independent checker; Popper output alone is not an acceptance certificate.

### Failure and boundary tests

- Empty body, empty head, duplicate body atom, head-in-body, unsupported literal, unsupported predicate, wrong arity, and out-of-grammar variables.
- Empty bounded reference (C).
- No Popper solution, multiple solutions, timeout, malformed output, and process failure.
- Any semantic mismatch must produce `not_comparable` or a failing test, never a best-effort conversion.

## 8. Fair-comparison requirements after equivalence

Only after equivalence admission:

- use the same frozen B/C/D source definitions and the same development/holdout separation;
- pin Popper tag and resolved commit;
- use matched, predeclared resource budgets and report wall time, CPU/memory where available, search work, and verifier work separately;
- preserve the source verifier and independent checker as external acceptance gates;
- report all seeds, incomplete runs, timeouts, and negative results;
- keep E/F/G holdout definitions sealed and unused for adapter design/tuning;
- retain the prior v2.3.1 simulated-proposer report as historical evidence, not as a Popper baseline.

## 9. Current decision record

| Item | State |
|---|---|
| Popper v5.0.1 upstream smoke | passed in CI Run 46763888119 |
| Source B/C/D semantics recovered | documented above from v2.3.1 and its pinned source model |
| Direct B/C/D translation | `not_comparable` |
| Adapter implementation | not started |
| Bidirectional equivalence tests | not implemented |
| Comparative benchmark | not started |

This specification is intentionally conservative. It authorizes work on a proof-preserving mapping proposal and its tests; it does not authorize comparative performance claims.


## 10. Finite-model semantic checker — implementation status

The independent checker is introduced at
`benchmarks/popper_adapter/semantic_checker.py`, with adversarial tests in
`tests/test_popper_semantic_checker.py`.

Its contract is deliberately narrower than general first-order logic:

- one binary relation E/2;
- positive Horn rules only;
- one or two body atoms and exactly one head atom;
- variables x, y, z, universally quantified over every assignment;
- no constants, function symbols, negation, or additional predicates;
- duplicate body atoms are rejected to match the frozen candidate-generation grammar;
- non-empty domains, with a hard maximum domain size of 4.

The primary check enumerates every interpretation for domain sizes 1, 2, and 3
(2 + 16 + 512 = 530 interpretations for the empty-premise test case).
The independent recheck enumerates all 65,536 interpretations at domain size 4
and is reported separately. A counterexample returns the full E relation and
the variable assignment that satisfies the body while falsifying the head.

### Vacuous truth boundary

For this exact fragment, the empty relation is a model of every accepted
premise rule: each rule body has at least one positive E atom, so every body
is false in the empty relation. Consequently, an unsatisfiable premise theory
cannot occur while the language remains restricted to positive rules with
non-empty bodies. The checker documents this fact rather than adding an
unreachable vacuity branch. If the language later admits facts, empty bodies,
negation, or other constraints, satisfiability and vacuity must be revisited.

The checker returns `valid_bounded` only for the explicitly enumerated domain
sizes; it is not an unbounded proof. Unsupported terms return
`not_comparable`; malformed or out-of-grammar rules return `invalid`.
The implementation is not a Popper adapter and does not alter the current
B/C/D translation decision of `not_comparable`.

**Verification status:** implementation and tests are committed to the PR
branch; CI execution is pending. No test-pass claim is made until the new
workflow run completes.


## 11. B/C/D bounded-reference equivalence audit

The next gate is implemented in `tests/test_popper_semantic_equivalence.py`.
It reconstructs the exact finite candidate universe used by the v2.3.1
reference procedure:

- 9 ordered E/2 atoms over x/y/z;
- body sizes 1 and 2, selected without replacement;
- every head atom except an atom already in the body;
- alpha-canonicalization under all six permutations of x/y/z;
- duplicate canonical rules removed, yielding 56 candidates.

The primary verdict comparison uses the assignment-enumeration semantics of
the pinned v1 implementation `council_cegis_demo.py`
(SHA-256 `452586f152e8346a02f2286e2cc673080d3222be393fc89d272faa0d6f566fea`).
The independent size-4 comparison uses the edge-driven JOIN semantics of the
pinned second verifier `independent_check.py`
(SHA-256 `a3d0e8d066edcae0ba42e902179e168e64a933216f000b4d65e81baa0692fa45`).

For each of B, C, and D, tests compare both verdict directions over all 56
canonical candidates at sizes 1–3 and separately at size 4. They then rebuild
the v2.3.1 bounded-reference set: primary-sound candidates, strict
body-minimality, exclusion of premise rules and head-in-body rules, followed
by the independent size-4 audit. The checker-derived reference must match
the reconstructed v2.3.1 reference exactly.

The empty body is used only internally when testing strict body minimality;
it remains invalid as a submitted candidate rule. This preserves the original
v2.3.1 search grammar while correctly checking whether a smaller body would
already entail the head.

Expected reference cardinalities, from the preserved v2.3.1 artifacts:
B=1, C=0, D=5. C's recall remains undefined because its reference is empty.

This gate establishes finite-scope semantic agreement between two bounded
implementations over the declared candidate universe. It does not prove
unbounded logical equivalence, does not prove a Popper encoding, and does not
change the direct Popper translation decision from `not_comparable`.

### Verification result

The first equivalence-test attempt exposed a test-harness error: proper
sub-body minimality was checked against all interpretations rather than only
models of the premise theory. The C case consequently returned seven
incorrect minimal candidates instead of the pinned reference's empty set.
The test was corrected to restrict subset checks to the already enumerated
premise models.

The corrected implementation passed CI Run #885 at commit
`2853c9d0e4fd7204f80770cb5503090c93072a21`:

- 580 tests passed on each of Python 3.11, 3.12, 3.13, 3.14, and 3.15;
- all seven workflow jobs passed, including dependency audit and benchmark smoke;
- all 56 candidate verdicts per problem agreed at primary sizes 1–3;
- all 56 candidate verdicts per problem agreed at the independent size-4 bound;
- reconstructed bounded-reference sets matched exactly: B=1, C=0, D=5.

This closes the finite-scope checker-versus-v2.3.1 equivalence gate for the
declared candidate grammar and bounds. It does not establish unbounded
validity, Popper task equivalence, or comparative performance.


## 12. Confirmed obstruction: the frozen one-clause E/2 candidates are outside gen_rec's complete-program grammar

A source-level audit of the pinned Popper commit
`578a4e26a22006b9325fe819486242f7fafc3195` confirms a representation
obstruction; this is stronger than the earlier unverified concern about
predicate identity.

Pinned source identities:

- `popper/lp/alan-old.pl`: Git blob
  `d678aa95fd27b291d79d03ec92fb5a14e951a641`.
- `popper/gen_rec.py`: Git blob
  `767150275d5218271676d8b42bf12139fbeeca7b`.
- `popper/util.py`: Git blob
  `5e09b99b9c9b65fffd0ff4d65c324b4dda9dc9c5`.

The frozen 56-candidate source universe consists exclusively of complete
one-clause rules whose head predicate is `E/2` and whose one or two body
atoms also use `E/2`.

The pinned recursive encoding imposes all of the following:

1. Rule 0 is the base clause. Its body-generation rule at
   `popper/lp/alan-old.pl` excludes every `head_pred(P,A)` from the body.
   With `head_pred(E,2)`, this forbids `E/2` in the base-clause body.
2. A recursive clause is recognized when its head predicate/arity occurs in
   its body (`recursive_clause/3`).
3. A recursive clause must contain more than one body literal; a one-literal
   recursive clause is forbidden.
4. A recursive clause requires a corresponding base clause with the same
   head predicate/arity.
5. `Settings` selects a two-clause search when recursion is enabled, and
   `load_generator` then selects `popper.gen_rec.Generator`.

Consequences for the frozen source candidates:

- A one-body-atom candidate `E(...) :- E(...)` cannot be the base clause
  (rule 0 excludes E/2) and cannot be the recursive clause (recursive clauses
  with body size 1 are forbidden).
- A two-body-atom candidate may have the syntactic shape of a recursive
  clause, but it cannot be a complete Popper hypothesis by itself: the
  encoding also requires a separate base clause. That extra clause is not in
  the one-clause source candidate and changes the hypothesis/program being
  compared.
- Therefore none of the 56 frozen one-clause candidates has a direct
  one-to-one representation as a complete hypothesis in this pinned
  `gen_rec` task grammar.

This is a source-level grammar conclusion, not a runtime benchmark and not
evidence that Popper cannot solve a reformulated task. It does not rule out a
different encoding, a task reformulation, or a correspondence between a
source rule and a multi-clause Popper program. Any such proposal must define
and prove its forward and inverse mapping, including how the additional base
clause is represented without changing the source semantics.

**Decision:** direct B/C/D translation remains `not_comparable`. Do not run
or report a matched B/C/D comparison using the current one-clause candidate
universe and the pinned recursive generator as though they were equivalent.
The next work item is a formally specified representation proposal, followed
by soundness, completeness, and bidirectional candidate-preservation tests.


## 13. Candidate reformulation: world-indexed finite ILP task (proposal only)

The confirmed `gen_rec` obstruction rules out the current direct one-clause
mapping, but it does not rule out a separately named finite-bound reformulation.
One candidate is to turn each finite model of the premise theory into an
isolated world in a standard non-recursive ILP task.

### Proposed construction

For each declared domain size d in {1,2,3}, enumerate every binary relation
R on that domain that satisfies the selected premise theory. Give every
(domain size, relation) pair a unique world constant W. Use node constants
that are distinct across domain sizes.

For each world W:

- put `edge(W,a,b)` in BK exactly when (a,b) belongs to R;
- add `target(W,a,b)` as a **negative** example exactly when (a,b) does
  not belong to R;
- do **not** label every present pair in every world as positive. The source
  task is implication (body entails head), not equality between the body
  relation and E. A candidate may be valid while failing to derive some
  already-present E pairs whose body is false.

Use one distinguished complete-relation world (for example, the size-3
domain with every ordered pair in E) as the positive anchor: add positive
examples for every ordered pair in that world only. The complete relation is
always a model of each positive Horn premise theory, and every non-empty
source body is true there for every assignment. Consequently every
well-formed source candidate covers every positive anchor. In all other
worlds, absent E pairs are negative examples and present E pairs remain
unlabelled.

This one-sided labelling is essential. It makes a candidate fail exactly
when its body matches a negative example in some premise model, while the
complete-relation anchor prevents the learner from accepting the empty
hypothesis. It avoids imposing the stronger and incorrect requirement that a
candidate must derive every true E pair in every model.

A source rule

`E(t1,t2) :- E(s1,s2), ...`

would map to

`target(W,t1,t2) :- edge(W,s1,s2), ...`

where the same W variable is used in the head and every body atom. The source
variables map only to node variables. The intended bias is a single target
clause, `head_pred(target,3)`, `body_pred(edge,3)`, body size 1–2, and typed
arguments `target(world,node,node)` and `edge(world,node,node)`. With the
head's first argument at variable index 0, a `bad_body` constraint can
require the first argument of every `edge/3` body literal to be that same
variable. This is intended to prevent cross-world joins. The task is
non-recursive; it does not use the blocked `gen_rec` encoding.

The diagonal-head task uses `head_pred(target_diag,2)` and
`body_pred(edge_diag,2)` for `E(x,x)), while the distinct-head task uses
`target/3` and `edge/3`. The corresponding world/node types and same-W
constraint apply to both task variants. Both tasks must declare
`non_datalog.` in the bias; the reason is made explicit below.

### Why the positive examples are anchor-only

For a mapped clause, covering a negative example `target(W,a,b)` means
there exists an assignment to its body-only node variables for which all
mapped `edge`/`edge_diag` atoms hold while (a,b) is absent from E in that
same world. This is exactly a counterexample assignment to the source
implication. Conversely, every source counterexample produces a covered
negative example because all absent pairs are labelled negative.

The source implication does not require a candidate to derive every pair
already in E. Labelling all present pairs as positive in every world would
incorrectly impose that extra coverage condition. The complete-relation
positive anchor is safe because every body atom is true in that world, so
every candidate in the non-empty-body grammar covers every anchor. The
implementation must test both directions of this argument against Popper's
actual example semantics.

### Required non-Datalog safety relaxation

The source candidate semantics universally quantifies over every variable
appearing in either the body or the head. It does not require every head
variable to occur in the body. An exhaustive count over the frozen
56-candidate universe finds **25 candidates** with at least one head variable
absent from the body. The finite checker confirms this interpretation by
enumerating assignments over the union of body and head variables.

Pinned Popper's `alan-old.pl` has a Datalog-safety constraint requiring each
head variable to occur in the body unless the `non_datalog.` flag is enabled.
Therefore both proposed world-indexed task variants must include
`non_datalog.`; otherwise the encoding silently drops part of the 56-rule
source grammar and fails completeness.

The world index W is present in the head and every body atom. It therefore
anchors every body-only node variable through a body literal that also
contains the head variable W, satisfying the encoding's separate connectedness
requirement. The `non_datalog.` flag is needed for the source node variables
that are head-only; it is not permission to omit W or to allow cross-world
joins.

This is a source/encoding analysis, not yet a parser or runtime verification.
The pinned Popper task must still be generated and checked to confirm that
`non_datalog.` has exactly the intended effect and that all 56 candidates
remain representable with no additional out-of-grammar hypotheses.

### Required exclusion of source head-in-body candidates

The source candidate universe omits a rule whenever its head atom is already
one of its body atoms. In the world-indexed task, the head predicate is
`target` (or `target_diag`) while the body predicates are `edge` and
`edge_diag`. Because these predicate names differ, Popper's ordinary
head-predicate/body-predicate checks cannot detect the source identity rule.

The bias must therefore explicitly forbid the exact mapped identity body
pattern in each task:

- distinct head: forbid `edge(W,X,Y)` when the head is
  `target(W,X,Y)`;
- diagonal head: forbid `edge_diag(W,X)` when the head is
  `target_diag(W,X)`.

This is a grammar-preservation condition, not merely a preference for smaller
hypotheses. The exact `bad_body/3` fact syntax and its interaction with the
pinned parser must be validated against Popper v5.0.1. Until that test passes,
the proposal has not established that it admits exactly the source candidate
universe.

### Preserve the source reference filters after enumeration

The raw 56-candidate universe and the reported v2.3.1 reference set are not
the same object. The exact premise rule for B, C, or D can itself be a
bounded-valid candidate, but the source reference procedure excludes that
premise rule from the reported minimal set. It also applies strict
proper-subbody minimality over models of the premise theory, followed by the
independent domain-4 recheck.

Accordingly, a future Popper experiment must first enumerate and map the
complete candidate set, then apply those same source-side reporting filters
to the mapped candidates. A perfect Popper solution is not itself a
reference-set result, and the learner must not be allowed to stop before the
full candidate universe has been accounted for. The final reconstructed sets
must still match B=1, C=0, D=5, with C's recall undefined. This filtering and
reconstruction step has not been implemented for the world-indexed proposal.

### Semantic claim this proposal aims to establish

For the finite domain set {1,2,3}, a mapped clause covers every positive
example and no negative example exactly when its source rule is true under
every assignment in every enumerated model of the premise theory over those
domains. This is a finite-bound statement only. It does not establish
unbounded entailment and does not by itself reproduce the v2.3.1 size-4
independent filter.

### Open obligations — not yet implemented or verified

1. Implement deterministic world enumeration from the premise AST, with
   unique world IDs and domain-qualified node IDs.
2. Prove the one-sided example construction: every absent pair in every
   premise world is negative, present pairs outside the complete-relation
   anchor are unlabelled, and every candidate covers every positive anchor.
   Prove the negative-example coverage relation is equivalent to a source
   counterexample in both directions.
3. Test world isolation adversarially, including clauses that try to join
   facts from different worlds. The bias must force the same world variable
   in head and body; post-hoc filtering alone is not an adequate search-space
   proof.
4. Prove the typed bias admits every mapped source candidate and no
   out-of-grammar node-variable pattern. Include `non_datalog.` to retain
   head-only source variables, verify W still anchors every body-only node
   variable, and keep the maximum of three source node variables plus the
   world variable explicit.
5. Verify the pinned Popper parser accepts the proposed bias and that
   `gen_norec` enumerates the mapped candidate grammar without silently
   dropping candidates.
6. Explicitly exclude the mapped head-in-body identity pattern in both
   distinct-head and diagonal-head tasks; validate the exact bias constraint
   syntax against the pinned parser.
7. Establish a reproducible way to enumerate **all** accepted hypotheses.
   A single perfect Popper solution is insufficient to reconstruct all
   56 source-candidate verdicts. Do not assume `all_opt` or BANISH supplies
   exhaustive enumeration without a direct test.
8. Compare every mapped candidate in both directions against the independent
   finite-model checker at sizes 1–3, then apply the independent size-4
   audit separately to reproduce the v2.3.1 reference set.
9. Keep C's empty reference explicit. No positive-solution result must not
   be confused with an empty, untested, or failed run.
10. After exhaustive enumeration, apply the exact v2.3.1 reporting filters:
    exclude the premise rule, perform strict proper-subbody minimality over
    premise models, and run the independent size-4 recheck. Reconstruct
    B=1, C=0, D=5 exactly.

This proposal is a potentially faithful encoding of the **bounded** source
semantics, not an implementation, a passing equivalence test, or a Popper
benchmark. It must be tracked under a distinct reformulation label. Until
all obligations pass, direct B/C/D translation remains `not_comparable`.


### Important grammar correction: repeated-variable atoms

The first sketch above is not yet complete for the frozen 56-rule grammar.
The pinned `gen_norec.py` (blob
`baf3388235dac84afe1eecf828b06f77fc6eb8d4`) constructs argument tuples
with `permutations(range(max_vars), arity)`. These tuples contain no repeated
variable index. Its head variables are likewise initialized as distinct
positions. Therefore the direct `edge/3` / `target/3` sketch cannot represent
source atoms such as `E(x,x)`, nor source heads with repeated variables.

A refined *proposal* is to split the finite ILP reformulation by the source
head's syntactic equality pattern:

- For a distinct-variable head `E(x,y)`, use
  `target(W,X,Y)` with positive/negative labels for all ordered pairs,
  including ground cases where X and Y happen to denote the same node.
- For a diagonal head `E(x,x)`, use `target_diag(W,X)` with labels for
  diagonal relation membership.
- Map a distinct-variable body atom `E(x,y)` to `edge(W,X,Y)`.
- Map a repeated-variable body atom `E(x,x)` to `edge_diag(W,X)`, with
  `edge_diag(W,X)` populated exactly when `edge(W,X,X)` is present in that
  world.
- Run separate typed, non-recursive Popper tasks for the two head patterns.
  In each task, a world-index constraint must bind every body literal to the
  same W variable as the head.

This split appears capable of representing both syntactic equality patterns
without requiring repeated argument variables inside Popper literals. It is
still only a design hypothesis. The implementation must prove that it
preserves every alpha-canonical source candidate, including cases where
variables repeat across atoms, and that the union of the two task outputs
maps bijectively to the original 56-candidate universe. It must also test
that ground assignments with equal node values remain represented in the
distinct-variable-head task. No such implementation or proof currently
exists.

## 14. Recursive-generator BANISH diagnostic — completed synthetic gate

The earlier successful diagnostic at Run #977 was not a recursive-generator test: its artifact identified `popper.gen_norec`, `recursion_enabled=false`, and `max_rules=1`. That result is superseded for the recursive-generator question.

The harness was corrected in commits `0d35e520702db0da73ceab5fb71616cd88da1342` and `32db8f9d112d14be68b40a4f403fc3f5494f5c9d`:

- The synthetic bias explicitly declares `enable_recursion.`, `head_pred(target,2)`, and both `body_pred(edge,2)` and `body_pred(target,2)`.
- The harness fails closed unless `Settings` reports recursion enabled, `max_rules=2`, `single_solve=false`, and `load_generator` returns `popper.gen_rec.Generator`.
- It selects a two-clause program containing a recursive clause rather than assuming the first generated program is recursive.
- It injects BANISH while the iterator is suspended at that target and drains the same iterator.

Run [#978](https://github.com/tibatechapp-ship-it/model-council/actions/runs/46803301890) completed successfully across all nine CI jobs on commit `32db8f9d112d14be68b40a4f403fc3f5494f5c9d`.

The preserved artifact [popper-banish-generator-diagnostic](https://github.com/tibatechapp-ship-it/model-council/actions/runs/46803301890/artifacts/15568040554) records:

- `generator_module=popper.gen_rec`, `recursion_enabled=true`, `max_rules=2`, `single_solve=false`;
- 135 unique baseline programs;
- selected recursive target at index 15:
  `target(V0,V1):- edge(V1,V0),target(V0,V2).\ntarget(V0,V1):- edge(V0,V1).`;
- 134 unique programs after injection;
- exactly one removed target, zero unexpected additions/removals;
- `banish_injected_while_solve_iterator_suspended=true` and `same_iterator_consumed_after_injection=true`.

The direct constraint-builder suite still reports **5 passed, 1 xfailed**. The strict xfail is the pinned upstream seen-recursive-handle defect: when the recursive handle is already in `seen_handles`, `build_banish_constraint` appends the recursive-half constraint to `bases` rather than `recs`. The synthetic run above exercises a recursive program with fresh handles; it does not cover that seen-handle branch. This upstream defect remains open and must not be described as fixed.

**Scope boundary:** this is a successful synthetic generator-level test of the recursive path. It does not exercise `Tester`, `examples.pl`, `get_bk_cons()`, or the full `popper(settings)` lifecycle; it does not prove the 56-candidate B/C/D mapping, candidate-specific nogood preservation, or Popper task equivalence. Direct B/C/D translation remains `not_comparable`.
