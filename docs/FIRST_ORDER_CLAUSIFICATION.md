# First-Order Clausification Pipeline

## Implemented transformation

`clausify_first_order_formula` converts the repository's typed
`FirstOrderFormula` AST into a bounded Skolem-CNF clause set.

The pipeline performs:
1. implication elimination;
2. biconditional expansion;
3. negation-normal-form conversion using De Morgan's laws and quantifier duality;
4. deterministic standardization-apart of bound variables;
5. Skolemization, using fresh constants for existential variables without
   universal dependencies and fresh functions of the universal variables in
   scope otherwise;
6. removal of universal quantifiers;
7. bounded distribution of disjunction over conjunction;
8. duplicate-literal, duplicate-clause, and tautological-clause handling.

The result includes a SHA-256 digest of the exact input AST, standardized
variable names, generated Skolem symbols, and an explicit dependency record
showing which in-scope universal variables parameterize each Skolem function.
It also includes an explicit status. If either
the clause or literal budget is exceeded, the result contains no partial CNF.

## Semantics and limitations

Skolemization preserves satisfiability, not logical equivalence over the
original vocabulary. Generated Skolem symbols are fresh and are reported as
provenance. The CNF is therefore equisatisfiable with the input formula under
the standard Skolemization interpretation.

The transformation does not prove a formula. It does not implement a
first-order model finder, arithmetic, induction, equality axioms, equality
resolution, or natural-language formalization. A completed CNF result is
only a normalized proof-search input.

## Resource safety

The API bounds the number of clauses and total literals. It returns
`budget_exceeded` without exposing a partial clause set when distribution
exceeds those limits. The input AST itself is already structurally bounded by
the first-order syntax model.

## Next proof-engine stage

The next stage is bounded first-order resolution search that emits parent
references and inference records. A separate verifier must replay each
inference from the exact parent clauses and validate the final empty clause
before an entailment result can be called verified.
