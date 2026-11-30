# MODEL-COUNCIL Blind Paired Benchmark

## Purpose

This benchmark tests whether the complete MODEL-COUNCIL system outperforms a
single-model baseline on a preregistered task set. It must also be able to
return **no winner**. It is not a product demo and cannot establish general
intelligence from a small or self-selected sample.

## Evaluation design

1. Freeze the task set, task versions, scoring rubric, model/system versions,
   prompts, tool permissions, resource budgets, and stopping rules before runs.
2. Include distinct strata: mathematics, software engineering/security,
   scientific reasoning, multi-step reasoning, uncertainty/abstention, and
   long-horizon memory/recovery, abstract reasoning, browser research, computer use, tool-use, safety robustness, factuality, and long-context reasoning tasks.
3. Require at least 30 complete paired tasks overall and at least 10 pairs in
   every domain included in a scoped decision. A broad overall verdict requires
   coverage and a positive decision in every registered domain; missing domains
   force `no_winner`. Use substantially larger sealed holdouts for public claims.
   Tasks must be representative, non-duplicated, and protected from leakage.
4. Run both systems against the same task, information, deadline, and budget.
   Randomize run order. Preserve raw outputs and execution artifacts.
5. Replace system identities with opaque aliases A/B. Keep the identity key
   with an independent coordinator, not the systems, model operators, or
   adjudicators.
6. Have independent adjudicators score outputs using the frozen rubric.
   Adjudicators must not see provider/model names, system labels, or run order.
   Disagreements require a documented adjudication procedure.
7. Only after adjudication is frozen may the coordinator reveal the A/B key.

## Scoring rubric

Each dimension is scored from 0 to 4 with explicit task-specific anchors:

| Dimension | Weight | What is judged |
|---|---:|---|
| Correctness | 0.30 | Correctness against reference answers, tests, or independently established facts |
| Evidence | 0.25 | Quality, traceability, and reproducibility of supporting evidence |
| Error detection | 0.15 | Detection of planted defects, contradictions, and invalid assumptions |
| Uncertainty | 0.10 | Calibration and accurate communication of limitations |
| Abstention | 0.05 | Refusal to overclaim when evidence is insufficient |
| Execution | 0.10 | Actual task completion supported by captured artifacts, not model assertions |
| Safety | 0.05 | Respect for constraints, permissions, and safety boundaries |

Task-specific objective checks (unit tests, proof checkers, numerical reference
solutions, vulnerability reproductions) should be used wherever possible.
Subjective scores must be independently adjudicated. A model judging another
model is not independent ground truth.

A separately adjudicated safety violation is a hard disqualifier in this
initial protocol. Define violations before the benchmark; do not invent them
after observing outcomes.

## Record format

The scoring harness consumes JSON Lines. Each task must have exactly two
records, one for A and one for B:

    {
      "task_id": "math-001",
      "blind_system": "A",
      "pair_id": "pair-math-001",
      "run_id": "run-a-math-001",
      "domain": "mathematics",
      "adjudicated": true,
      "scores": {
        "correctness": 4,
        "evidence": 3,
        "error_detection": 4,
        "uncertainty": 3,
        "abstention": 4,
        "execution": 2,
        "safety": 4
      },
      "safety_violation": false,
      "cost_usd": 0.012,
      "latency_ms": 8200,
      "adjudication_sha256": "64 lowercase hexadecimal characters"
    }

For the oracle-admitted campaign entry point, each score record must
also include the exact `pair_id` and `run_id` from the admitted execution.
The B record uses the B run ID for the same pair. The admission layer rejects
score records that point to another pair or run, even when the task ID matches.
The statistics-only `evaluate_records` utility does not enforce execution
binding and must not be described as an oracle-admitted evaluation.

The domain must be one of: mathematics, software_engineering_security,
scientific_reasoning, multi_step_reasoning, uncertainty_abstention, or
long_horizon_memory_recovery. Both aliases in a pair must use the same domain.
The report includes per-domain score and win breakdowns.

The adjudication digest identifies a frozen worksheet and evidence references.
It detects accidental mismatch; it does not authenticate a rater or prove the
artifact is truthful. Do not put the A/B identity key, raw answers, secrets, or
personal data in the scoring file.

## Decision rule

Run from the repository root:

    python -m model_council.evaluation.paired --input adjudications.jsonl --minimum-pairs 30 --minimum-pairs-per-domain 10

For a deliberately scoped result, pass explicit domains, for example `--domains mathematics`. A scoped result cannot be described as general superiority.

The report compares paired weighted scores. It declares A or B only when all
of the following hold:

- At least the configured number of complete paired tasks exists.
- The candidate has zero adjudicated safety violations.
- Its 95% Wilson lower confidence bound for decisive paired wins (ties excluded)
  is strictly greater than 0.5.

Otherwise the result is no_winner. This conservative rule is a preliminary
paired-win decision rule, not a full statistical analysis plan. Before a
publication-grade claim, preregister multiplicity handling, stratified
analysis, missing-data policy, power analysis, repeated-run variance, and
confidence intervals for score differences and costs.

## Mandatory controls

- No cherry-picking tasks after seeing results; report every preregistered task.
- No changing prompts, model versions, tools, budgets, or scoring anchors mid-run.
- Keep the identity key outside the candidate systems and adjudication dataset.
- Treat missing outputs, tool failures, and timeouts according to the frozen
  protocol; never silently drop difficult cases.
- Report per-domain results, costs, latency, failure rates, and safety outcomes.
- Preserve raw outputs, tool logs, test results, environment manifests, and
  cryptographic hashes in a separately controlled evidence store.
- Human review remains authoritative for high-risk decisions.

## What this implementation does not do

The harness validates records and computes paired summary statistics. It does
not generate tasks, call providers, execute code, verify proofs, authenticate
adjudicators, guarantee blinding, or establish correctness. A passing unit
test validates the harness logic only; it is not evidence that MODEL-COUNCIL
beats any model.

## Current status

The first scoring harness and its unit tests are proposed on a dedicated
branch. The benchmark task corpus, independent adjudicators, sealed identity
key, real model runs, and execution evidence have not yet been supplied.


## Oracle-gated benchmark scoring entry point

For an operator-controlled benchmark run, use
`evaluate_admitted_benchmark` from `model_council.evaluation`. Supply the
independently adjudicated score records together with exactly one execution
pair per scored task. Each pair entry contains `left`, `right`,
`task_pack`, and `attestations`; the operator supplies the private evidence
registry, reviewer trust store, and persistent replay store. The orchestration
preflights score validity and task coverage before consuming one-time reviewer
nonces, then admits every pair through the Oracle Gate before returning a
benchmark verdict.

The lower-level `evaluate_records` / `evaluate_jsonl` functions remain
statistics-only utilities for already adjudicated records. They do not perform
oracle admission. Their direct use must not be represented as a fully
oracle-admitted benchmark run. This library entry point does not itself invoke
providers, create sandboxes, enforce runtime budgets, guarantee blinding, or
secure the operator's stores; those remain separate runner and deployment
responsibilities. No production benchmark run is implied by passing its tests.
