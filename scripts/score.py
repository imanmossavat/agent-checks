#!/usr/bin/env python3
"""Score checks that were written down earlier: /dig predictions and /deepcheck outcome checks.

Each JSONL row may carry  "check": {"cmd": "<shell command>", "due": "YYYY-MM-DD"}.
The command exits 0 if the prediction or claim held, non-zero if it did not.
Rows that are due and have no "outcome" yet get  "outcome": "held" | "wrong"  and  "scored_at".

    python3 scripts/score.py --repo PATH FILE.jsonl [FILE.jsonl ...]
"""
import argparse, datetime, json, subprocess, sys


def score_file(path, repo, today):
    rows = [json.loads(l) for l in open(path) if l.strip()]
    scored = []
    for r in rows:
        c = r.get("check")
        if not c or r.get("outcome") or c.get("due", "") > today:
            continue
        p = subprocess.run(c["cmd"], shell=True, cwd=repo, capture_output=True, text=True)
        r["outcome"] = "held" if p.returncode == 0 else "wrong"
        r["scored_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        r["check_output"] = (p.stdout + p.stderr).strip()[-300:]
        scored.append(r)
    with open(path, "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    return scored


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--repo", default=".")
    a.add_argument("--today", default=datetime.date.today().isoformat())
    a.add_argument("files", nargs="+")
    args = a.parse_args(argv)
    for f in args.files:
        for r in score_file(f, args.repo, args.today):
            what = r.get("prediction") or r.get("claim") or "?"
            print(f"{f}: {r['outcome']:5}  {what[:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
