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

The benchmark schema v11 contains the five-run one-atom/two-atom/CEGIS
comparison and five synthetic structural probes: diagonal, reverse-edge, and
shared-edge guards, a three-variable path join
R(x,y) ∧ S(y,z) → T(x,z), and a three-variable fork join
R(x,y) ∧ S(x,z) → T(y,z). The path-join probe shares an intermediate variable;
the fork-join probe shares a source variable and joins the two branches in its
head.

### Target-leakage correction

The earlier schema-v9 and schema-v10 benchmark results are superseded and must
not be used as evidence of target discovery. An audit found that those positive
training and blind-holdout contexts included the target rule itself as a
premise. That made the target entailment direct and invalidated the stronger
discovery/generalization interpretation, even though the tests and solver
checks passed.

Schema v11 removes that leakage. For each structural task, the positive
training contexts derive the one-atom seed through two bridge clauses using
different intermediate predicates (U and V). The blind context uses a third
bridge predicate (W). The target rule and seed rule are not included directly
in any positive context; runtime checks and tests assert their absence. The
refinement context still supplies verified counterexamples to the seed, and
the added relational atom blocks the verified witness. This evaluates a
bounded seed-to-refinement proof workflow; it is not evidence that the target
was learned from independent empirical examples or an external benchmark
corpus.

All five probes remain hand-designed synthetic constructions. Broader claims
require independently authored problem families, external reference cases,
and benchmark tasks whose premises are not constructed from the intended
candidate rule.

### Schema-v11 measured results

The schema-v11 artifact used Python 3.15.2, five repetitions per experiment,
and matching experiment digests across repetitions. Every structural target
was generated by the refinement procedure and received `held_out_verified`
evidence in its separate bridge-derived blind context:

| Probe | Candidate shapes | Verified counterexamples | Refinement traces | Median seconds | Blind status |
|---|---:|---:|---:|---:|---|
| Diagonal guard | 130 | 4 | 16 | 1.738169 | held_out_verified |
| Reverse-edge guard | 130 | 4 | 16 | 1.734246 | held_out_verified |
| Shared-edge guard | 130 | 4 | 16 | 1.740472 | held_out_verified |
| Three-variable path join | 747 | 27 | 207 | 13.095352 | held_out_verified |
| Three-variable fork join | 747 | 27 | 207 | 13.108356 | held_out_verified |

The core five-run comparison used the corrected bridge-derived contexts:

| Strategy | Candidate shapes | Training entailment checks | Support resolution steps | Model-search interpretations | Model-search assignment checks | Independent verifier checks | Median seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| Unguided one-atom | 48 | 120 | 312 | 30,172 | 187,568 | 160 | 0.873443 |
| Unguided two-atom | 188 | 520 | 1,572 | 150,512 | 887,528 | 520 | 4.256754 |
| Counterexample-guided | 54 | 168 | 408 | 42,172 | 233,672 | 160 | 1.112746 |

In this constructed task, CEGIS examined 71.3% fewer candidate shapes and had
a 73.9% lower median time than unguided two-atom enumeration. It remained
slower than the narrower one-atom search, whose grammar cannot contain the
two-atom target. The guided stage recorded 20 extension attempts, 8 structural
rejections, 12 witness/atom checks, 6 witness-blocked attempts, and 6 unique
guided shapes. Counterexample replay used 12 model-search interpretations,
24 model-search assignment checks, and 16 independent verifier assignment
checks (zero resolution steps in this finite-model replay).

These are bounded proof-work and timing results for a finite synthetic suite.
The bridge clauses establish the seed rule in each context; adding a body atom
weakens that seed into a more specific candidate. This validates the
counterexample-guided refinement mechanics and independent proof replay, not
learning from empirical data or generalization to arbitrary domains.

### Schema-v12 discriminating blind holdouts

Schema v12 strengthens the blind-holdout protocol. The earlier schema-v11
blind contexts derived the one-atom seed, so a successful proof of a refined
rule did not distinguish it from that stronger seed. Schema v12 changes only
the blind bridge: its first clause requires both the seed body atom and the
candidate guard before deriving a fresh intermediate predicate; a second
clause derives the head from that predicate. The seed and target rules remain
absent as direct premises.

For every task, the benchmark now requires two independent outcomes:
- The blind premises must **refute the seed** with status
  `not_entailed_verified` and a separately checked finite-model certificate.
- The same premises must **prove the refined target** with status
  `entailed_verified`.

The benchmark aborts if either condition is not met. A dedicated regression
test checks this distinction, including the independently verified
countermodel for the seed.

The schema-v12 artifact (five repetitions per experiment, Python 3.15.2)
reports matching repeated experiment digests and passed the full CI workflow:
[run 46706237978](https://github.com/tibatechapp-ship-it/model-council/actions/runs/46706237978).

| Blind-holdout probe | Candidate shapes | Verified counterexamples | Refinement traces | Median seconds | Seed result | Refined target result |
|---|---:|---:|---:|---:|---|---|
| Diagonal guard | 130 | 4 | 16 | 1.393114 | not_entailed_verified | entailed_verified |
| Reverse-edge guard | 130 | 4 | 16 | 1.404763 | not_entailed_verified | entailed_verified |
| Shared-edge guard | 130 | 4 | 16 | 1.400774 | not_entailed_verified | entailed_verified |
| Three-variable path join | 747 | 27 | 207 | 11.907109 | not_entailed_verified | entailed_verified |
| Three-variable fork join | 747 | 27 | 207 | 11.937034 | not_entailed_verified | entailed_verified |

All five seed countermodels were independently verified. The core task's blind
check also returned `not_entailed_verified` for the seed and
`entailed_verified` for the refined target.

The corrected core strategy comparison on this run was:

| Strategy | Candidate shapes | Training entailment checks | Support resolution steps | Model-search interpretations | Model-search assignment checks | Median seconds |
|---|---:|---:|---:|---:|---:|---:|
| Unguided one-atom | 48 | 120 | 312 | 30,172 | 187,568 | 0.657627 |
| Unguided two-atom | 188 | 520 | 1,572 | 150,512 | 887,528 | 3.288930 |
| Counterexample-guided | 54 | 168 | 408 | 42,172 | 233,672 | 0.863446 |

In this core synthetic task, CEGIS examined 71.3% fewer candidate shapes and
had a 73.7% lower median time than unguided two-atom enumeration. It remained
slower than the narrower one-atom grammar. The five probes are still
hand-designed synthetic constructions; the new blind check distinguishes
the refined rule from its seed, but does not turn these into an independently
curated external benchmark or establish broad generalization.

