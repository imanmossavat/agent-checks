---
name: dig
description: Build the causal picture of a recurring problem BEFORE any claim or fix exists - past fixes read as failed experiments, the change just before the symptom, dated evidence, and a prediction that is scored later. Use for a symptom that came back after a fix. Not for checking an existing claim (that is /deepcheck).
---

# /dig

Judged by outcomes (a prediction that held, a fix that stayed fixed), never by length or filled-in headings.
Why (docs/method.md): a returning symptom means the earlier explanation was wrong or incomplete; another patch on the same
explanation repeats the failed experiment.

## Settings (fill in once when you copy this skill)
- EVIDENCE: where the symptom shows (logs, test output, screenshots) and which file records the code version each run used.
- PREDICTIONS: where predictions are written so a script can score them, e.g. `docs/checks/predictions.jsonl`.
- ESCALATE: what needs a person (money, production, irreversible steps).

1. **Known, or built already?** `git log --oneline -S'<name>'` and `git log --grep='<topic>'`, then read the code. An issue or
   doc saying "open" proves nothing. Cause known but not in the code: answer "known, build it" with the pointer and stop.
   Already built: say so; the question becomes why the symptom remains.
2. **Past fixes as failed experiments.** For each: what did it assume, what did it predict, why did the symptom return?
   Count the symptom in the logs after each merge, not the fix commits.
3. **What changed just before the symptom started?** Find its first occurrence, then the commits before it.
4. **Does the evidence still hold?** Only for the 3-5 items the conclusion hangs on:
   - Its date, and what code ran then (the run's commit; for a long-running process, its start time).
   - Changed since? `git log --since=<date>` on the whole file and the files it calls, not one function. Untracked input:
     say "no history", never "unchanged".
   - Open the row or output itself, keep the original caveat word for word, and copy anything needed later out of rolling logs.
   - Mind time zones: transcripts and servers may log UTC, git and local logs local time.
   Stale or unknown evidence is a lead, not support: say which conclusion would fall without it.
5. **Mechanism and prediction.** State the causal chain, then before any fix write to PREDICTIONS: "if this is right,
   <query or log row> shows <x> within <n runs or date>; if wrong, <y>", with the query itself so it can be run unattended.
6. **Stopping is a call you propose**, with the cheapest observation that could still flip it and its cost. While a cheap,
   reversible check remains (log replay, grep, git), do it instead of stopping. Anything in ESCALATE goes to the user.
7. **Offer /deepcheck once**, saying whether you think it is worth its cost here and why.

Output (short): mechanism; past fixes (assumed -> why it returned); prediction and where it is recorded; proposed fix; stop
reason; and, only if there is any, the evidence that is stale or has no history.
