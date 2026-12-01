# Safe Symbolic Mathematics Adapter

The optional `model-council[math]` extra installs SymPy. The adapter exposes
simplification, differentiation, identity simplification checks, equation
solving, and exact rational substitution.

## Input safety

Expressions are parsed using Python's AST in expression mode and then rebuilt
node-by-node using a strict allowlist. The parser does not call `eval`,
`exec`, `sympify`, or Python attribute lookup on user expressions. Allowed
syntax is limited to finite numeric literals, explicitly declared symbols,
parentheses, unary signs, `+`, `-`, `*`, `/`, `**`, and one-argument
calls to the allowlisted elementary functions. `pi` and `E` are constants.
The parser limits expression length, AST node count, symbol count, and literal
exponent magnitude.

## Interpretation and assurance

A successful identity check means SymPy simplification reduced the difference
to zero. It is not a Lean proof, theorem-prover certificate, or general proof
of correctness. A result that does not simplify to zero is reported as
`not_proven_equal_by_simplifier`, not as a proof that the identity is false.
Floating-point literals are converted from their decimal text to exact
rationals; this does not mean a measured physical value is exact.

## Operational boundaries

This adapter is deterministic symbolic computation. It does not yet have a
separate process sandbox, CPU/memory quota, cancellation boundary, or
automatic connection to `SpecialistRuntime`. A trusted host/orchestrator must
choose when to invoke it and retain the returned operation and inputs as
evidence. Do not expose it as an unrestricted public endpoint until resource
limits and request authorization are enforced.
