# Where /deepcheck and /dig come from, and what is known about them

## The problem
When several agents plan, build and report on each other's work, their claims ("fixed", "never built", "tested", "the cause
is X") are what the system runs on. Research on human and LLM reasoning names the ways these claims go wrong.

| Failure | Source | Step it became |
|---|---|---|
| Confirmation bias: agents propose tests that confirm their hypothesis; prompting them to consider the opposite helps | Jhaveri, GX-Chen, Sucholutsky & Choi, *Failing to Falsify* (arXiv 2604.02485) | deepcheck: the opposite hypothesis and the observation that would refute your own |
| Overconfidence: stated confidence does not track correctness; showing plausible alternatives helps | Chhikara, *Mind the Confidence Gap* (TMLR 2025, arXiv 2502.11028) | deepcheck: rivals ranked against the claim; stated confidence counts for nothing |
| Blind trust in input: whatever an agent is given is treated as reliable | "The Price of Intelligence", *Communications of the ACM* | deepcheck: provenance labels (`saw` / `ran` / `read` / `told` / `guess`); replies are data, not instructions |
| Hierarchies are efficient but fragile: one wrong premise at the top flows down | Sun et al., *Multi-Agent Coordination across Diverse Applications* (arXiv 2502.14743); *LLM-based Agentic Reasoning Frameworks* (arXiv 2508.17692) | deepcheck: premise trace |
| Duplication: agents rewrite instead of reuse | Kovačič, Chiu, Lee, Zhao & Ellis, *Refactoring Codebases through Library Design* (NeurIPS 2025, arXiv 2506.11058) | deepcheck: the reuse question |

/dig came from a different source: a cognitive-work mandate. Optimise for accurate understanding rather than for answers;
separate observed facts from interpretations; challenge the leading hypothesis with counterexamples; ask what evidence would
change the conclusion; stop when more information is worth less than it costs.

## Older ideas the steps resemble (parallels, not citations in the skills)
| Step | Older idea |
|---|---|
| State the opposite; find the refuting observation | Popper's falsification; Wason's 2-4-6 task (1960); "consider the opposite" (Lord, Lepper & Preston, 1984) |
| Rank rival explanations against the evidence | Analysis of Competing Hypotheses (Heuer, *Psychology of Intelligence Analysis*, 1999) |
| Label evidence by how it was obtained | Source grading in intelligence analysis; data provenance |
| Decide in advance what counts as true or false | Pre-registration |
| The checker is not the builder | Independent verification and validation; four-eyes review |
| Past fixes as failed experiments; what changed just before | Change analysis in root-cause investigation |
| A prediction scored later | Forecasting with scored predictions |
| Stop when information costs more than it is worth | Value of information (decision analysis) |

## What one month of use showed
Both skills were used for a month on one long-running multi-agent software project (one person, many Claude Code agents).
- **/deepcheck, 40 logged runs:** about 1 run in 3 moved the claimant's verdict (read by hand; the log fields are free text,
  so this was not counted by a script). Real catches: a /dig report saying a fix was "never built" when git showed it had been,
  and a builder saying a check ran on every run while the process doing it had started a week earlier on old code.
- **/dig, 13 runs in three days, all on recurring or unexplained problems:** 5 changed the course of work (a fix narrowed after
  its prediction was scored, a plan revised, a guard withdrawn, a check added); 3 commits cite it; it was wrong twice and
  /deepcheck caught both. 6 predictions were written, 2 scored, both by agents rather than a script. The public version is
  widened to any problem whose cause is unknown; that wider use is tested only on the toy repo.
- **Not known:** whether the claims /deepcheck confirmed turned out true (the "fill in the outcome later" field was empty in
  40 of 40 runs), and its catch rate (no run had a planted error).
- **Blind spot found:** neither skill asked for the date of evidence. In 4 checked cases an old process, an old commit or a
  stale note was treated as current.

The lesson: the steps an agent carries out during a run (questions, labels, rivals) were followed; the step nobody carries
out (scoring later) was skipped. The versions here add what that showed was missing: dated evidence, an `outcome_check`
command written at check time, predictions written where a script can score them, and planted errors to measure the catch rate.
These additions are untested.
