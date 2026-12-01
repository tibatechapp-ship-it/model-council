# Compositional relational Horn-rule induction

## What is new

The earlier relation-law laboratory enumerated a fixed list of reflexive,
symmetric, and transitive schemas, while composition discovery used a fixed
three-relation pattern. This stage generates a broader candidate grammar from
the training signature:

- one or two binary relation atoms in the antecedent;
- ordered argument positions drawn from a bounded variable pool;
- a binary relation atom as the consequent;
- connected variable sharing between body atoms and head.

This permits candidates such as `R(x,y) -> S(y,x)`, implication between
different predicates, repeated-variable patterns, and two-premise relational
rules. Predicate placement and variable wiring are enumerated compositionally,
not selected from a named list of laws.

## Evidence protocol

Candidate symbols are taken only from the intersection of binary predicate
signatures in training contexts. A candidate must have independently replayed
proofs and verified sufficient premise supports in the configured number of
training contexts. It is then checked afresh against each holdout context.

A holdout check requires only the predicate symbols used by that candidate,
not every symbol in the wider training signature. A verified holdout proof
establishes entailment only in that exact formal context. A verified finite
countermodel refutes the candidate in that context. Missing evidence and
bounded-search exhaustion remain unknown.

The report distinguishes the full candidate-space size, candidates actually
examined, candidates rejected for insufficient training evidence, and
candidates that reached holdout evaluation. The experiment digest includes
the configured search and model-checking budgets.

## Limits

This is bounded induction in a restricted relational Horn fragment, not
unrestricted first-order theorem discovery. It does not infer semantic
equivalence of predicate names across contexts, parse natural language,
discover arbitrary function terms, or establish novelty. The finite holdout
suite is evidence for the supplied experiment, not a universal guarantee.

The next research stage should use verified countermodels to refine the
candidate grammar and search for smaller or structurally different rules,
then preregister a blind benchmark before measuring generalization.
