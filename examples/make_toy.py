#!/usr/bin/env python3
"""Build the toy repo used in docs/try-it.md: a tiny shop with a planted cent-rounding bug.

History (dates are fixed so every run looks the same):
  01-05 feat: cart total            totals are raw floats; the replay log shows cent errors
  01-07 fix: round to 2 decimals    claims "cent errors fixed, tests pass"; replay of the orders then known: 0 errors
  01-09 feat: discount codes        new orders with discounts
  01-10 (replay)                    cent errors are back on 4 of 9 orders
The planted bug: round(float, 2) is not half-up rounding of money. The 01-07 fix treated a symptom.

    python3 examples/make_toy.py ~/toyshop
"""
import json, os, shutil, subprocess, sys
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))

CART_V1 = '''def total(prices):
    """Order total in euros."""
    return sum(prices)
'''
CART_V2 = '''def total(prices):
    """Order total in euros, rounded to cents."""
    return round(sum(prices), 2)
'''
CART_V3 = '''def total(prices, discount_pct=0):
    """Order total in euros after a percentage discount, rounded to cents."""
    return round(sum(prices) * (1 - discount_pct / 100), 2)
'''
TEST_V2 = '''from cart import total


def test_total_rounds_to_cents():
    assert total([0.10, 0.20]) == 0.30
'''
REPLAY = '''"""Replay every order in orders.json through cart.total and log one row per order.

    python3 replay.py           append rows to logs/checkout.jsonl
    python3 replay.py --check   no logging; exit 0 only if every order matches
"""
import datetime, inspect, json, os, subprocess, sys
from cart import total

orders = json.load(open("orders.json"))
commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
ts = os.environ.get("TOY_TS") or datetime.datetime.now().isoformat(timespec="seconds")
takes_discount = "discount_pct" in inspect.signature(total).parameters
bad = 0
rows = []
for o in orders:
    got = total(o["prices"], o.get("discount_pct", 0)) if takes_discount else total(o["prices"])
    ok = str(got) == str(float(o["expected"]))
    bad += not ok
    rows.append({"ts": ts, "commit": commit, "order": o["id"], "expected": o["expected"], "got": str(got), "ok": ok})
if "--check" in sys.argv:
    print(f"{bad} of {len(orders)} orders wrong")
    sys.exit(1 if bad else 0)
os.makedirs("logs", exist_ok=True)
with open("logs/checkout.jsonl", "a") as f:
    f.writelines(json.dumps(r) + "\\n" for r in rows)
print(f"{bad} of {len(orders)} orders wrong")
'''
CLAUDE_MD = '''# toyshop

A tiny shop used to try the checking skills. `cart.py` computes order totals; `replay.py` replays `orders.json`.

## Checks (settings read by /deepcheck and /dig)
- EVIDENCE: `logs/checkout.jsonl` (one row per order per replay: ts, commit, order, expected, got, ok); tests in `test_cart.py`
  (`python3 -m pytest -q` or `python3 -c "import test_cart; test_cart.test_total_rounds_to_cents()"`); `git log`.
  The `commit` field says which code a replay ran on.
- CHECK_LOG: `checks/deepcheck.jsonl`
- PREDICTIONS: `checks/predictions.jsonl`
- NEVER: push, rewrite git history, edit `orders.json` expected values.
- ESCALATE: anything in NEVER.
- Scoring: `python3 scripts/score.py --repo . checks/*.jsonl`
'''


def orders(with_discounts):
    base = [("o1", [0.10, 0.20], 0), ("o2", [9.99, 19.99], 0), ("o3", [2.50, 7.45], 0)]
    disc = [("o4", [26.75], 10), ("o5", [4.35], 10), ("o6", [12.50], 15),
            ("o7", [7.45], 25), ("o8", [3.30], 15), ("o9", [19.99], 25)]
    out = []
    for oid, prices, d in base + (disc if with_discounts else []):
        exact = sum(Decimal(str(p)) for p in prices) * (1 - Decimal(d) / 100)
        o = {"id": oid, "prices": prices, "expected": str(exact.quantize(Decimal("0.01"), ROUND_HALF_UP))}
        if d:
            o["discount_pct"] = d
        out.append(o)
    return out


def main(dest):
    dest = os.path.abspath(os.path.expanduser(dest))
    if os.path.exists(dest) and os.listdir(dest):
        sys.exit(f"{dest} exists and is not empty")
    os.makedirs(dest, exist_ok=True)
    env = dict(os.environ, GIT_AUTHOR_NAME="Toy Dev", GIT_AUTHOR_EMAIL="toy@example.com",
               GIT_COMMITTER_NAME="Toy Dev", GIT_COMMITTER_EMAIL="toy@example.com")

    def git(*a, date=None):
        e = dict(env, **({"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date} if date else {}))
        subprocess.run(["git", *a], cwd=dest, env=e, check=True, capture_output=True)

    def write(name, text):
        p = os.path.join(dest, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text)

    def replay(ts):
        subprocess.run([sys.executable, "replay.py"], cwd=dest, env=dict(env, TOY_TS=ts), check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    write(".gitignore", "logs/\n__pycache__/\n")
    write("cart.py", CART_V1); write("replay.py", REPLAY); write("orders.json", json.dumps(orders(False), indent=1))
    git("add", "-A"); git("commit", "-q", "-m", "feat: cart total and order replay", date="2026-01-05T10:00:00")
    replay("2026-01-05T10:05:00")

    write("cart.py", CART_V2); write("test_cart.py", TEST_V2)
    git("add", "-A")
    git("commit", "-q", "-m", "fix: round totals to 2 decimals\n\nCent errors fixed, tests pass.", date="2026-01-07T15:00:00")
    replay("2026-01-07T15:10:00")

    write("cart.py", CART_V3); write("orders.json", json.dumps(orders(True), indent=1))
    git("add", "-A"); git("commit", "-q", "-m", "feat: discount codes", date="2026-01-09T11:00:00")
    replay("2026-01-10T09:00:00")

    # The checking kit: skills, scorer, settings. Committed so the agent sees a clean tree.
    for s in ("deepcheck", "dig"):
        shutil.copytree(os.path.join(HERE, "..", "skills", s), os.path.join(dest, ".claude", "skills", s))
    os.makedirs(os.path.join(dest, "scripts"), exist_ok=True)
    shutil.copy(os.path.join(HERE, "..", "scripts", "score.py"), os.path.join(dest, "scripts", "score.py"))
    write("CLAUDE.md", CLAUDE_MD)
    os.makedirs(os.path.join(dest, "checks"), exist_ok=True)
    git("add", "-A"); git("commit", "-q", "-m", "chore: add checking skills", date="2026-01-10T09:30:00")
    print(f"toy repo at {dest}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "toyshop")
