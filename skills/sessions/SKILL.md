---
name: sessions
description: Answer a question about how we worked with Claude Code in this repo (cost per day or session, prompts, steering, subagent share, tool calls) from the one shared sessreport database, with saved SQL, and write the finding to docs/sessions/findings/. Use instead of building a new sessreport DB.
argument-hint: <question, e.g. "how much did the login work cost this week">
---

# Session reports

Question: $ARGUMENTS

## Settings (fill in once when you copy this skill)
- TOOL: path to your agent-checks checkout, e.g. `~/code/agent-checks`
- PROJECT: your project file name in `TOOL/projects/` (without `.py`), e.g. `myproj`
- DB: `TOOL/PROJECT.db` (the default; keep it, a new path starts with no labels)
- DOCS: `docs/sessions/` in this repo (README, `queries/`, `findings/`)
- MODEL: label model, e.g. `gemma4:12b`; keep it fixed so old and new labels compare

## Steps
1. Read `DOCS/README.md` (DB path, queries, past findings).
2. Refresh the one DB (seconds, keeps labels): `cd TOOL && python3 -m sessreport PROJECT`.
   Never pass another `--db` path; never copy the DB into this repo (it holds raw prompts).
3. Question needs labels (steer, scope_add ...) and `queries/labels_per_day.sql` shows NULLs for the days asked: run
   `timeout 600 python3 -m sessreport PROJECT --label --model MODEL` in the foreground (local Ollama only), and say in the
   answer that it ran and for how long. A detached label run can hold the CPU for an hour while other work runs. Ollama down: say so,
   answer without labels.
4. Use a query from `DOCS/queries/`: `sqlite3 -header -column DB < DOCS/queries/<name>.sql`. None fits: copy the
   nearest, change it, save it there with a one-line header comment.
5. Spot-check 3 rows by hand (`python3 -m sessreport PROJECT --list-prompts DAY`, or the transcript) before trusting a number.
6. Write `DOCS/findings/YYYY-MM-DD-<topic>.md` (5-15 lines: question, numbers, query file, meaning) and add one line to
   the README findings list. Report the numbers, not that queries ran.

Labels come from a small local model: give counts of 10+ only, and quote 2-3 example prompts when a label carries a claim.
