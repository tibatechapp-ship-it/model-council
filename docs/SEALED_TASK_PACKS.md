# Sealed task-pack contract

This repository publishes the **schema and handling rules only**. It must never contain private-validation or sealed-test prompts, expected answers, oracle payloads, hidden tests, credentials, or decryption material.

## Pack structure

Validate pack files against `schemas/sealed-task-pack.schema.json` (JSON Schema 2020-12). Each task binds a versioned prompt to an expected artifact, an independently reviewable oracle, an explicit grading method, source provenance, timestamps, split, and leakage controls.

## Split policy

- `public_dev`: may be stored in this public repository only when all source rights permit redistribution.
- `private_validation`: confidential; keep outside the public repository, restrict access, and log every access.
- `sealed_test`: sealed; keep outside the public repository in encrypted storage with least-privilege access, access logging, and a rotation/replacement procedure after suspected leakage.

The schema validates the task's declared policy; it does **not** provide encryption, access control, blinding, or secure storage. Those controls must be implemented by the evaluation operator before private packs are created.

## Oracle and grading requirements

1. Prefer executable tests, exact numerical outputs, property checks, proof checkers, or state assertions.
2. A natural-language model answer is not an oracle. A model may assist authoring, but a qualified human must independently review ground truth and provenance.
3. Every task records an opaque author ID, reviewer IDs, review timestamp, review method, and SHA-256 digest of the review evidence. A reviewer ID must differ from the author ID; `dual_verified` requires at least two distinct reviewer IDs.
4. Every review includes an opaque `review_evidence_ref` using the `review-artifact://` scheme. The evaluation operator resolves this identifier through a private evidence registry and verifies the retrieved artifact against `review_evidence_digest`. Do not embed storage URLs, filesystem paths, signed download links, or secrets in a task pack.
5. These identifiers and digests make the declaration auditable but do not authenticate the people behind them or prove that a review occurred. The evaluation operator must maintain the identity mapping and verify reviewer qualifications, independence, and evidence outside the public task pack.
6. For mathematics, distinguish numeric/symbolic answer checking from formal proof acceptance. SymPy output alone is not a formal proof.
7. For software tasks, use hidden tests in disposable isolated environments; deny host filesystem and secrets, and disable network by default.
8. For memory tasks, score retrieval precision/recall, stale-memory rate, project isolation, provenance, invalidation after edits/deletions, and checkpoint recovery.
9. Preserve task versions. Any change to prompt, oracle, grader, or source requires a new task version and a recorded review.

## Run-level evidence (not embedded as task secrets)

Every execution record should bind the task ID/version to the system and model versions, prompt/harness commit, tool permissions, sampling settings, token and cost budgets, latency, retries, exit status, artifacts, grader version, and SHA-256 digests. Keep raw traces access-controlled; public reports should expose only approved, non-sensitive artifacts.

## Current implementation boundary

The task-pack contract records oracle authorship, independent-review metadata, an opaque review-evidence reference, and a digest. The validator rejects self-review declarations and malformed evidence references. The optional LocalEvidenceRegistry stores evidence bytes in an operator-controlled local directory (directory mode 0700; artifact mode 0600), returns an opaque reference and SHA-256 digest, and verifies the digest on retrieval. It rejects malformed references, missing files, oversized artifacts, and digest mismatches. This local backend is single-host filesystem storage: it does not encrypt data at rest, authenticate reviewers, provide multi-host coordination, or establish that review work was actually performed. Production operators must protect the host and backups, maintain reviewer identity/qualification records separately, and use a separately reviewed encrypted storage backend where required. The PR does not create secret tasks, secure storage, a runner, model adapters, or benchmark results. Do not mark MC-LH-1, MC-CAL-1, or MC-MA-1 as executed until those systems exist and are independently tested.

## Private oracle evidence registry

Example operator-side usage:

```python
from model_council.evaluation import LocalEvidenceRegistry

registry = LocalEvidenceRegistry("/var/lib/model-council/oracle-evidence")
reference, digest = registry.put(b"signed review record bytes")
verified_bytes = registry.get(reference, digest)
```

Treat the returned reference as an opaque identifier, not an authorization token. Do not expose the registry directory through an HTTP static-file server or commit its contents to Git. Backups and host access must be restricted independently.

## Blinded run records

Validate execution evidence against `schemas/evaluation-run.schema.json`. A run record binds a task and task-pack version to a blinded system label, stable system fingerprint, harness and grader versions, execution policy, declared budgets, observed resource use, artifact digests and grading status.

The public run record deliberately excludes provider/model names. Keep the mapping from blind labels to actual system identities in a separate access-controlled unblinding record; never store credentials or raw secrets in a run record. A fingerprint identifies a configuration for pairing but does not prove that two systems are independent.

The schema rejects host/secret access, unrestricted network modes, unknown identity fields, and any numeric grade or pass result on timed-out, errored, or cancelled executions. Such records may remain ungraded or be marked for adjudication without a score. It validates record shape only: it does not execute tasks, enforce budgets, create a sandbox, verify timestamps or digests, or provide tamper-evident storage. The runner must enforce those controls and verify artifact hashes before emitting records.

A pair is eligible for analysis only when both runs share the same pair ID, task ID/version, pack version, harness/grader versions and comparable budgets. Missing, timed-out, refused, or ungraded runs must be reported explicitly, not silently dropped.


## Cryptographic reviewer attestations

The `reviewer_attestations` module supports Ed25519 signatures over the canonical, domain-separated `model-council.oracle-review.v2` payload. It binds the pack ID/version, task ID/version, author, reviewer, review status, digest of the complete declared reviewer set, review timestamp/method, evidence reference/digest, and a unique nonce. Changing the review status or reviewer set invalidates existing signatures. The v2 payload is intentionally incompatible with v1 attestations; regenerate signatures when migrating. Verification requires an operator-supplied `ReviewerTrustStore` mapping key IDs to reviewer IDs and public keys; unknown and revoked keys are rejected.

For a task marked `dual_verified`, use `verify_task_review_attestations` rather than verifying one signature at a time. It requires one valid signature from every declared reviewer and rejects duplicate reviewer IDs and duplicate nonces within the batch. Supply a persistent nonce set backed by a transactional database in production; the in-memory default only detects duplicates within one call. Key registration, identity proofing, secure private-key custody, key rotation, and revocation distribution remain operator responsibilities. A valid signature proves possession of an allow-listed key, not reviewer competence or honesty. For campaign admission, pass an in-memory nonce collector to each pair and consume the complete campaign nonce batch once, atomically, only after every pair passes; standalone gate calls consume the persistent replay store immediately.


### Persistent trust and replay state

For a single-host operator deployment, `SQLiteReviewerTrustStore` persists reviewer public keys and revocation state, while `SQLiteReplayStore` atomically records consumed nonces. Register public keys only after an out-of-band identity-proofing ceremony; use a new key ID for rotation and revoke compromised keys. Pass the same persistent replay store to `verify_task_review_attestations(..., used_nonces=replay_store)`. Keep both SQLite databases on a protected local filesystem, include them in access-controlled backups, and do not place them in the public repository. SQLite persistence is not a substitute for multi-host consensus, HSM custody, or an independently administered identity provider.


## Oracle Gate

Use `evaluate_oracle_gate` as the fail-closed admission check before a task's oracle is used for benchmark grading. The gate validates the complete task-pack schema and consistency rules, resolves the exact task, reads the referenced evidence bytes from `LocalEvidenceRegistry` and verifies their SHA-256 digest, then verifies the complete declared reviewer signature set against the trust store and atomically consumes the signature nonces in the persistent replay store.

A decision with `approved=true` and status `approved_for_evaluation` means only that the declared evidence artifact is present and integrity-matched and that the required trusted keys signed the review record for this exact pack/task/version. It does **not** establish that the reference answer is objectively correct, that a proof checker is sound, or that reviewers are competent or independent. Those properties require separate review and benchmark controls. Any malformed pack, missing/tampered evidence, unknown task, invalid/replayed signature, or trust-store failure must block admission. The gate does not execute candidate submissions or grade model outputs.
