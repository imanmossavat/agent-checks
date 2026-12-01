"""Labelling: parsing, incremental skip, retry, cutoff, persistence, report. Ollama is mocked."""
import json, os, sys, tempfile, time, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["TZ"] = "UTC"; time.tzset()

from sessreport import label, ollama, store
from projects import example


def user(ts, content):
    return {"type": "user", "timestamp": ts, "message": {"content": content}}


def reply(label_name="steer", conf=0.9, reason="why"):
    return json.dumps({"label": label_name, "confidence": conf, "reason": reason})


class Fake:
    """Stands in for ollama.generate_json. replies: list of strings, used in order, then `default`."""
    def __init__(self, replies=(), default=None):
        self.replies = list(replies)
        self.default = default if default is not None else reply()
        self.calls = []

    def __call__(self, model, prompt):
        self.calls.append((model, prompt))
        return self.replies.pop(0) if self.replies else self.default


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, "s1", "subagents"))
        self.db = os.path.join(self.tmp.name, "t.db")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, rows):
        with open(os.path.join(self.root, rel), "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def build(self, db=":memory:"):
        return store.build(self.root, example.is_prompt, db)[0]


class Parse(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(label.parse_label(reply("approve", 0.5, "ok"), example.LABELS), ("approve", 0.5, "ok"))

    def test_reason_optional_and_cut(self):
        got = label.parse_label(json.dumps({"label": "other", "confidence": 1}), example.LABELS)
        self.assertEqual(got, ("other", 1.0, ""))
        long = label.parse_label(json.dumps({"label": "other", "confidence": 1, "reason": "x" * 999}), example.LABELS)
        self.assertEqual(len(long[2]), 300)

    def test_rejects_off_spec(self):
        bad = [
            "not json at all",
            "[1, 2]",
            '"steer"',
            json.dumps({"label": "STEER", "confidence": 0.5}),          # label not in the list
            json.dumps({"confidence": 0.5}),                           # no label
            json.dumps({"label": "steer", "confidence": 1.5}),         # out of range
            json.dumps({"label": "steer", "confidence": "0.9"}),       # string number
            json.dumps({"label": "steer", "confidence": True}),        # bool is not a number
        ]
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(label.LabelError):
                    label.parse_label(raw, example.LABELS)

    def test_confidence_optional(self):
        self.assertEqual(label.parse_label(json.dumps({"label": "steer"}), example.LABELS), ("steer", None, ""))
        self.assertEqual(label.parse_label(json.dumps({"label": "steer", "confidence": None}), example.LABELS)[1], None)

    def test_label_list_is_seven(self):
        self.assertEqual(set(example.LABELS), {"steer", "new_goal", "scope_add", "question", "approve", "paste", "other"})


class Run(Base):
    def test_counted_prompts_labelled_once_then_skipped(self):
        ts = "2026-11-01T10:00:00Z"
        self.write("s1.jsonl", [user(ts, "fix it"), user("2026-11-01T10:01:00Z", "<task-notification>x"),
                                user("2026-11-01T10:02:00Z", "and also add tests")])
        con = self.build(self.db)
        fake = Fake()
        res = label.run(con, example, "m1", fake)
        self.assertEqual((res["considered"], res["labelled"], res["failed"]), (2, 2, 0))
        self.assertEqual(len(fake.calls), 2)  # the task-notification is never sent
        self.assertEqual(con.execute("SELECT COUNT(*) FROM labels").fetchone()[0], 2)
        # second run: nothing new, no model call
        fake2 = Fake()
        res2 = label.run(con, example, "m1", fake2)
        self.assertEqual((res2["considered"], res2["labelled"]), (0, 0))
        self.assertEqual(fake2.calls, [])

    def test_new_model_relabels_same_prompts(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "fix it")])
        con = self.build(self.db)
        label.run(con, example, "m1", Fake())
        res = label.run(con, example, "m2", Fake())
        self.assertEqual(res["labelled"], 1)

    def test_bad_reply_left_unlabelled_and_retried(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "a"), user("2026-11-01T10:01:00Z", "b")])
        con = self.build(self.db)
        res = label.run(con, example, "m1", Fake(replies=["oops", reply("question")]))
        self.assertEqual((res["labelled"], res["failed"]), (1, 1))
        self.assertIn("not JSON", res["errors"][0][1])
        res2 = label.run(con, example, "m1", Fake())
        self.assertEqual((res2["considered"], res2["labelled"]), (1, 1))

    def test_ollama_error_stops_run_and_keeps_rows(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "a"), user("2026-11-01T10:01:00Z", "b")])
        con = self.build(self.db)

        def client(model, prompt):
            if "b" in prompt.split("Message:")[1]:
                raise ollama.OllamaError("down")
            return reply()
        with self.assertRaises(ollama.OllamaError):
            label.run(con, example, "m1", client)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM labels").fetchone()[0], 1)

    def test_day_and_limit(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "a"), user("2026-11-01T10:01:00Z", "b"),
                                user("2026-11-02T10:00:00Z", "c")])
        con = self.build(self.db)
        res = label.run(con, example, "m1", Fake(), day="2026-11-02")
        self.assertEqual(res["labelled"], 1)
        res = label.run(con, example, "m1", Fake(), limit=1)
        self.assertEqual(res["labelled"], 1)
        self.assertEqual(label.run(con, example, "m1", Fake())["labelled"], 1)

    def test_cutoff_applied(self):
        self.write("s1.jsonl", [user("2026-11-09T09:00:00Z", "early"), user("2026-11-09T09:20:00Z", "late")])
        con = self.build(self.db)
        with mock.patch.object(example, "CUTOFFS", {"2026-11-09": "09:10"}):
            res = label.run(con, example, "m1", Fake())
        self.assertEqual(res["labelled"], 1)

    def test_labels_survive_rebuild_of_saved_db(self):
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", "a")])
        label.run(self.build(self.db), example, "m1", Fake())
        con = self.build(self.db)  # rebuild drops prompts, not labels
        self.assertEqual(label.pending(con, "m1"), [])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM labels").fetchone()[0], 1)

    def test_long_prompt_keeps_head_and_tail(self):
        head, tail = store.PROMPT_HEAD_CHARS, store.PROMPT_TAIL_CHARS
        text = "Q1 " + "z" * 10000 + " Q2"
        self.write("s1.jsonl", [user("2026-11-01T10:00:00Z", text), user("2026-11-01T10:01:00Z", "y" * (head + tail))])
        fake = Fake()
        label.run(self.build(self.db), example, "m1", fake)
        bodies = sorted((c[1].split("Message:\n<<<\n")[1].split("\n>>>")[0] for c in fake.calls), key=len)
        self.assertEqual(bodies[0], "y" * (head + tail))  # at the budget: untouched
        cut = len(text) - head - tail
        self.assertEqual(bodies[1], text[:head] + f"\n[... {cut} chars cut ...]\n" + text[-tail:])
        self.assertTrue(bodies[1].startswith("Q1 ") and bodies[1].endswith(" Q2"))


class Report(Base):
    def test_counts_and_samples(self):
        self.write("s1.jsonl", [user(f"2026-11-01T10:0{i}:00Z", f"msg {i}") for i in range(7)]
                   + [user("2026-11-02T10:00:00Z", "other day")])
        con = self.build(self.db)
        # oldest first: six 11-01 messages get steer, the 7th (11-01) and the 11-02 message get approve
        replies = [reply("steer")] * 6 + [reply("approve"), reply("approve")]
        label.run(con, example, "m1", Fake(replies=replies))
        rep = label.report(con, example, "m1", seed=1)
        self.assertEqual(rep["unlabelled"], 0)
        self.assertIn(("2026-11-01", "steer", 6), rep["counts"])
        self.assertIn(("2026-11-01", "approve", 1), rep["counts"])
        self.assertIn(("2026-11-02", "approve", 1), rep["counts"])
        self.assertEqual(len(rep["sample"]["steer"]), 5)
        self.assertEqual(len(rep["sample"]["approve"]), 2)
        self.assertTrue(all(r[2] == "steer" for r in rep["sample"]["steer"]))


class OllamaClient(unittest.TestCase):
    def test_refuses_non_local_host(self):
        with mock.patch("urllib.request.urlopen") as up:
            with self.assertRaises(ollama.OllamaError):
                ollama.generate_json("m", "p", host="https://api.example.com")
            up.assert_not_called()

    def test_request_shape_and_response(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"response": '{"label": "other"}'}).encode()
        with mock.patch("urllib.request.urlopen", return_value=Resp()) as up:
            out = ollama.generate_json("gemma4:12b", "hello")
        req = up.call_args[0][0]
        body = json.loads(req.data.decode())
        self.assertEqual(req.full_url, "http://localhost:11434/api/generate")
        self.assertEqual((body["model"], body["format"], body["stream"], body["options"]["temperature"]),
                         ("gemma4:12b", "json", False, 0))
        self.assertEqual(out, '{"label": "other"}')

    def test_connection_failure_is_loud(self):
        import urllib.error
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")):
            with self.assertRaises(ollama.OllamaError):
                ollama.generate_json("m", "p")

    def test_error_field_is_loud(self):
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"error": "model not found"}'
        with mock.patch("urllib.request.urlopen", return_value=Resp()):
            with self.assertRaises(ollama.OllamaError):
                ollama.generate_json("m", "p")


if __name__ == "__main__":
    unittest.main()


class Cli(unittest.TestCase):
    """The command path: run_labels, --day, exit code 1 on a failed reply. Ollama mocked at generate_json."""
    def setUp(self):
        import io, contextlib
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "tr")
        os.makedirs(self.root)
        self.db = os.path.join(self.tmp.name, "cli.db")
        rows = [user("2026-11-01T10:00:00Z", "fix it"), user("2026-11-02T10:00:00Z", "and also tests")]
        with open(os.path.join(self.root, "s1.jsonl"), "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        self.io, self.cs = io, contextlib

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, argv, client):
        from sessreport import __main__ as m
        out = self.io.StringIO()
        with mock.patch("sys.argv", ["sessreport", "example", "--db", self.db] + argv), \
             mock.patch.object(example, "TRANSCRIPTS", self.root), \
             mock.patch.object(ollama, "generate_json", side_effect=client), \
             self.cs.redirect_stdout(out):
            try:
                m.main()
                code = 0
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def test_label_then_report_and_day_filter(self):
        code, out = self.run_cli(["--label", "--day", "2026-11-02"], lambda m, p: reply("scope_add"))
        self.assertEqual(code, 0)
        self.assertIn("labelled 1   failed 0", out)
        code, out = self.run_cli(["--label-report"], lambda m, p: reply("steer"))
        self.assertEqual(code, 0)
        self.assertIn("unlabelled (counted, no label yet): 1", out)
        self.assertIn("2026-11-02", out)

    def test_failed_reply_exits_1_and_is_retried(self):
        code, out = self.run_cli(["--label"], lambda m, p: "garbage")
        self.assertEqual(code, 1)
        self.assertIn("labelled 0   failed 2", out)
        code, out = self.run_cli(["--label"], lambda m, p: reply("other"))
        self.assertEqual(code, 0)
        self.assertIn("labelled 2   failed 0", out)

    def test_ollama_error_is_loud_in_cli(self):
        def down(m, p):
            raise ollama.OllamaError("down")
        with self.assertRaises(ollama.OllamaError):
            self.run_cli(["--label"], down)
