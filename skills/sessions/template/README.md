# Session reports: one database, shared queries, dated findings

How we worked with Claude Code (cost, prompts, steering, tool calls), from our own transcripts. Skill: `/sessions`.

## The one database
- **Path:** `TOOL/PROJECT.db` (fill in). Outside git on purpose: it holds raw prompts and pastes, and changes on every refresh.
- **Refresh (seconds):** `cd TOOL && python3 -m sessreport PROJECT`. Rebuilds `usage_rows`, `prompts`, `tool_calls` from
  all transcripts and **keeps `labels`**.
- **Labels (local, optional):** `python3 -m sessreport PROJECT --label --model MODEL`. Labels only prompts that have none.
- **Never** build a new DB per job: a fresh DB starts with no labels. Never commit a `.db`.

## Queries (`queries/`)
Run: `sqlite3 -header -column TOOL/PROJECT.db < docs/sessions/queries/<name>.sql`

| File | Answers |
|---|---|
| `cost_per_session.sql` | wM, turns, prompts, tool calls per session (edit the session list) |
| `keyword_share_per_day.sql` | per day, cost of sessions whose prompts hit given words vs the day total (edit the words) |
| `steer_share.sql` | share of `steer` prompts in keyword sessions vs the rest (edit the words and model) |
| `labels_per_day.sql` | label counts per day; NULL = not labelled yet |

New question: copy the nearest query, change it, save it here with a one-line header comment. Cost is deduped by `msg_id`
and priced like sessreport `wM_tier` (input 1, output 5, cache read 0.1, cache write 1.25 at 5 min, 2 at 1 h).

## Findings (`findings/`)
One file per question: `YYYY-MM-DD-<topic>.md`, 5-15 lines: question, numbers, which query, what it means for how we work.
