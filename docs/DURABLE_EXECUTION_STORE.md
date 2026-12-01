# Durable Execution Store — M2b

## Implemented boundary

`SQLiteExecutionStore` persists execution snapshots and sequenced lifecycle
events in a local SQLite database. It is separate from provider execution and
does not grant tools, network, filesystem, or shell permissions.

- Schema version is explicit; unsupported versions fail closed.
- Event sequence numbers are contiguous and append-only.
- Event inserts and snapshot projection updates share one SQLite transaction.
- `BEGIN IMMEDIATE`, foreign keys, a busy timeout, and WAL mode provide
  transaction serialization and crash-consistent local commits.
- A plan SHA-256 identity and plan schema version are attached to each execution.
  The store records the digest, not the plan text.
- Optional idempotency keys are unique within one database. Reusing a key for a
  different plan identity is rejected.
- Reopening the database restores the last committed snapshot.
- Startup recovery changes interrupted `running` executions to `failed` with
  an explicit event. It never replays provider work.
- `awaiting_human` records remain pending for an authenticated host to resolve.

## Controller integration

When `ExecutionController` is constructed with a store, it derives a stable
SHA-256 digest from the validated plan and persists the initial CREATED
snapshot before starting provider work. It then persists RUNNING, observed
usage, each completed phase, terminal failure/block/completion, and the
human approval or denial transition. A persistence error prevents the
controller from proceeding past that transition.

The host may still use the store directly, but it must preserve the complete
event prefix. The store rejects rewrites, deletions, non-contiguous sequences,
and plan identity changes. Human decisions are persisted after the library
decision method; the host remains responsible for authenticating the person
before calling it.

## Security and operational limits

- SQLite storage is local persistence, not tamper-resistant or cryptographically
  signed audit storage.
- File mode is restricted to owner read/write where POSIX permissions apply;
  directory permissions, backups, device encryption, and host access controls
  remain deployment responsibilities.
- Event detail fields must not contain credentials, raw prompts, provider
  response bodies, or secrets. The store does not encrypt the database.
- WAL sidecar files and backups require the same access controls as the database.
- No multi-host distributed locking or shared-database deployment guarantee is
  claimed.
- Recovery does not prove whether an external provider completed work just
  before a process crash; it marks the run failed and requires an explicit
  human decision before any new attempt.
- The store does not authenticate human approvers or provide tamper evidence.

## Required validation

CI must exercise reopen persistence, idempotency, append-only history,
transactional projection updates, plan identity checks, and fail-closed
recovery. Green tests validate this SQLite primitive only; they do not prove
controller integration, provider telemetry, or factual correctness.
