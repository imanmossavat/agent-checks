---
name: dig
description: Build the causal picture of a problem whose cause is unknown, BEFORE any claim or fix exists - built already?, past fixes read as failed experiments (if any), the change just before the symptom, dated evidence, and a prediction that is scored later. Use for an unexplained problem, especially one that came back after a fix. Not for checking an existing claim (that is /deepcheck).
---

# /dig

Judged by outcomes (a prediction that held, a fix that stayed fixed), never by length or filled-in headings.
Why (docs/method.md): a fix built on the first plausible explanation treats a symptom; when the symptom returns, the earlier
explanation was wrong or incomplete, and another patch on it repeats the failed experiment.

## Settings (read from the repo's CLAUDE.md section "Checks"; if absent, ask once and add them there)
- EVIDENCE: where the symptom shows (logs, test output, screenshots) and which file records the code version each run used.
- PREDICTIONS: where predictions are written so a script can score them, e.g. `docs/checks/predictions.jsonl`.
- ESCALATE: what needs a person (money, production, irreversible steps).

1. **Known, or built already?** `git log --oneline -S'<name>'` and `git log --grep='<topic>'`, then read the code. An issue or
   doc saying "open" proves nothing. Cause known but not in the code: answer "known, build it" with the pointer and stop.
   Already built: say so; the question becomes why the symptom remains.
2. **Past fixes as failed experiments** (skip if there were none, and say so). For each: what did it assume, what did it predict, why did the symptom return?
   Count the symptom in the logs after each merge, not the fix commits.
3. **What changed just before the symptom started?** Find its first occurrence, then the commits before it.
4. **Does the evidence still hold?** Only for the 3-5 items the conclusion hangs on:
   - Its date, and what code ran then (the run's commit; for a long-running process, its start time).
   - Changed since? `git log --since=<date>` on the whole file and the files it calls, not one function. Untracked input:
     say "no history", never "unchanged".
   - Open the row or output itself, keep the original caveat word for word, and copy anything needed later out of rolling logs.
   - Mind time zones: transcripts and servers may log UTC, git and local logs local time.
   Stale or unknown evidence is a lead, not support: say which conclusion would fall without it.
5. **Mechanism and prediction.** State the causal chain, then before any fix append one JSON line to PREDICTIONS:
   `{"ts", "symptom", "mechanism", "prediction": "if right, <x> within <n runs or date>; if wrong, <y>",
   "check": {"cmd": "<command that exits 0 if the prediction held>", "due": "YYYY-MM-DD"}}`.
   The command must run unattended; `scripts/score.py` scores it on or after `due`.
6. **Stopping is a call you propose**, with the cheapest observation that could still flip it and its cost. While a cheap,
   reversible check remains (log replay, grep, git), do it instead of stopping. Anything in ESCALATE goes to the user.
7. **Hand off to /deepcheck** (offer once, saying whether it is worth its cost here): the claim is your mechanism, the
   pre-registered true/false is your prediction, the `check` is the same command, and the rivals include every past-fix
   explanation from step 2. Paste-ready: `/deepcheck new "<mechanism>. Prediction: <prediction>. Check: <cmd>, due <date>."`

Output (short): mechanism; past fixes (assumed -> why it returned); prediction (the PREDICTIONS row); the paste-ready /deepcheck line; proposed fix; stop
reason; and, only if there is any, the evidence that is stale or has no history.
