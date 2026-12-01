"""Load every session file into SQLite (in-memory by default) and answer per-day queries.

Two tables, both generic:
  usage_rows  one row per usage record in the files (raw, repeats allowed)
  prompts     one row per plain user prompt
  tool_calls  one row per tool_use block, keyed by its id (dedupe across split rows): tool name,
              Bash verb, files it read (JSON list, repo-relative), whole-file flag, chars of its tool_result
"""
import hashlib
import json
import os
import sqlite3

from . import parse

# Stored prompt text (also what the labeller sees). Budget = p99 of prompt lengths on the project it was built on.
# Longer prompts keep the start and the end, since a pasted block often has the question before or after it.
PROMPT_HEAD_CHARS = 4983
PROMPT_TAIL_CHARS = 2000


def cut_prompt(text):
    """Text within budget as is; else the first PROMPT_HEAD_CHARS + a marker + the last PROMPT_TAIL_CHARS."""
    if len(text) <= PROMPT_HEAD_CHARS + PROMPT_TAIL_CHARS:
        return text
    cut = len(text) - PROMPT_HEAD_CHARS - PROMPT_TAIL_CHARS
    return f"{text[:PROMPT_HEAD_CHARS]}\n[... {cut} chars cut ...]\n{text[-PROMPT_TAIL_CHARS:]}"


def build(root, is_prompt, db_path=":memory:", repo_root=None):
    con = sqlite3.connect(db_path)
    con.executescript("""
        DROP TABLE IF EXISTS usage_rows; DROP TABLE IF EXISTS prompts; DROP TABLE IF EXISTS tool_calls;
        DROP TABLE IF EXISTS bad_lines;
        CREATE TABLE usage_rows (msg_id TEXT, file TEXT, session TEXT, ts TEXT, day TEXT, hour TEXT, clock TEXT, model TEXT,
            sidechain INT, input INT, output INT, cw INT, cw_5m INT, cw_1h INT, cr INT, fast INT);
        CREATE TABLE prompts (file TEXT, session TEXT, ts TEXT, day TEXT, clock TEXT, text TEXT, excluded_as TEXT,
            prompt_key TEXT);
        CREATE TABLE tool_calls (tool_id TEXT PRIMARY KEY, file TEXT, session TEXT, ts TEXT, day TEXT, clock TEXT, sidechain INT,
            name TEXT, file_paths TEXT, verb TEXT, whole INT, result_chars INT);
        CREATE TABLE bad_lines (file TEXT, n INT);
    """)
    files = 0
    results = {}  # tool_use_id -> chars of its tool_result (first one seen), filled in after all files
    for path in parse.iter_files(root):
        files += 1
        bad = 0
        plain, queued = set(), []  # queued prompts are inserted after the file, to mark repeats of a plain row
        for e in parse.iter_rows(path):
            if e.get("__bad__"):
                bad += 1
                continue
            ts = e.get("timestamp") or ""
            day, hour, clock = parse.local_day(ts) if ts else ("", "", "")
            u = parse.usage_row(e, path)
            if u and day:
                con.execute("INSERT INTO usage_rows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (u["msg_id"], u["file"], u["session"], ts, day, hour, clock, u["model"], u["sidechain"],
                             u["input"], u["output"], u["cw"], u["cw_5m"], u["cw_1h"], u["cr"], u["fast"]))
                for tid, name, inp in parse.tool_uses(e):
                    if tid:
                        verb, paths, whole = parse.file_read(name, inp, repo_root)
                        con.execute("INSERT OR IGNORE INTO tool_calls VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
                                    (tid, path, u["session"], ts, day, clock, u["sidechain"], name,
                                     json.dumps(paths) if paths else None, verb, whole))
            for tid, n in parse.tool_results(e):
                if tid:
                    results.setdefault(tid, n)
            text = parse.user_text(e)
            if text is not None and day:
                plain.add(text.strip())
                add_prompt(con, path, e, ts, day, clock, text, is_prompt)
            q = parse.queued_text(e)
            if q is not None and day:
                queued.append((e, ts, day, clock, q))
        for e, ts, day, clock, q in queued:
            # Typed while the agent worked. Rarely also written as a plain row: keep it, marked, so it counts once.
            add_prompt(con, path, e, ts, day, clock, q, is_prompt, "queued-duplicate" if q.strip() in plain else None)
        if bad:
            con.execute("INSERT INTO bad_lines VALUES (?,?)", (path, bad))
    con.executemany("UPDATE tool_calls SET result_chars = ? WHERE tool_id = ?", ((n, t) for t, n in results.items()))
    ensure_labels(con)  # always present (empty until --label), so saved label queries run on any DB
    con.commit()
    return con, files


def add_prompt(con, path, e, ts, day, clock, text, is_prompt, reason=None):
    e["_file"] = path  # lets the project rule see subagent files
    reason = reason or is_prompt(text, e)
    # Stable across rebuilds, so labels in a saved DB stay on the same prompt.
    key = hashlib.sha1(f"{path}\n{ts}\n{text}".encode("utf-8")).hexdigest()
    con.execute("INSERT INTO prompts (file, session, ts, day, clock, text, excluded_as, prompt_key) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (path, parse.os.path.basename(path).rsplit(".", 1)[0], ts, day, clock,
                 cut_prompt(text), reason, key))


def per_day(con, cutoffs=None):
    """Per-day totals. Usage is deduplicated by message id (MAX of each field per id: the
    billing fields repeat identically per content block, so MAX equals the first row)."""
    cutoffs = cutoffs or {}
    # Rows after a day's cutoff clock time are left out (only for days named in cutoffs).
    keep = " AND NOT (day = :d AND clock > :c)"
    where_u = "WHERE 1=1" + "".join(keep.replace(":d", f"'{d}'").replace(":c", f"'{c}'") for d, c in cutoffs.items())
    where_p = where_u.replace("clock", "clock")
    dedup = f"""
        SELECT day, msg_id, MAX(input) i, MAX(output) o, MAX(cw) cw, MAX(cw_5m) cw5, MAX(cw_1h) cw1,
               MAX(cr) cr, MAX(fast) fast, MAX(file LIKE '%/subagents/%') side
        FROM usage_rows {where_u} GROUP BY msg_id"""
    rows = con.execute(f"""
        SELECT day, COUNT(*) turns,
          SUM(i)/1e6 in_m, SUM(cw)/1e6 cw_m, SUM(cr)/1e6 cr_m, SUM(o)/1e6 out_m,
          SUM(i + 1.25*cw + 0.1*cr + 5*o)/1e6 wM_md,
          SUM(i + 1.25*cw5 + 2.0*cw1 + 0.1*cr + 5*o)/1e6 wM_tier,
          SUM(fast) fast_turns,
          SUM(side) sub_turns,
          SUM(CASE WHEN side THEN i + 1.25*cw + 0.1*cr + 5*o ELSE 0 END)/1e6 sub_wM_md
        FROM ({dedup}) GROUP BY day ORDER BY day""").fetchall()
    raw = dict(con.execute(f"""SELECT day, SUM(input + 1.25*cw + 0.1*cr + 5*output)/1e6
                              FROM usage_rows {where_u} GROUP BY day""").fetchall())
    prompts = dict(con.execute(f"SELECT day, COUNT(*) FROM prompts {where_p} AND excluded_as IS NULL GROUP BY day").fetchall())
    prompts_all = dict(con.execute(f"SELECT day, COUNT(*) FROM prompts {where_p} GROUP BY day").fetchall())
    tools = dict(con.execute(f"SELECT day, COUNT(*) FROM tool_calls {where_p} GROUP BY day").fetchall())
    sub_tools = dict(con.execute(f"SELECT day, COUNT(*) FROM tool_calls {where_p} AND file LIKE '%/subagents/%' GROUP BY day").fetchall())
    out = []
    for r in rows:
        day = r[0]
        out.append({
            "day": day, "turns": r[1], "in_m": r[2], "cw_m": r[3], "cr_m": r[4], "out_m": r[5],
            "wM_md": r[6], "wM_tier": r[7], "wM_raw": raw.get(day, 0.0), "fast_turns": r[8],
            "prompts": prompts.get(day, 0), "prompts_all": prompts_all.get(day, 0),
            "tool_calls": tools.get(day, 0),
            "sub_turns": r[9], "sub_wM_md": r[10], "sub_tools": sub_tools.get(day, 0),
        })
    return out


def price_for(model, prices):
    """The price entry whose key is the longest part of the model id, or None."""
    keys = [k for k in prices if k in model]
    return prices[max(keys, key=len)] if keys else None


def turn_usd(row, p):
    """Dollar cost of one deduped turn: (input, output, cw, cw_5m, cw_1h, cr, fast) with a price entry."""
    i, o, cw, cw5, cw1, cr, fast = row
    rates = p
    if "long" in p and i + cw + cr > p["long"][0]:  # prompt size = everything the model read this turn
        rates = {**p, **p["long"][1]}
    usd = (i * rates["in"] + o * rates["out"] + cr * rates["cr"]
           + (cw - cw1) * 1.25 * rates["in"] + cw1 * 2.0 * rates["in"]) / 1e6  # untiered writes priced as 5 min
    return usd * (p.get("fast", 1.0) if fast else 1.0)


def costs(con, prices, cutoffs=None):
    """Dollar cost per (day, side, model) from deduped turns, and unpriced models with their turn counts.
    -> ({(day, side, model): (turns, usd, wM_tier)}, {model: turns})"""
    cutoffs = cutoffs or {}
    where = "WHERE 1=1" + "".join(f" AND NOT (day = '{d}' AND clock > '{c}')" for d, c in cutoffs.items())
    out, unpriced = {}, {}
    for day, side, model, *row in con.execute(f"""
            SELECT MAX(day), MAX(file LIKE '%/subagents/%'), MAX(model), MAX(input), MAX(output), MAX(cw), MAX(cw_5m),
                   MAX(cw_1h), MAX(cr), MAX(fast) FROM usage_rows {where} GROUP BY msg_id"""):
        p = price_for(model, prices)
        i, o, cw, cw5, cw1, cr, _ = row
        wm = (i + 1.25 * cw5 + 2.0 * cw1 + 0.1 * cr + 5 * o) / 1e6
        if p is None:
            unpriced[model] = unpriced.get(model, 0) + 1
            usd = 0.0
        else:
            usd = turn_usd(row, p)
        n, u, w = out.get((day, side, model), (0, 0.0, 0.0))
        out[(day, side, model)] = (n + 1, u + usd, w + wm)
    return out, unpriced


def ensure_labels(con):
    """labels survives rebuilds (build() does not drop it): one row per prompt and model."""
    con.execute("""CREATE TABLE IF NOT EXISTS labels (prompt_key TEXT, model TEXT, label TEXT,
                   confidence REAL, reason TEXT, ts TEXT, PRIMARY KEY (prompt_key, model))""")


def excluded_prompts(con):
    return con.execute("""SELECT excluded_as, COUNT(*) FROM prompts WHERE excluded_as IS NOT NULL
                          GROUP BY excluded_as ORDER BY 2 DESC""").fetchall()


def cache_tiers(con):
    """Deduplicated cache-write tokens by day and by main/subagent file, split 5m / 1h / untiered.
    untiered = cw minus (5m + 1h): writes the file did not split (priced as 1.25x in wM_md)."""
    return con.execute("""
        SELECT day, side, COUNT(*), SUM(cw5)/1e6, SUM(cw1)/1e6, SUM(cw - cw5 - cw1)/1e6
        FROM (SELECT MIN(day) day, MAX(file LIKE '%/subagents/%') side, MAX(cw) cw, MAX(cw_5m) cw5, MAX(cw_1h) cw1
              FROM usage_rows GROUP BY msg_id)
        GROUP BY day, side ORDER BY day, side""").fetchall()


def prompts_on(con, day, cutoffs=None):
    """Every plain user prompt of one day, counted or not: (clock, reason or None, file kind, text)."""
    c = (cutoffs or {}).get(day, "99:99")
    return con.execute("""SELECT clock, excluded_as, CASE WHEN file LIKE '%/subagents/%' THEN 'sub' ELSE 'main' END, text
                          FROM prompts WHERE day = ? AND clock <= ? ORDER BY ts""", (day, c)).fetchall()


def file_reads(con, since=None):
    """Per file: [reads, subagent reads, sessions (set), whole-file reads, chars]. A call that read k files
    gives each 1/k of its result chars. Sessions: a subagent file counts as its parent session."""
    stats = {}
    for file, session, paths, whole, chars in con.execute(
            "SELECT file, session, file_paths, whole, result_chars FROM tool_calls "
            "WHERE file_paths IS NOT NULL AND result_chars IS NOT NULL AND day >= ?", (since or "",)):
        sub = "/subagents/" in file
        sess = os.path.basename(os.path.dirname(os.path.dirname(file))) if sub else session
        ps = json.loads(paths)
        for p in ps:
            st = stats.setdefault(p, [0, 0, set(), 0, 0.0])
            st[0] += 1; st[1] += sub; st[2].add(sess); st[3] += whole; st[4] += chars / len(ps)
    return stats
