---
name: research-loop
description: Run open-ended investigations, proof searches or optimization experiments with competing hypotheses, falsification and reproducible best results. Use for research or explicit /research-loop requests.
---

# Research loop

Fit the investigation to the question. A direct counterexample may finish it.
This skill alone starts no Goal, schedule or extra budget.

## Choose a test that could change the answer

Identify the claim or metric, validity constraints, and what evidence would
change the decision. Start from a reproducible baseline when comparison matters.
Preserve the best valid artifact separately from trials. Reuse existing project
records and raw logs. For long searches record enough to resume, for example:

    hypothesis | prediction | input/version/seed | measured result | evidence | decision

Prefer a cheap discriminating experiment before scaling. Separate a broken
measurement from a failed hypothesis. If repeated trials produce no information,
change the assumption, representation, input regime or method. Do not count
cosmetic variations as independent evidence.

## Adapt the method

- Proof or general claim: identify the weakest implication. Try a minimal
  counterexample, boundary case or symmetry break. Distinguish checked cases,
  conjectures, conditional results and a proof. Verify a decisive counterexample
  against the exact statement before ending the search.
- Optimization: freeze evaluation rules and compare like with like. Check
  correctness before scoring. For noisy gains repeat a paired comparison or
  use a withheld case when feasible. Keep the incumbent if the gain disappears.
  Distinguish local scores from official evaluation and submission.
- Diagnosis: predict an observation that separates the leading explanations.
  Change one relevant variable when possible. Recheck the original symptom
  under the intended operating conditions.

## Decide whether to continue

Keep going when a feasible next test could materially alter the requested
result. Honor user-specified search horizons and limits. If no justified route
remains, document what the evidence rules out, what remains unknown and the
specific new input that could reopen the search. Never infer impossibility
from budget exhaustion. For a bounded answer stop once the requested claim is
settled. For a requested ongoing search retain the best result across attempts.
Report the strongest evidence, reproducible inputs and remaining uncertainty.
