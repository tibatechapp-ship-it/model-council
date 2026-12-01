# Counterexample-guided relational Horn refinement

## Protocol

This stage adds a bounded CEGIS loop with three separated data roles:

1. **Training contexts** generate candidates and provide independently replayed
   support proofs.
2. **Refinement contexts** are a dedicated development set. Only a verified
   finite countermodel here can seed a refinement.
3. **Blind holdout contexts** are evaluated after refinement. They never select
   a parent, add a body atom, rank a candidate, or create a refinement trace.

The first pass searches one-atom rules. For each verified counterexample, the
second pass searches the existing two-atom grammar. A descendant is retained
only when it preserves the seed head, contains the seed body atom plus an
additional body atom, has verified training support, and is independently
proved in every refinement context. A bounded-search unknown is not accepted.

Before a candidate atom can block a seed counterexample, the CEGIS stage
replays the first-order query, checks the finite-model certificate, matches its
digest to the recorded evidence, and reconstructs the assignment for the
original rule variables through standardized-binder and Skolem provenance.
It then checks the seed body is true and seed head false at that assignment.
The added atom is accepted as a blocker only if its interpretation is false
at that same witness.

Each trace records the parent digest, verified countermodel digest, refinement
context, added body atom, refined-rule digest, witness assignment, and domain
size. The report's verified-counterexample count counts replayed witness/context
pairs, not merely candidate seeds. The result is deterministic and includes a
digest of all three context partitions and configured budgets.

## Blind evaluation

The final evaluation call receives refinement and blind contexts together, but
candidate generation still uses training contexts only. Results are separated
by context ID. Returned candidates retain only blind evidence; refinement
evidence is used only for the selection decision. Blind evidence cannot alter
the candidate set or refinement traces.

## Limits

This is a first executable, witness-grounded refinement operator, not
unrestricted CEGIS. It adds one relational body atom within the existing
maximum-two-atom grammar. Witness reconstruction is deliberately conservative:
it currently requires the original rule variables to map through available
zero-arity Skolem interpretations. Dependent Skolem functions and more general
witness extraction are not handled and are skipped rather than guessed.

It does not synthesize new predicate symbols, equality guards, function terms,
or arbitrary rewrites. No novelty claim follows. Finite-model and resolution
budgets still apply; unknown remains inconclusive.


## Solver-work accounting

The reports expose training support-minimization work separately from the
candidate-level training entailment-check count. For every entailment attempt
inside greedy support minimization, the accounting records:

- resolution-search steps generated;
- finite interpretations examined by model search;
- clause-assignment checks performed while searching candidate models;
- clause-assignment checks performed by the independent model verifier.

These values are accumulated across the initial support proof and each
premise-removal attempt, including attempts that do not establish a support.
They are reported as distinct primitive counters and must not be summed into
a single "total work" score. The model-search counters distinguish candidate
interpretations from assignment checks; verifier checks are a separate pass.

Counterexample replay counters include every replay attempt with a matching recorded
refinement witness candidate, including attempts that fail to produce an extractable
witness or whose replayed certificate digest does not match. They distinguish
resolution steps, candidate-model interpretations, model-search assignment checks,
and independent model-verifier assignment checks. The legacy
`counterexample_replay_model_assignment_checks` report field is specifically the
independent verifier count; benchmark output labels it accordingly.

Candidate-generation work is now reported separately. The unguided induction
path records atom templates, body combinations considered, disconnected body
combinations rejected, body/head pairs considered, and valid candidate shapes
emitted. CEGIS additionally records its seed grammar counts and the guided
extension attempts, structural rejections, witness/atom checks, witness-blocked
attempts, and unique guided shapes. These are deterministic operation counts,
not estimates of CPU cycles or interchangeable units of solver work.

Clausification now exposes expression nodes visited, recursive CNF conversion
calls, Cartesian clause-pair distribution attempts, normalization calls, and
final clause/literal counts. These counters are propagated through entailment,
support minimization, Horn induction, and the benchmark. They describe explicit
algorithmic operations; they do not claim to measure allocator activity or
machine instructions.

The resolution search now also counts binary-resolution term-unification
attempts, subsumption matcher calls, and literal-match candidate attempts. The
unification counter is deliberately named for binary resolution: factoring,
equality-resolution, and superposition have separate inference paths and are not
included in that counter. Subsumption counts include the bounded matcher work
performed by forward and backward pruning. These counters are propagated through
entailment, support minimization, Horn induction, and CEGIS benchmark reports.
Python object/runtime overhead and machine-level instruction counts remain
unmeasured. Wall-clock timing remains a separate empirical measurement. No claim
of complete computational cost accounting is made.


## Structural benchmark scope

The benchmark's schema v10 retains the five-run one-atom/two-atom/CEGIS
comparison and adds five separate five-run synthetic probes: diagonal,
reverse-edge, and shared-edge guards, plus a three-variable path join
R(x,y) ∧ S(y,z) → T(x,z), and a three-variable fork join
R(x,y) ∧ S(x,z) → T(y,z). The path-join probe shares an intermediate variable;
the fork-join probe shares a source variable and joins the two branches in its
head. Each probe has
separate training, refinement, and blind-holdout contexts and checks repeated
experiment-digest determinism. These remain hand-designed synthetic tests, not
an external or independently curated benchmark corpus. Broad efficiency claims
still require a larger suite of independently authored problem families and
external reference cases.

The schema-v10 artifact (Python 3.15.2, five repetitions per task) recorded
these medians and outcomes:

| Probe | Candidate shapes | Verified counterexamples | Refinement traces | Median seconds | Blind status |
|---|---:|---:|---:|---:|---|
| Diagonal guard | 130 | 4 | 16 | 2.392375 | held_out_verified |
| Reverse-edge guard | 130 | 4 | 16 | 2.333658 | held_out_verified |
| Shared-edge guard | 130 | 4 | 16 | 2.327330 | held_out_verified |
| Three-variable path join | 747 | 27 | 207 | 21.866037 | held_out_verified |
| Three-variable fork join | 747 | 27 | 207 | 21.914475 | held_out_verified |

The path-join task links R(x,y) and S(y,z) through the intermediate y, with
head T(x,z). The fork-join task shares source x across R(x,y) and S(x,z), with
head T(y,z). Both three-variable targets were discovered from verified
counterexamples and independently verified on their blind holdouts. Their
higher candidate counts and runtimes show that the three-variable grammar is
substantially more expensive than the two-variable probes. These remain
bounded synthetic constructions, not evidence of broad generalization.
