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
