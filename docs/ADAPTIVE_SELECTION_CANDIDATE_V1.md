# Structural adaptive selection candidate v1

Candidate v1 is an isolated research policy, not the production resolver default.
It refines the v0 factoring rule using structural clause load:

- retain FIFO for a small factoring problem;
- choose weighted when a factoring opportunity coexists with at least three
  multi-literal clauses or at least ten total clauses;
- retain the existing equality and multi-literal fallbacks otherwise.

The thresholds were motivated by the public factoring/noise crossover sweep.
This is therefore a tuning hypothesis. The new generated validation corpus is
public and locally authored, not blind or independently curated. Do not promote
the policy based on this benchmark alone. All refutations still require
independent certificate replay.
