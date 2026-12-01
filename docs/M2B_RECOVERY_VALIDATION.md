# M2b Recovery and Concurrency Validation

This follow-up validates the local SQLite store under concurrent writers and
abrupt process termination. It does not change the provider execution policy.

## Covered behaviors

- Two independent store instances concurrently append the same event prefix:
  the final event is persisted once and the second append is an idempotent
  no-op against the identical snapshot.
- Two independent store instances concurrently append conflicting events at
  the same sequence: one transaction commits; the other must reject the stale
  or conflicting event rather than overwrite the committed history.
- A child process begins a write transaction, changes the execution projection,
  and exits without committing. A newly opened store must observe the original
  committed snapshot and status.
- Repeated recovery calls are idempotent: an interrupted RUNNING record becomes
  FAILED once, and later startup recovery does not append duplicate failure
  events.

## What this does not prove

- It is not a multi-host or network-filesystem guarantee.
- It does not simulate sudden power loss, filesystem/controller cache failure,
  disk corruption, or hardware faults.
- It does not provide cryptographic tamper evidence, encryption, or an
  authenticated human-approval identity.
- It does not prove that a remote provider did not finish immediately before
  process termination. Recovery deliberately avoids automatic replay.

The tests run in CI on the repository's supported Python matrix and use the
same SQLite database file through separate connections/processes.
