# Creative Research Lab

## Intent

Give specialist agents room to propose novel approaches, design experiments,
compare strategies, and evolve task playbooks without granting them authority
to silently change production behavior.

## Lifecycle

1. **Propose** — create an immutable `ExperimentProposal` with a question,
   falsifiable hypothesis, declared success criteria, bounded capabilities,
   and sandbox profile.
2. **Experiment** — an external, separately governed runner may execute only
   the approved work. This package does not execute code or grant permissions.
3. **Record** — attach the exact code revision, benchmark suite, sample count,
   metric baselines/candidates, reproducibility result, verifier revision,
   and failure notes.
4. **Assess** — `assess_experiment` rejects metric regressions and failed runs,
   and returns inconclusive when reproducibility or independent verification
   is missing.
5. **Review** — only a passing assessment becomes eligible for human review.
6. **Evolve playbooks** — create a new immutable `PlaybookVersion` linked to
   source run IDs; record explicit reviewer identity when approved.

## Bounded autonomous research loop

`AutonomousResearchEngine` connects a proposal generator to an explicitly injected approved experiment runner. It passes prior evidence into each next proposal, enforces a session identity, bounds iterations to 1–20, records runner failures, rejects mismatched or duplicate run evidence, and computes a Pareto frontier only from candidates that pass the full experiment assessment. When configured with the existing project-memory store, the engine persists the session, each assessed experiment checkpoint, and the final review-required result. Before each proposal, it retrieves trusted task-linked context and trusted project memories relevant to the objective and prior evidence, then supplies those records to memory-aware generators with their memory IDs, source references, source versions, trust levels, matched terms, and retrieval origin. Newly retrieved records are attached to the task as context without changing their trust level. Legacy generators that do not accept `memory_context` remain compatible. Retrieval errors close the durable task as failed and stop proposal generation rather than silently proceeding without configured context. Each research cycle retains the exact context supplied to its generator for audit. Interrupted tasks are not automatically replayed. The engine never executes model-generated code itself. The runner must enforce its own isolated sandbox and permission policy. Sessions always require human review; no automatic playbook approval or deployment occurs.

## Multi-objective discovery

`rank_experiment_portfolio` compares candidates on a shared proposal and benchmark suite, then returns a Pareto frontier. It does not collapse latency, accuracy, cost, or other competing objectives into an arbitrary single score. Unreproducible, independently unverified, or failure-marked candidates are excluded. This is a deterministic frontier calculation, not a statistical significance test.

## Research memory graph and task retrieval

The project memory store now supports typed, project-scoped relationships between
active memory records: supports, contradicts, derived_from, tests, refines,
applies_to, refutes, and explains. Edges retain direction and optional metadata;
they do not convert an unverified hypothesis into trusted evidence. Related
memory retrieval excludes invalidated records and, by default, excludes
unverified records.

Tasks can explicitly attach memories as context, hypothesis, evidence, strategy,
failure, or result. Task-aware search gives linked records a small retrieval
boost and reports matched terms and the task relation. The autonomous research
loop now uses this retrieval before proposal generation, merges task-linked
context with relevant trusted search results, expands up to four seeds by one trusted
graph hop (at most two neighbors per seed, including `refutes` and
`contradicts` edges), and preserves edge
direction, relation metadata, and memory provenance in each cycle. The context is advisory input, not proof or an authority to promote facts. Retrieval scores are
heuristics for ranking, not probabilities, confidence values, or truth claims.
Schema version 1 databases are upgraded to version 2 without discarding stored
memory or task history.

## Safety boundary

- Secret access and host execution are prohibited at proposal validation.
- Network access requires an explicitly restricted-network container profile.
- Human approval is mandatory.
- A passing experiment is only eligible for review; it is not automatically
  promoted or deployed.
- Failed and inconclusive runs remain evidence and must not be silently erased.
- The research controller coordinates injected proposal and runner adapters; it
  does not itself implement model-backed proposal generation, a sandbox runner,
  durable experiment storage, or autonomous production deployment.

## Current limitations

The current version evaluates declared numeric metrics using simple
maximize/minimize comparisons and deterministic Pareto dominance. It does not
yet provide statistical significance testing, confidence intervals, benchmark
dataset management, durable append-only storage, or reviewer authentication.
Those belong in separately tested components; `reviewer_id` is an audit
field and must be supplied by an authenticated caller.
