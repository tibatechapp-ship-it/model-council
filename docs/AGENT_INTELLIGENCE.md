# Agent Intelligence Layer — Foundation

## Purpose

The Agent Intelligence Layer sits between foundation models and governed
execution. Models generate candidate reasoning and artifacts; specialist
agents route work, preserve task context, challenge claims, supervise observed
execution, and require independent verification. Human governance remains
above every layer and retains final authority.

This milestone adds deterministic contracts and routing. It does **not**
claim that autonomous expert solvers, persistent semantic memory, a formal
proof service, a sandboxed code runner, or a model that outperforms a frontier
model have shipped.

## Specialist responsibilities

- Problem decomposer: bounded subproblems and explicit assumptions.
- Mathematics expert: mathematical formulation and candidate solutions.
- Formal verifier: proof obligations checked by a configured proof assistant.
- Scientific solver: dimensional analysis, numerical methods, error bounds.
- Software architect: architecture, interfaces, invariants, migration risks.
- Algorithm expert: correctness, complexity, and edge cases.
- Implementation engineer: authorized code changes.
- Test engineer: reproducible test design and execution.
- Debugging expert: root-cause analysis from reproducible evidence.
- Security auditor: trust boundaries, permissions, and attack paths.
- Evidence auditor: claim-to-source provenance and evidence quality.
- Execution supervisor: requested work versus observed tool results.
- Independent reviewer: challenges results without producer self-certification.

## Deterministic routing

`route_task(TaskSpec)` selects specialist responsibilities and tool
capabilities from domain, complexity, risk, execution, and evidence needs.
Routing is provider-neutral. It does not select models based on unmeasured
claims of intelligence.

Expert/frontier tasks require independent verification. High/critical risk
tasks require a human decision gate. A plan is not permission to execute tools
or change a repository.

## Verification vocabulary

- verified: explicit evidence references and an independent verifier; scope
  remains limited by the evidence.
- supported: evidence supports the claim without stronger certification.
- exaggerated: wording exceeds the evidence.
- contradicted: referenced evidence conflicts with the claim.
- needs_review: a material question remains unresolved.
- unverifiable: the reason available methods/evidence cannot settle the claim
  must be stated.

The contract rejects evidence-backed statuses without references and rejects
self-certification. It does not semantically judge evidence; a future auditor
must do that.

## Deep mathematics and engineering adapters

Next slices should add optional, explicitly configured adapters behind narrow
protocols:

1. symbolic mathematics (e.g. SymPy), with bounded expressions and no
   arbitrary eval or unsafe parsing of untrusted input;
2. numerical mathematics (e.g. SciPy/NumPy), with declared tolerances, units,
   conditioning checks, and reproducible seeds where relevant;
3. formal proof (e.g. Lean), where proof artifacts are checked by the verifier;
4. isolated code/test execution with resource limits and explicit filesystem
   and network policy;
5. static/security analysis with pinned tools and captured versions/results.

No optional dependency is silently required by the core package.

## Memory and execution follow-ups

Memory records must be project-scoped and carry source, timestamp, version,
confidence basis, and invalidation keys. Changed/deleted artifacts must
invalidate dependent summaries and retrieval entries. Execution supervision
must use observed events and tool outputs; a model's completion claim is not
a successful execution record.

## Acceptance criteria

- specialist adapters have explicit, tested interfaces;
- partial or missing verification stays needs_review/unverifiable;
- tool outputs are captured and bounded;
- mathematics tests cover exact, numerical, boundary, and adversarial cases;
- software tasks run in isolation and verify patch deltas;
- benchmarks compare model-only, agent-assisted, and tool-verified baselines;
- no superiority claim without reproducible paired evaluation.
