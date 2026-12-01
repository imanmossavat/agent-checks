import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import score


class ScoreTest(unittest.TestCase):
    def test_due_rows_scored_once(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "p.jsonl")
        rows = [{"prediction": "a", "check": {"cmd": "true", "due": "2026-01-01"}},
                {"prediction": "b", "check": {"cmd": "false", "due": "2026-01-01"}},
                {"prediction": "c", "check": {"cmd": "true", "due": "2999-01-01"}},
                {"claim": "no check"}]
        open(p, "w").writelines(json.dumps(r) + "\n" for r in rows)
        self.assertEqual(len(score.score_file(p, d, "2026-06-01")), 2)
        out = [json.loads(l) for l in open(p)]
        self.assertEqual([r.get("outcome") for r in out], ["held", "wrong", None, None])
        self.assertEqual(score.score_file(p, d, "2026-06-01"), [])


if __name__ == "__main__":
    unittest.main()
