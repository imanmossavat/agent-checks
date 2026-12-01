# sessreport

**See how you actually work with Claude Code: per day, from your own transcripts, on your own machine.**

Claude Code writes every session to `~/.claude/projects/<folder>/*.jsonl`. `sessreport` reads those files into one SQLite database and gives you numbers you can trust:

- **Tokens per day**, weighted by price, with prompt-cache writes priced per tier (5 min vs 1 h)
- **Your prompts**: only the messages you typed. Hook output, slash-command echoes, subagent briefs, agent messages and compaction summaries are left out, and each one gets a reason
- **Tool calls and turns** per day, with the subagent share in `sub T` (turns), `sub wM` (weighted M tokens) and `sub tl` (tool calls); "sub" means the row came from a `subagents/` file
- **Optional prompt labels** (steer, new goal, scope added, question, approve, paste) from a **local** model through Ollama. Nothing leaves your machine.

It uses only the Python 3.9+ standard library. You don't need to `pip install` anything or have an API key.

> Status: personal tool, early. Built and checked by a hand count against one project (about 80 sessions, 10 days), then run unchanged on three more. Tested by 50 unit tests. See [Open](#open) before relying on labels.

---

## Why

Questions it answers with a query instead of a guess:

- Which days burned the most tokens, and did they produce anything?
- How often did I have to correct the agent (`steer`) compared with giving it new work?
- Do my prompts drift toward `scope_add` late in a session?
- How much goes to subagents compared with the main chain?

Counting is plain SQL. A model is used only to put a label on free text, and that runs locally.

---

## Quick start

```bash
git clone https://github.com/imanmossavat/agent-checks.git agent-checks && cd agent-checks

# 1. Tell it about your project: copy the example and point it at your transcripts
cp projects/example.py projects/myproj.py
#    edit TRANSCRIPTS = os.path.expanduser("~/.claude/projects/-Users-me-myproj")
#    (projects/myproj.py is git-ignored: your paths stay out of git)

# 2. Per-day table: turns, weighted tokens, prompts, tool calls, what was left out and why
python3 -m sessreport myproj

# 3. See every prompt of one day, with what was counted and why the rest was left out
python3 -m sessreport myproj --list-prompts 2026-11-08

# 4. Query the database yourself (every run writes myproj.db here, git-ignored)
sqlite3 myproj.db "select day, count(*) from prompts where excluded_as is null group by day"
```

**One database per project.** Every run rebuilds `<project>.db` in this folder from all transcripts in about 2 s, and keeps
the `labels` table. Keep using that one file: a new `--db` path starts with no labels (that is how labels got lost before).

Your transcript folder is your project path with `/` replaced by `-`. Run `ls ~/.claude/projects` to find it.

### Labels (optional, local)

```bash
ollama pull gemma4:12b                      # any local model that can reply in JSON
python3 -m sessreport myproj --label        # labels only prompts that have no label yet
python3 -m sessreport myproj --label-report # counts per day x label, plus 5 random examples per label
```

- **Incremental.** A second run labels 0. A reply that doesn't validate is counted as failed and retried on the next run. If Ollama is unreachable, the run stops loudly.
- **Stays local.** It only calls `localhost:11434`.
- **Changeable.** Change the label set or the instruction in your project file (`LABELS`, `label_prompt`, `LABEL_MODEL`), or pass `--model` for a single run.
- **Check before trusting.** On one project, labelling a busy day took about 5 min with `gemma4:12b`. Confidence values carried no signal, so spot-check the examples `--label-report` prints.

---

## Commands

| Command | What it does |
|---|---|
| `python3 -m sessreport P` | Per-day table (turns, weighted tokens, prompts, tool calls), excluded prompts by reason, cache-tier split. With `REPORT_MD` set, also compares with a hand-written MD |
| `--list-prompts DAY` | Every prompt of that day, marked `COUNT` or with the reason it was left out |
| `--file-reads [--since DAY] [--ext .md]` | Files put into context by Read and Bash `cat`/`sed`/`head`/`tail`/`grep`/`awk`/`wc`, ranked by chars: reads, subagent reads, sessions, whole-file reads, chars, avg chars per read, current file size, % of all read chars. `--ext` only filters the list; % stays of all files |
| `--db PATH` | SQLite file (default: `<P>.db` here, reused so labels survive, git-ignored; `:memory:` for a throwaway run) |
| `--label [--day D] [--limit N] [--model M]` | Label prompts that have no label yet, locally |
| `--label-report [--day D]` | Label counts per day, plus random examples to check |

---

## Ask in plain words: the `/sessions` skill

A Claude Code skill that answers questions about your sessions from the one database, with saved SQL, and keeps a dated
note of each answer. Once set up, in Claude Code from your project folder, type `/sessions` followed by your question:

```
/sessions how much did the login work cost this week
/sessions what share of my prompts were steer on 11-11 vs 11-08
/sessions how much went to subagents per day since 11-09
```

Claude will then:
1. Refresh the shared database (about 2 s).
2. Label any days that have no labels yet, if your question needs labels like steer.
3. Use one of the saved queries, or write and save a new one.
4. Check 3 rows by hand.
5. Give you the numbers and save a short note in `docs/sessions/findings/`.

You don't have to type the command. Asking something like "how much did we spend on the login work?" should also start the
skill, because its description matches that kind of question.

**Set it up in a repo** (after the Quick start above works for that project):

```bash
cd ~/code/myproj
mkdir -p .claude/skills/sessions docs/sessions
cp ~/code/agent-checks/skills/sessions/SKILL.md .claude/skills/sessions/
cp -R ~/code/agent-checks/skills/sessions/template/ docs/sessions/
```

Then fill in the **Settings** block at the top of `.claude/skills/sessions/SKILL.md` (tool folder, project name, label
model) and the path in `docs/sessions/README.md`. The query templates use example words (`login`, `auth`) and placeholder
session ids: edit them, or let the skill copy and adapt them. Keep the `.db` out of the repo: it holds your raw prompts.

---

## The database

| Table | One row per |
|---|---|
| `usage_rows` | assistant turn (deduped by `message.id`): model, input, output, cache read, cache write 5m / 1h |
| `prompts` | user row: text, day, clock, `excluded_as` (NULL = counted), `prompt_key` |
| `tool_calls` | tool use (deduped by id): time, `sidechain`, `name`, `verb` (Bash: first word after any `cd X &&`), `file_paths` (JSON list of repo-relative files it read, or NULL), `whole` (1 = whole file: Read without `limit`, or `cat`), `result_chars` (length of its tool_result text) |
| `labels` | (`prompt_key`, `model`): label, confidence, reason |
| `bad_lines` | file with JSON lines that could not be read (reported, never silently skipped) |

`labels` exists in every database (empty until `--label`), so saved label queries run anywhere.

### Counting rules

- **One usage row per `message.id`.** Claude Code writes one line per content block, each repeating the same usage, so naive sums count it two or three times.
- `<synthetic>` rows are skipped.
- **Weighted tokens (wM).** Input counts 1×, output 5×, cache read 0.1×, cache write 1.25× at 5 m and **2×** at 1 h. The number is relative to input price, in millions. Many hand tallies price every cache write at 1.25× and come out low.
- **Prompts typed while the agent works** are not user rows: Claude Code stores them as an `attachment` of type
  `queued_command` with `origin.kind = "human"`. They are counted too (before 11-12 they were missed: 324 of 1,785 on one
  project). If the same text also appears as a plain user row in that file, the copy is marked `queued-duplicate`.
- **wM is tokens, not money.** The same weights apply to every model, so a Haiku token counts as much as an Opus
  token. Use it to compare token volume across days. For money, use the **`$`** columns: each turn is priced with its
  model's list price from `MODEL_PRICES` in your project file (input, output and cache read per model; cache writes
  1.25x / 2x input; higher rates above a prompt size where a model has them; fast mode 2x). On Opus and Sonnet 5.5 a
  cache read costs 0.05x input, not the 0.1x in wM. A model with no price entry is listed as `UNPRICED`, with a warning,
  and counts as $0; it is never guessed. The report also prints turns, wM and $ per model.
- **File reads.** A Read call reads its `file_path`. A Bash call counts when its verb is `cat`, `sed`, `head`, `tail`,
  `grep`, `awk` or `wc` and it has no heredoc (`<<`) or ` > ` redirect; it reads every path in the command ending in
  `.md`, `.py`, `.json`, `.sql`, `.txt`, `.yaml` or `.toml`. A call that reads several files gives each an equal share
  of its result chars. Paths lose `REPO_ROOT`, sibling checkouts (`REPO_ROOT-*/`) and `.claude/worktrees/*/` prefixes.
  Rows of type `api-request-blob` repeat earlier calls and results; counting by tool id keeps them out (a script that
  pairs calls line by line counts about 10% of reads twice).
- **A typed prompt** is a user row that is not injected by the harness. Your project's `is_prompt()` decides, and returns a reason when it rejects a row, so `--list-prompts` can show why.

---

## Your project file

Everything project-specific lives in `projects/<name>.py`. The core (`sessreport/`) knows no project.

| Name | Needed for | Purpose |
|---|---|---|
| `TRANSCRIPTS` | all | transcript folder |
| `is_prompt(text, entry)` | all | `None` if typed by you, else a reason string |
| `CUTOFFS` | all (may be `{}`) | `{"YYYY-MM-DD": "HH:MM"}`: count a day only up to that time |
| `LABELS`, `label_prompt`, `LABEL_MODEL` | labels | label set, instruction, default model |
| `MODEL_PRICES` | `$` columns (may be `{}`) | `$` per million tokens per model; see `projects/example.py`. Update it when prices or models change |
| `REPO_ROOT` | `--file-reads` (optional, `None`) | repo checkout: stripped from read paths; file sizes are read here |
| `REPORT_MD` | optional (`None`) | hand-written MD with a "## The week in one table" section to compare with |

`projects/example.py` is the template. Its `AGENT_PREFIXES` and `INJECTED` lists cover the harness text seen in Claude Code in late 2026 (task notifications, slash commands, compaction summaries, interrupt markers, agent messages). If `--list-prompts` shows harness text marked `COUNT`, add its prefix to `INJECTED` in your copy.

Only `projects/example.py` and `projects/__init__.py` are tracked; every other file in `projects/` is git-ignored, so your transcript paths and notes stay local.

---

## Layout

```
sessreport/   parse.py (streaming JSONL), store.py (SQLite + queries), label.py, ollama.py, __main__.py (CLI)
projects/     example.py (tracked); your own project files (git-ignored)
skills/       sessions/SKILL.md (generic /sessions skill) and template/ (docs/sessions README, 4 queries, findings/)
tests/        python3 -m unittest discover tests
```

Prior art read while building it (not bundled): a Rust transcript parser and a Python session indexer. Their dedupe and cache-tier rules were adopted.

---

## Open

**Before labels can be trusted**
1. Spot-check 20 prompts per label. Try a bigger model (e.g. `gemma4:26b`) only if the small one is often wrong.
2. Long IDE selections: `--list-prompts` shows only the first 100 chars (the selection, not the question), and prompts over 6,983 chars (p99) keep the first 4,983 + last 2,000, so a question in the middle of a paste is still lost.
3. Prompts typed while the agent works are counted since 11-12. An existing database has them without labels until you run `--label` again.

**Costs**
4. `MODEL_PRICES` is a hand-kept copy of list prices (checked 2026-11-03). Haiku 5.5's cache-read price is not listed; 0.1x input is assumed. Update it when prices or models change.
5. The saved queries in `skills/sessions/template/queries/` still use wM weights (every model alike). A per-model `$` version is still to do.
6. `wM_tier` in the per-day table leaves out cache writes that are not split into 5 min / 1 h (the `$` columns include them). None seen so far.

**Worktrees**
7. Find the transcript folder from a repo path (`--repo ~/code/x`) instead of editing a file, and also read that repo's git worktree folders (each has its own folder under `~/.claude/projects`). Until then `--file-reads` misses their calls (under 1% of reads on one project).

**Later**
8. A stable prompt key (it only matters if transcript files move).
9. Per-session checks: was the plan followed, did scope grow, was each claim backed by evidence.

---

## Credits

The parsing rules were checked against two earlier open-source projects, claude-session-index and claude-session-parser
(not vendored here). If you only want cost per day, ccusage is the better tool.

---

## License

MIT, see [LICENSE](../LICENSE).
