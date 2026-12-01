# Specialist Tool Execution Boundary

`SpecialistRuntime.run` accepts an explicit tuple of `SymbolicMathRequest`
objects. The host must select and authorize each request; a model cannot
silently cause a tool call merely by mentioning one in generated text.

The runtime executes these requests through `SymbolicMathAdapter` before
calling specialists, then passes the resulting `ToolObservation` records to
each specialist and the independent reviewer. The same observations are
persisted in the task checkpoint and terminal result.

Each observation includes its operation, status, output, and assurance label.
A failed tool request remains visible and forces the task into
`needs_review`; an error is not converted into a plausible numeric result.
Successful SymPy output is labeled
`symbolic_computation_not_formal_proof`.

The adapter is optional. If the host supplies no adapter, the `math` extra
must be installed. The runtime does not yet provide a separate process
sandbox, CPU/memory quotas, or forcible cancellation of symbolic computations.
Keep the tool interface private to trusted host code until those controls are
implemented. No shell, filesystem, network, or arbitrary Python execution is
provided by this integration.


## Reproducibility metadata

Every symbolic tool observation now carries:
- The tool name and exact SymPy version.
- Canonical JSON for the validated request, including expressions, declared
  symbols, operation, variable, and substitutions.
- SHA-256 of that canonical request and SHA-256 of the exact output string.
- The assurance label and completion/failure status.

The same metadata is persisted in the task's tool-execution checkpoint and
terminal result. Hashes detect accidental changes when records are compared;
they do not authenticate the caller, sign the record, or make the SQLite
database tamper-proof. Preserve the original request and output alongside
hashes. A hash alone is not a reproducible evidence artifact. Keep the exact request and output bytes available for later comparison. The runtime also validates canonical request encoding and recomputes both hashes when each observation is constructed; internally inconsistent records are rejected before persistence.
