"""Run from the repo root: python3 -m unittest discover tests -v"""
import json, os, sys, tempfile, time, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["TZ"] = "UTC"; time.tzset()

from sessreport import parse, store
from sessreport.__main__ import md_week_table
from projects import example


def asst(mid, ts, inp=0, out=0, cw=0, cw5=0, cw1=0, cr=0, model="m", tools=(), fast=False):
    u = {"input_tokens": inp, "output_tokens": out, "cache_creation_input_tokens": cw,
         "cache_read_input_tokens": cr,
         "cache_creation": {"ephemeral_5m_input_tokens": cw5, "ephemeral_1h_input_tokens": cw1}}
    if fast:
        u["speed"] = "fast"
    content = [{"type": "tool_use", "id": t} for t in tools] or [{"type": "text", "text": "x"}]
    return {"type": "assistant", "timestamp": ts, "message": {"id": mid, "model": model, "usage": u, "content": content}}


def user(ts, content):
    return {"type": "user", "timestamp": ts, "message": {"content": content}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "s1", "subagents"))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, rows, raw_extra=""):
        with open(os.path.join(self.root, rel), "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
            f.write(raw_extra)

    def build(self):
        con, n = store.build(self.root, example.is_prompt)
        return con, n


class Tokens(Base):
    def test_duplicate_message_id_counted_once(self):
        r = asst("a", "2026-11-01T10:00:00Z", inp=100, out=10)
        self.write("s1.jsonl", [r, r, r])
        con, _ = self.build()
        d = store.per_day(con)[0]
        self.assertEqual(d["turns"], 1)
        self.assertAlmostEqual(d["wM_md"], (100 + 50) / 1e6)
        self.assertAlmostEqual(d["wM_raw"], 3 * 150 / 1e6)  # raw is deliberately not deduped

    def test_formula_md_vs_tier(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1, out=1, cw=100, cw5=20, cw1=80, cr=1000)])
        d = store.per_day(self.build()[0])[0]
        self.assertAlmostEqual(d["wM_md"], (1 + 125 + 100 + 5) / 1e6)
        self.assertAlmostEqual(d["wM_tier"], (1 + 25 + 160 + 100 + 5) / 1e6)

    def test_synthetic_and_no_usage_skipped(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=5, model="<synthetic>"),
                                {"type": "assistant", "timestamp": "2026-11-01T10:00:00Z", "message": {"id": "b"}}])
        self.assertEqual(store.per_day(self.build()[0]), [])

    def test_subagent_usage_included(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1)])
        self.write("s1/subagents/ag.jsonl", [asst("b", "2026-11-01T10:00:00Z", inp=1)])
        self.assertEqual(store.per_day(self.build()[0])[0]["turns"], 2)

    def test_fast_turns(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1, fast=True), asst("b", "2026-11-01T10:01:00Z", inp=1)])
        self.assertEqual(store.per_day(self.build()[0])[0]["fast_turns"], 1)


class Tools(Base):
    def test_tool_id_deduped_across_split_rows(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", tools=["t1"]),
                                asst("a", "2026-11-01T10:00:00Z", tools=["t1", "t2"])])
        self.assertEqual(store.per_day(self.build()[0])[0]["tool_calls"], 2)


class Prompts(Base):
    def test_classification(self):
        cases = {
            "fix the bug": None,
            "look at this <pasted_content id=\"x\">log</pasted_content>": None,
            "<task-notification>done": "task-notification",
            "<command-name>/clear": "slash-command",
            "<local-command-stdout>x": "slash-command-output",
            "<ide_opened_file>f</ide_opened_file>": "ide-opened-file",
            "<ide_opened_file>a</ide_opened_file>\n<ide_opened_file>b</ide_opened_file>": "ide-opened-file",
            "<ide_opened_file>f</ide_opened_file>\nfix the bug": None,
            "<ide_opened_file>f</ide_opened_file>\n<ide_selection>s</ide_selection>\nfix": None,
            "This session is being continued from a previous conversation": "compaction-summary",
            "Another Claude session sent a message": "agent-message",
            "  <agent-message>hi": "agent-message",
            "[Request interrupted by user]": "interrupt-marker",
            "[Request interrupted by user for tool use]": "interrupt-marker",
            "<ide_selection>s</ide_selection>\nwhy is this slow": None,
        }
        for text, want in cases.items():
            self.assertEqual(example.is_prompt(text, {}), want, text)

    def test_subagent_file_is_brief(self):
        self.assertEqual(example.is_prompt("do x", {"_file": "/p/s1/subagents/a.jsonl"}), "subagent-brief")

    def test_user_text_shapes(self):
        self.assertEqual(parse.user_text(user("t", "hi")), "hi")
        self.assertEqual(parse.user_text(user("t", [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}])), "a\nb")
        self.assertIsNone(parse.user_text(user("t", [{"type": "tool_result", "content": "x"}])))
        self.assertIsNone(parse.user_text({"type": "user", "isMeta": True, "message": {"content": "hi"}}))
        self.assertIsNone(parse.user_text({"type": "assistant", "message": {"content": "hi"}}))

    def test_counts_end_to_end(self):
        ts = "2026-11-01T10:00:00Z"
        self.write("s1.jsonl", [user(ts, "real"), user(ts, "<task-notification>x"), asst("a", ts, inp=1)])
        self.write("s1/subagents/ag.jsonl", [user(ts, "brief")])
        con, _ = self.build()
        d = store.per_day(con)[0]
        self.assertEqual((d["prompts"], d["prompts_all"]), (1, 3))
        reasons = dict(store.excluded_prompts(con))
        self.assertEqual(reasons, {"task-notification": 1, "subagent-brief": 1})


def queued(ts, text, kind="human"):
    return {"type": "attachment", "timestamp": ts,
            "attachment": {"type": "queued_command", "prompt": [{"type": "text", "text": text}], "origin": {"kind": kind}}}


class Queued(Base):
    """Prompts typed while the agent works are attachments, not user rows (379 were missed before 11-12)."""
    def test_human_queued_prompt_counts_once(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "first"),
                                queued("2026-11-01T10:01:00Z", "also do this"),
                                queued("2026-11-01T10:02:00Z", "<task-notification>x", kind="task-notification"),
                                queued("2026-11-01T10:03:00Z", "first"),  # repeat of a plain row
                                asst("a", "2026-11-01T10:00:00Z", inp=1)])
        con, _ = self.build()
        rows = con.execute("SELECT text, excluded_as FROM prompts ORDER BY ts").fetchall()
        self.assertEqual(rows, [("first", None), ("also do this", None), ("first", "queued-duplicate")])


class Pricing(Base):
    """wM weighs every model alike; $ uses each model's price (Haiku tokens are not Opus tokens)."""
    P = {"opus-5-5": {"in": 4.0, "out": 20.0, "cr": 0.2, "fast": 2.0}, "opus-5": {"in": 5.0, "out": 25.0, "cr": 0.5},
         "haiku-5-5": {"in": 0.1, "out": 0.5, "cr": 0.01, "long": (100, {"in": 0.5, "out": 2.5, "cr": 0.05})}}

    def test_longest_key_wins(self):
        self.assertEqual(store.price_for("claude-opus-5-5", self.P)["in"], 4.0)
        self.assertEqual(store.price_for("claude-opus-5", self.P)["in"], 5.0)
        self.assertIsNone(store.price_for("claude-sonnet-5-5", self.P))

    def test_turn_usd_tiers_long_and_fast(self):
        # 1M in, 1M out, 1M cw of which 0.5M 1h, 1M cr on Opus 5.5: 4 + 20 + 0.5*1.25*4 + 0.5*2*4 + 0.2
        self.assertAlmostEqual(store.turn_usd((10**6, 10**6, 10**6, 5 * 10**5, 5 * 10**5, 10**6, 0), self.P["opus-5-5"]), 30.7)
        self.assertAlmostEqual(store.turn_usd((10**6, 0, 0, 0, 0, 0, 1), self.P["opus-5-5"]), 8.0)
        self.assertAlmostEqual(store.turn_usd((50, 0, 0, 0, 0, 0, 0), self.P["haiku-5-5"]), 50 * 0.1 / 1e6)
        self.assertAlmostEqual(store.turn_usd((200, 0, 0, 0, 0, 0, 0), self.P["haiku-5-5"]), 200 * 0.5 / 1e6)

    def test_costs_dedup_and_unpriced(self):
        rows = [asst("a", "2026-11-01T10:00:00Z", inp=10**6, model="claude-opus-5-5"),
                asst("a", "2026-11-01T10:00:00Z", inp=10**6, model="claude-opus-5-5"),  # same turn, second block
                asst("b", "2026-11-01T10:01:00Z", inp=10**6, model="claude-sonnet-5-5")]
        self.write("s1.jsonl", rows)
        con, _ = self.build()
        cost, unpriced = store.costs(con, self.P)
        self.assertEqual(cost[("2026-11-01", 0, "claude-opus-5-5")][:2], (1, 4.0))
        self.assertEqual(unpriced, {"claude-sonnet-5-5": 1})


class Audit(Base):
    def test_cache_tiers_split_main_vs_sub(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", cw=100, cw1=100)])
        self.write("s1/subagents/ag.jsonl", [asst("b", "2026-11-01T10:00:00Z", cw=50, cw5=50),
                                             asst("c", "2026-11-01T10:00:00Z", cw=10)])
        rows = {(d, side): (n, c5, c1, cu) for d, side, n, c5, c1, cu in store.cache_tiers(self.build()[0])}
        self.assertEqual(rows[("2026-11-01", 0)], (1, 0, 100 / 1e6, 0))
        self.assertEqual(rows[("2026-11-01", 1)], (2, 50 / 1e6, 0, 10 / 1e6))

    def test_per_day_sub_columns(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1000000, tools=["t1"])])
        self.write("s1/subagents/ag.jsonl", [asst("b", "2026-11-01T10:00:00Z", inp=500000, tools=["t2", "t3"])])
        d = store.per_day(self.build()[0])[0]
        self.assertEqual((d["turns"], d["sub_turns"], d["tool_calls"], d["sub_tools"]), (2, 1, 3, 2))
        self.assertAlmostEqual(d["sub_wM_md"], 0.5)

    def test_prompts_on_lists_counted_and_excluded_with_cutoff(self):
        self.write("s1.jsonl", [user("2026-11-09T09:00:00Z", "typed"), user("2026-11-09T09:05:00Z", "<task-notification>x"),
                                user("2026-11-09T09:20:00Z", "late"), user("2026-11-08T09:00:00Z", "other day")])
        rows = store.prompts_on(self.build()[0], "2026-11-09", {"2026-11-09": "09:10"})
        self.assertEqual([(r[1], r[3]) for r in rows], [(None, "typed"), ("task-notification", "<task-notification>x")])


class Loading(Base):
    def test_bad_lines_counted_not_fatal(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1)], raw_extra="{not json\n\n")
        con, _ = self.build()
        self.assertEqual(con.execute("SELECT SUM(n) FROM bad_lines").fetchone()[0], 2)
        self.assertEqual(store.per_day(con)[0]["turns"], 1)

    def test_local_day_uses_local_timezone(self):
        os.environ["TZ"] = "Etc/GMT-2"; time.tzset()  # UTC+2
        try:
            self.assertEqual(parse.local_day("2026-11-01T23:30:00Z"), ("2026-11-02", "01", "01:30"))
        finally:
            os.environ["TZ"] = "UTC"; time.tzset()

    def test_cutoff_drops_later_rows_that_day_only(self):
        self.write("s1.jsonl", [asst("a", "2026-11-09T09:10:00Z", inp=1), asst("b", "2026-11-09T09:11:00Z", inp=1),
                                asst("c", "2026-11-08T23:00:00Z", inp=1), user("2026-11-09T09:30:00Z", "late")])
        d = {x["day"]: x for x in store.per_day(self.build()[0], {"2026-11-09": "09:10"})}
        self.assertEqual(d["2026-11-09"]["turns"], 1)
        self.assertEqual(d["2026-11-09"]["prompts"], 0)
        self.assertEqual(d["2026-11-08"]["turns"], 1)


class DefaultCommand(Base):
    """The default per-day table: REPORT_MD is optional; a missing transcript folder is loud."""
    def run_cli(self, argv=(), **patch):
        import contextlib, io
        from unittest import mock
        from sessreport import __main__ as m
        out = io.StringIO()
        patch.setdefault("TRANSCRIPTS", self.root)
        argv = list(argv) if "--db" in argv else ["--db", ":memory:"] + list(argv)
        with mock.patch("sys.argv", ["sessreport", "example"] + argv), \
             mock.patch.multiple(example, **patch), contextlib.redirect_stdout(out):
            m.main()
        return out.getvalue()

    def test_default_db_is_one_reused_file(self):
        """No --db: REPO/<project>.db, so a second run keeps labels (they were lost to fresh DB paths before)."""
        from unittest import mock
        from sessreport import __main__ as m, store
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "fix it"), asst("a", "2026-11-01T10:00:00Z", inp=1)])
        repo = tempfile.mkdtemp()
        with mock.patch.object(m, "REPO", repo), mock.patch("sys.argv", ["sessreport", "example"]):
            import contextlib, io
            with mock.patch.multiple(example, TRANSCRIPTS=self.root, REPORT_MD=None), contextlib.redirect_stdout(io.StringIO()):
                m.main()
                db = os.path.join(repo, "example.db")
                con = __import__("sqlite3").connect(db)
                store.ensure_labels(con)
                con.execute("INSERT INTO labels VALUES ('k', 'm', 'steer', NULL, '', '')"); con.commit(); con.close()
                m.main()
        self.assertEqual(__import__("sqlite3").connect(db).execute("SELECT COUNT(*) FROM labels").fetchone()[0], 1)

    def test_table_without_report_md(self):
        ts = "2026-11-01T10:00:00Z"
        self.write("s1.jsonl", [user(ts, "fix it"), user(ts, "[Request interrupted by user]"), asst("a", ts, inp=1)])
        out = self.run_cli(REPORT_MD=None)
        self.assertIn("2026-11-01", out)
        self.assertNotIn("MD wM", out)
        self.assertIn("interrupt-marker", out)

    def test_table_with_report_md(self):
        self.write("s1.jsonl", [asst("a", "2026-11-01T10:00:00Z", inp=1)])
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("## The week in one table\n| 11-01 | 1.0 | 5% | 3 |\n")
        self.addCleanup(os.unlink, f.name)
        out = self.run_cli(REPORT_MD=f.name)
        self.assertIn("MD wM", out)

    def test_missing_transcript_folder_is_loud(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_cli(TRANSCRIPTS=os.path.join(self.root, "nope"))
        self.assertIn("transcript folder not found", str(cm.exception.code))

    def test_list_prompts_counts(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "fix it")])
        from unittest import mock
        with mock.patch.object(example, "CUTOFFS", {}):
            out = self.run_cli(["--list-prompts", "2026-11-01"])
        self.assertIn("1 prompts, 1 counted", out)


class MdTable(unittest.TestCase):
    def test_parse_week_table(self):
        md = ("# t\n## The week in one table\n| Day | wM | % | Prompts |\n|---|---|---|---|\n"
              "| Sun 11-01 | 7.7 | 5% | 98 |\n| **Sat 11-08** | **35.6** | 27% | **232** |\n## Next\n| 11-02 | 1 | 1 | 1 |\n")
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write(md)
        try:
            self.assertEqual(md_week_table(f.name), {"2026-11-01": (7.7, 98), "2026-11-08": (35.6, 232)})
        finally:
            os.unlink(f.name)

    def _tmp(self, md):
        f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        f.write(md); f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_missing_section_is_loud(self):
        with self.assertRaises(ValueError):
            md_week_table(self._tmp("# nothing\n"))

    def test_empty_table_is_loud(self):
        with self.assertRaises(ValueError):
            md_week_table(self._tmp("## The week in one table\n| a | b |\n"))

    def test_broken_row_is_loud(self):
        with self.assertRaises(ValueError):
            md_week_table(self._tmp("## The week in one table\n| 11-01 | n/a | x | y |\n"))


def call(mid, ts, tid, name, inp):
    r = asst(mid, ts, inp=1)
    r["message"]["content"] = [{"type": "tool_use", "id": tid, "name": name, "input": inp}]
    return r


def result(ts, tid, content):
    return user(ts, [{"type": "tool_result", "tool_use_id": tid, "content": content}])


class FileReads(Base):
    def test_file_read_rules(self):
        fr = parse.file_read
        self.assertEqual(fr("Read", {"file_path": "/r/a.md"}, "/r"), (None, ["a.md"], 1))
        self.assertEqual(fr("Read", {"file_path": "/r/a.py", "limit": 50}, "/r"), (None, ["a.py"], 0))
        self.assertEqual(fr("Bash", {"command": "cd /r && cd x ; cat STATUS.md 'docs/b.json'"}), ("cat", ["STATUS.md", "docs/b.json"], 1))
        self.assertEqual(fr("Bash", {"command": "sed -n 1,9p a.py a.py x.rs"}), ("sed", ["a.py"], 0))
        self.assertEqual(fr("Bash", {"command": "cat > out.md <<EOF"}), ("cat", [], 0))
        self.assertEqual(fr("Bash", {"command": "grep x a.py > hits.txt"}), ("grep", [], 0))
        self.assertEqual(fr("Bash", {"command": "python3 a.py"}), ("python3", [], 0))
        self.assertEqual(fr("Edit", {"file_path": "/r/a.py"}), (None, [], 0))

    def test_norm_path_strips_root_siblings_and_worktrees(self):
        n = parse.norm_path
        self.assertEqual(n("/u/Proj/docs/a.md", "/u/Proj"), "docs/a.md")
        self.assertEqual(n("/u/Proj-wt-topics/docs/a.md", "/u/Proj/"), "docs/a.md")
        self.assertEqual(n("/u/Proj/.claude/worktrees/sim-policy/a.py", "/u/Proj"), "a.py")
        self.assertEqual(n("/u/ProjX/a.py", "/u/Proj"), "/u/ProjX/a.py")

    def test_result_chars_split_and_echo_rows_counted_once(self):
        rows = [call("a", "2026-11-01T10:00:00Z", "t1", "Bash", {"command": "cat a.md b.md"}),
                result("2026-11-01T10:00:01Z", "t1", [{"type": "text", "text": "x" * 100}]),
                call("b", "2026-11-02T10:00:00Z", "t2", "Read", {"file_path": "/r/a.md", "limit": 5}),
                result("2026-11-02T10:00:01Z", "t2", "y" * 30),
                call("c", "2026-11-02T10:00:02Z", "t3", "Bash", {"command": "ls"}),
                result("2026-11-02T10:00:03Z", "t3", "z" * 7)]
        echo = {"type": "api-request-blob", "message": {"role": "assistant", "content": rows[0]["message"]["content"]}}
        self.write("s1.jsonl", rows + [echo, {"type": "api-request-blob", "message": rows[1]["message"]}])
        self.write("s1/subagents/agent-1.jsonl", [call("d", "2026-11-02T11:00:00Z", "t4", "Read", {"file_path": "/r/a.md"}),
                                                  result("2026-11-02T11:00:01Z", "t4", "w" * 10)])
        con, _ = store.build(self.root, example.is_prompt, repo_root="/r")
        self.assertEqual(con.execute("SELECT name, verb, file_paths, whole, result_chars FROM tool_calls WHERE tool_id='t3'").fetchone(),
                         ("Bash", "ls", None, 0, 7))
        st = store.file_reads(con)
        # a.md: cat (50 of 100 chars, whole), Read slice (30), subagent Read (10, whole). Sessions: s1 only.
        self.assertEqual(st["a.md"][:2] + [len(st["a.md"][2]), st["a.md"][3], st["a.md"][4]], [3, 1, 1, 2, 90.0])
        self.assertEqual(st["b.md"][0], 1)
        self.assertEqual(store.file_reads(con, "2026-11-02")["a.md"][0], 2)

    def test_cli_file_reads_and_labels_survive(self):
        import contextlib, io, sqlite3
        from unittest import mock
        from sessreport import __main__ as m
        self.write("s1.jsonl", [call("a", "2026-11-01T10:00:00Z", "t1", "Read", {"file_path": os.path.join(self.root, "a.md")}),
                                result("2026-11-01T10:00:01Z", "t1", "x" * 2000)])
        with open(os.path.join(self.root, "a.md"), "w") as f:
            f.write("x" * 3000)
        db = os.path.join(self.root, "t.db")
        argv = ["sessreport", "example", "--db", db, "--file-reads", "--ext", ".md"]
        with mock.patch.multiple(example, TRANSCRIPTS=self.root, REPO_ROOT=self.root), mock.patch("sys.argv", argv):
            with contextlib.redirect_stdout(io.StringIO()):
                m.main()
            con = sqlite3.connect(db)
            con.execute("INSERT INTO labels VALUES ('k', 'm', 'steer', NULL, '', '')"); con.commit(); con.close()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                m.main()
        self.assertIn("reads 1   chars 0.0M", out.getvalue())
        self.assertRegex(out.getvalue(), r"\na\.md\s+1\s+0\s+1\s+1\s+2\s+2\.0\s+3\.0\s+100\.0")
        self.assertEqual(sqlite3.connect(db).execute("SELECT COUNT(*) FROM labels").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
