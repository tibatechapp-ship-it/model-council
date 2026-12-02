# Popper Translation Feasibility — Gate 0

**Status:** analysis only; no adapter, generated Popper task, or B/C/D Popper execution is authorized by this document.

**Pinned target:** Popper v5.0.1, upstream commit `578a4e26a22006b9325fe819486242f7fafc3195`.

## 1. Question being tested

Can the source task

> find candidate positive E/2 Horn rules whose universal implication is true in every finite interpretation satisfying the B, C, or D premise theory, over the declared bounded domains and frozen candidate grammar

be translated into a Popper ILP task without changing its meaning?

This is not the same as asking whether Popper can learn a relation from a finite graph dataset. The source task quantifies over **all** binary relations on each finite domain, and then over **all assignments** to each candidate rule's variables in each premise model.

## 2. Popper contract established from the pinned upstream interface

The pinned Popper README specifies three task inputs:

- an examples file with ground positive and negative examples of a target predicate;
- a background-knowledge (BK) file with relations available to candidate clauses;
- a bias file that declares head/body predicates and constrains the hypothesis language.

The documented settings include maximum variables, maximum body literals, and a timeout. The bias therefore provides a plausible place to restrict parts of the source syntax. It does **not**, by itself, encode the source's model-theoretic quantification over every possible interpretation of E.

## 3. Mapping obligations and present disposition

| Source component | Candidate Popper location | Feasibility disposition |
|---|---|---|
| Candidate head/body syntax over E/2 | Bias: head_pred/body_pred, max-vars, max-body | Partially representable in principle; exact grammar still needs a round-trip proof. |
| Body size <= 2 | Bias max-body constraint | Syntactically expressible, subject to checking Popper's actual generated hypothesis grammar. |
| Variables x/y/z and alpha-equivalence | Bias plus canonicalization/normalization | Not established by max-vars alone; variable count is not the same as the exact source variable/canonicalization policy. |
| Premise theory B/C/D | BK, examples, or a meta-encoding | No direct semantics-preserving mapping established. A premise is a universally quantified constraint on arbitrary interpretations, not a fixed set of extensional facts. |
| Universal validity of a candidate rule | Positive/negative ground examples | Not directly represented: examples label ground target atoms, while the source verdict quantifies over interpretations and assignments. |
| Strict body minimality and exclusions | Bias/search constraints plus post-filter | Must be specified separately; Popper's minimal-description/search preference is not automatically identical to source strict body-minimality. |
| Independent size-4 audit | External source verifier | Must remain an external acceptance gate unless a formal encoding of that exact finite model set is proved. |

## 4. Why the obvious encodings are rejected

### 4.1 Put B/C/D premises in BK

A BK file is a fixed collection of relations available during one ILP task. The source premise is instead a condition that each candidate interpretation E must satisfy for every assignment. Supplying one graph as BK changes the quantification from all premise models to one chosen graph.

### 4.2 Turn a few examples into labels

A finite collection of positive/negative ground examples does not automatically characterize universal entailment. Unless the examples are proved complete for the entire source model/assignment space, a hypothesis can fit the examples while disagreeing on an omitted interpretation or assignment.

### 4.3 Put source answers in examples or BK

Supplying the precomputed B/C/D accepted-rule sets, or labels derived from the source checker, leaks the target answer. Popper would then learn from the oracle's output rather than independently solve the original task.

### 4.4 Treat bias constraints as semantic premises

Bias declarations can constrain which clauses Popper searches. They do not turn a universally quantified implication over arbitrary E interpretations into a premise theory. Syntactic hypothesis-space restriction and semantic entailment are separate obligations.

## 5. A possible research direction — explicitly a reformulation

A finite meta-encoding could represent candidate rules, finite domains, interpretations/worlds, and assignments as data, then define whether a counterexample exists. This would be a **new, explicitly bounded meta-learning task**, not yet an equivalent direct translation.

Before testing it, the design must answer:

1. How are all 2^(n*n) interpretations represented without omission for each n in the declared bound?
2. How are premise satisfaction and body-true/head-false counterexamples represented?
3. How does the encoding express absence of every counterexample (including the required closed-world or negation assumptions) without changing the source semantics?
4. Does the learned hypothesis range over exactly the 56 canonical source candidates, with no extra clauses or missing candidates?
5. Does Popper's returned program classify candidates independently, without BK/examples containing precomputed source verdicts?
6. Can the source and independent size-4 verifiers check every returned candidate and every omitted candidate needed for completeness?

A finite meta-encoding that merely memorizes the 56 checker verdicts is not an independent Popper solution and must be rejected.

## 6. Required proof/test obligations before adapter implementation

- **Domain preservation:** every source domain and every binary interpretation in the declared finite bound is represented exactly once or with a proven equivalent representation.
- **Assignment preservation:** every assignment relevant to each candidate rule is covered.
- **Premise preservation:** a represented world satisfies the encoded premise iff it satisfies the source premise.
- **Counterexample preservation:** a represented counterexample exists iff the source rule has a counterexample.
- **Hypothesis-space preservation:** a bijection (or explicitly justified quotient by alpha-equivalence) exists between source candidates and admitted Popper hypotheses.
- **Verdict preservation:** source validity iff the Popper-side verdict under the declared encoding.
- **Minimality preservation:** strict source body-minimality and the source exclusions are reproduced exactly.
- **No answer leakage:** no source reference set or source verdict is encoded as training labels or BK facts.
- **Independent audit:** source verifier and independent checker validate the resulting candidate set.

Tests over the 56 candidates are necessary evidence for the finite declared universe, but do not replace proof that the Popper task construction represents that universe and semantics exactly.

## 7. Gate decision

**Current status: `not_comparable`.**

- Direct mapping: not established.
- Syntax mapping: partially plausible, not yet round-trip verified.
- Premise/model mapping: open.
- Universal entailment mapping: open.
- Bidirectional hypothesis-space preservation: open.
- Popper B/C/D execution: not performed.
- Comparative benchmark: not authorized.

The next admissible deliverable is a formal meta-encoding proposal plus a small proof-obligation matrix and adversarial counterexamples. Only if every obligation is discharged may a Popper task generator be implemented. Otherwise retain `not_comparable` and document the precise failed obligation.

## 8. Evidence boundary

The Popper upstream smoke test establishes that the pinned Popper installation runs its own example. It does not establish B/C/D representability. The finite-model checker and the v2.3.1 equivalence audit establish only the bounded source-side results already documented in `POPPER_ADAPTER_SPEC.md`. Neither result is evidence that Popper has solved B/C/D.
