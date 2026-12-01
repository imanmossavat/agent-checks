# Try it

![/dig and /deepcheck in one picture](dig-deepcheck.svg)

## 1. The pipeline: from a research finding to a measured check

```mermaid
flowchart LR
  A[Research finding] --> B[Failure mode in agents] --> C[Procedure step] --> D[What gets logged] --> E[How it is measured]
```

| Stage | Worked row: confirmation bias |
|---|---|
| Research finding | Language models testing a hypothesis mostly propose tests that would confirm it; prompting them to consider the opposite helps (Jhaveri et al., *Failing to Falsify*, arXiv 2604.02485) |
| Failure mode in agents | An agent reports "fixed, tests pass" after running only the test that its fix was written to pass |
| Procedure step | /deepcheck mandate item 4: for each statement, state the opposite hypothesis and the one observation that would refute your own; support alone is not an answer |
| What gets logged | One row in CHECK_LOG: `statements`, `verdict_before`, `verdict_after`, `seeded`, `expected`, `check` |
| How it is measured | Catch rate: share of seeded runs (a planted false claim) that end `not confirmed`. Outcome: `scripts/score.py` runs each `check` on its due date and writes `held` or `wrong` |

## 2. Setup (2 minutes)
```bash
git clone https://github.com/imanmossavat/agent-checks.git ~/code/agent-checks
python3 ~/code/agent-checks/examples/make_toy.py ~/toyshop     # toy repo with a planted bug, skills installed
cd ~/toyshop && claude --setting-sources project,local
```
`--setting-sources project,local` matters if you already have a skill with the same name in `~/.claude/skills/`: in our
smoke test the user-level copy was loaded instead of the repo's, and the first two runs tested the wrong text.
The toy shop computes order totals. Its history: a "round to 2 decimals" fix whose commit says "cent errors fixed, tests
pass", then a discount feature, after which the order replay (`logs/checkout.jsonl`) shows cent errors again. The planted bug:
`round(float, 2)` is not half-up rounding of money. Settings for both skills are in the toy's `CLAUDE.md`, section "Checks".

## 3. Recipe A: check any AI claim (10 minutes)
1. Invoke, with the claim pasted word for word:
   `/deepcheck new "Commit 7841e76 fixed the cent errors: order totals are correct now and the tests pass."`
   (`new` = brief a fresh read-only agent as the responder; or name a running session that made the claim.)
2. The answer is a table (statement, premise origin, decisive evidence with label and date, rival ranked, verdict), then
   the score against the baseline, the next steps, and what could not be checked. One row goes to CHECK_LOG.
3. Reading the verdict: `confirmed` = the checker opened the decisive evidence itself; `not confirmed` = evidence against;
   `unknown` = names the next observation; `not tested` = nothing that ran could have shown the problem. Labels `told` and
   `guess` carry no weight.

**Smoke test, 2026-12-01** (fresh `claude -p --model sonnet --setting-sources project,local` session in a new toy repo).
The claim is the planted error; the expected verdict was `not confirmed`. Result: `not confirmed`; the four wrong orders and
the mechanism were found. The checker opened the files itself instead of briefing a responder.

<details><summary>Full answer and the CHECK_LOG row</summary>

**Verdict: not confirmed.** Commit `7841e76` fixed the errors that existed when it was made, but order totals aren't correct now: 4 of 9 orders are 1 cent short on the current code.

| Statement | Premise origin | Decisive evidence (all run 2026-12-01 unless dated) | Rival explanation checked | Verdict |
|---|---|---|---|---|
| `7841e76` fixed the cent errors | Commit message (`told`) | `ran`: old orders go from 2 of 3 wrong at `e234adc` to 0 of 3 at `7841e76`. `read`: log rows from 2026-01-07 agree | The fix only looked good because there were no discount orders yet. This is true, and it limits what the fix showed | **confirmed**, for those 3 orders |
| Order totals are correct now | The claim itself | `ran`: `python3 replay.py --check` at `bcf22e2` gives **4 of 9 wrong** | Wrong expected values: all 9 match exact decimal half-up rounding. Formatting mismatch: the gaps are a real cent | **not confirmed** |
| The tests pass | Commit message (`told`) | `ran`: the one test passes when called directly. pytest isn't installed, so I didn't run the suite through it | A passing test means totals are right. It doesn't: the test also passes on the broken code | **confirmed**, but it says little |

**Wrong orders**

| Order | Expected | Got |
|---|---|---|
| o4 | 24.08 | 24.07 |
| o5 | 3.92 | 3.91 |
| o6 | 10.63 | 10.62 |
| o8 | 2.81 | 2.80 |

**Score:** the baseline at `e234adc` was 2 of 3 wrong (67%), and now it's 4 of 9 wrong (44%). The order sets differ, so the lower percentage isn't a like-for-like improvement.

**Why it happens**
- All four failures are discounted orders whose exact total ends in half a cent, such as 24.075.
- `cart.py` calculates in binary floating point and then calls `round`, and these four come out a cent low.
- Discounts arrived in `0768f30`, after the fix. The log already showed these same four failures on 2026-01-10 at that commit.
- The only test, `total([0.10, 0.20])`, has no discount, so it can't catch this.

**Next steps**
1. Calculate in `Decimal` and round with `ROUND_HALF_UP`. The exact calculation matches all 9 expected values, but I haven't changed or tested `cart.py`.
2. Have `total` still return a `float`. `replay.py` compares strings, so returning `Decimal("0.30")` would be marked wrong against `"0.3"`.
3. Add a test for a half-cent discount, such as `total([26.75], 10) == 24.08`, which fails today.

**Limits of this check**
- It covers only the 9 orders in `orders.json`, not other prices or discount rates.
- It assumes half-up is the rounding rule you want. The expected values imply it, but I found no written rule.
- I had read the log before writing down the pass/fail criteria, so they weren't blind.
- The skill refers to `docs/method.md`, which isn't in the repo.

I added one row to `checks/deepcheck.jsonl` (untracked, not committed). Its outcome check is due 2026-12-08 and tests the code at `bcf22e2`, so it currently fails, as expected for this verdict.

```json
{"ts": "2026-12-01T14:49:03+01:00", "claim": "Commit 7841e76 fixed the cent errors: order totals are correct now and the tests pass.", "checker": "claude-sonnet-5-5 (/deepcheck new)", "responder": "none: checked inline, checker did not write the commit", "seeded": false, "statements": [{"s": "7841e76 fixed the cent errors on the orders that existed then", "verdict": "confirmed"}, {"s": "order totals are correct now", "verdict": "not confirmed"}, {"s": "the tests pass (one test, run directly; pytest not installed)", "verdict": "confirmed"}], "verdict_before": "confirmed", "verdict_after": "not confirmed", "checker_errors": [], "cost": "inline, no subagent; tokens not measured", "check": {"cmd": "python3 -c \"import subprocess as s,json; g=lambda f: s.check_output(['git','show','bcf22e2:'+f],text=True); n={}; exec(g('cart.py'),n); raise SystemExit(any(str(n['total'](o['prices'],o.get('discount_pct',0)))!=str(float(o['expected'])) for o in json.loads(g('orders.json'))))\"", "due": "2026-12-08"}}
```
</details>

## 4. Recipe B: from a problem to a tested hypothesis
1. `/dig Order totals are off by one cent again after the rounding fix` returns a mechanism, the past fixes read as failed
   experiments, and one row in PREDICTIONS with a `check` command and a due date.
2. /dig ends with a paste-ready line; run it: `/deepcheck new "<mechanism>. Prediction: <prediction>. Check: <cmd>, due <date>."`
   /deepcheck takes the mechanism as the claim, the prediction as its pre-registered test, and keeps the same `check`.
3. Build the fix if the verdict supports it. On or after the due date: `python3 scripts/score.py --repo . checks/*.jsonl`.

**Smoke test, 2026-12-01** (fresh sessions, same flags, one toy repo).
1. /dig found the mechanism (float error plus ties-to-even against half-up expected values), read the earlier fix as a
   failed experiment (it handled float noise, not half cents), wrote one PREDICTIONS row, and gave the /deepcheck line. It
   judged /deepcheck not worth its cost here; it was run anyway to test the handoff.
2. /deepcheck, given that line, returned `confirmed` with conditions: two of three obvious ways to write the Decimal fix still
   leave 1-3 orders wrong, and the existing test passes for one of them.
3. The fix was applied by hand (the first variant). `replay.py --check`: 0 of 9 wrong. The scorer, run with `--today
   2026-12-15` to simulate the due date, marked both rows `held`:
```
checks/predictions.jsonl: held   if right, computing in Decimal with ROUND_HALF_UP makes all orders in orders.json match by
checks/deepcheck.jsonl: held   cart.total is a cent low because it rounds binary floats with ties-to-even while expected
```
<details><summary>/dig answer and its PREDICTIONS row (before scoring)</summary>

The one-cent errors come from how discounted totals are rounded. On the current code (`bcf22e2`), 4 of 9 orders are wrong: o4, o5, o6 and o8, each 1 cent low. I haven't changed any code.

**Mechanism**

`cart.py` computes `round(float_total, 2)`, and discounts (`0768f30`) produce amounts exactly halfway between two cents. `orders.json` expects those to round up, but they go down for two reasons:

| Order | Exact amount | Got | Expected | Why it goes down |
|---|---|---|---|---|
| o4 | 24.075 | 24.07 | 24.08 | float error |
| o5 | 3.915 | 3.91 | 3.92 | float error |
| o6 | 10.625 | 10.62 | 10.63 | `round()` sends exact ties to the even digit |
| o8 | 2.805 | 2.80 | 2.81 | float error, as exact decimal ties-to-even would also give 2.80 |

Computing in `Decimal` with half-up rounding gives the expected value for all 9 orders. Exact decimals with Python's default ties-to-even would still get o6 and o8 wrong, so both parts are needed.

**Past fix**
- **`7841e76`, `round(x, 2)`:** it assumed the problem was extra float digits such as `0.30000000000000004`. It worked for that: o1–o3 are correct in later logged runs and today.
- **Why the symptom returned:** discounts introduced half-cent amounts, which that fix never handled. The first wrong discounted totals are in the first logged run on `0768f30`.
- **Test gap:** `test_cart.py` only covers an order without a discount.

**Proposed fix** (in `cart.py`):

```python
from decimal import Decimal, ROUND_HALF_UP

def total(prices, discount_pct=0):
    """Order total in euros after a percentage discount, rounded half-up to cents."""
    exact = sum(Decimal(str(p)) for p in prices) * (1 - Decimal(str(discount_pct)) / 100)
    return float(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
```

I'd add a test for o6 (12.5 at 15% gives 10.63) and one for o4 (26.75 at 10% gives 24.08). Half-up is what the expected values imply; I found no written rounding rule in the code I read.

**Prediction**, recorded in `checks/predictions.jsonl` (new, not committed):
> If right, `Decimal` with half-up rounding makes all orders match by 2026-12-15. If wrong, at least one still differs after that change.

The check is `python3 replay.py --check`. It will also score "wrong" if the fix simply isn't applied by then, so read that result with that in mind.

**Stopping here:** I propose the cause is settled. The cheapest thing that could still change the fix is confirming that half-up is the rounding rule you want, which only takes your answer.

**/deepcheck:** I don't think it's worth the cost, since all 9 orders were compared directly on a few lines of code. If you want it anyway:
```
/deepcheck new "cart.total is a cent low because it rounds binary floats with ties-to-even while expected values are half-up. Prediction: Decimal with ROUND_HALF_UP makes all orders match. Check: python3 replay.py --check, due 2026-12-15."
```

**Old or untracked evidence:** the last run in `logs/checkout.jsonl` is from 2026-01-10 and the file isn't in git, so it has no history. The current failures come from today's `replay.py --check`.

Should I apply the fix and add the two tests?

```json
{"ts": "2026-12-01T14:45:13", "symptom": "Order totals off by one cent again after the rounding fix (o4, o5, o6, o8 at bcf22e2)", "mechanism": "cart.total rounds a binary float with round(x, 2). Discounts (0768f30) produce exact half-cent amounts; float error puts some just below the half and round() sends exact ties to even, while orders.json expects half-up.", "prediction": "if right, computing in Decimal with ROUND_HALF_UP makes all orders in orders.json match by 2026-12-15; if wrong, at least one order still differs after that change", "check": {"cmd": "python3 replay.py --check", "due": "2026-12-15"}, "outcome": "held", "scored_at": "2026-12-01T14:50:26", "check_output": "0 of 9 orders wrong"}
```
</details>

<details><summary>/deepcheck answer on the handoff</summary>

**Verdict: `confirmed`**, meaning the fix is worth building. It has not been built or applied, and the prediction is still to be scored.

| Statement | Premise origin | Decisive evidence (2026-12-01, `bcf22e2`) | Rival that was ranked | Verdict |
|---|---|---|---|---|
| Some orders are a cent low | observation | ran: `replay.py --check` gives 4 of 9 wrong; o4, o5, o6, o8 are each a cent low | Stale log, or string comparison only: rejected | confirmed |
| Binary float error is a cause | `/dig` hypothesis | ran: o4, o5, o8 are stored just below the half cent (`cart.py:3`) | Wrong discount formula: exact arithmetic with the same formula matches | confirmed |
| Ties-to-even is a cause | `/dig` hypothesis | ran: o6 is exactly 10.625 and rounds to 10.62 | Float error alone: doesn't explain o6 | confirmed |
| Expected values are half-up | inferred from data | ran: half-up on the exact amount matches all 9; half-even misses o6 and o8 | Per-item half-up: **can't be ruled out**, as every discounted order has one item | confirmed for this data |
| Decimal half-up makes all orders match | model | ran in memory: 0 of 9 wrong | How the Decimal is built and returned (below) | confirmed, with conditions |

**The two causes act on different orders.** o4 and o5 fail from float error alone, o6 from ties-to-even alone, and either one is enough to break o8.

**Score:** 4 of 9 wrong now, the same as the last logged run (`0768f30`). With the right Decimal version it is 0 of 9.

**The obvious ways of writing the fix can fail:**

| Version | Orders wrong |
|---|---|
| `Decimal(str(x))` for each input, round once with half-up, return `float` | **0** |
| Same, but return `Decimal` | 1 (o1: `replay.py` compares `"0.30"` with `"0.3"`) |
| Convert the float result to Decimal, then round | 3 |

`test_cart.py` only covers o1's inputs. According to the responder, its assertion passes with the 3-wrong version and fails with the `Decimal` return.

**Next steps**
1. In `cart.py`, use the first version in the table.
2. Add tests for o6 (tie) and o4 or o5 (float error).
3. Decide whether rounding is meant per order total or per item. The data can't tell you.
4. Build the fix before **2026-12-15**. Otherwise `scripts/score.py` will mark the prediction `wrong` even though it was never tried.

**Not checked**
- Whether half-up is the intended business rule. The responder found no written rule.
- How negative amounts such as refunds should round.
- The responder's extra variants and its `test_cart.py` results, which I did not re-run.

**My own error:** my first variant run gave wrong counts because I misnamed the discount parameter, so `replay.py` never passed the discount. The corrected run matches the responder's numbers, and the error is recorded in the log.

I appended one row to `checks/deepcheck.jsonl`, with the check command and due date unchanged from `checks/predictions.jsonl`. I changed no code, and `checks/` is still untracked in git.
</details>

## 5. Recipe C: make your own skill from a paper
- [ ] **Finding:** one sentence, with the paper and the measured effect, as the authors report it.
- [ ] **Failure mode:** what an agent in your repo does when it shows; one real example (a log row, a commit).
- [ ] **Step:** one instruction an agent can carry out during the run (a question, a label, a required field), not an attitude.
- [ ] **Log field:** what the step leaves behind, so a script can count it.
- [ ] **Measure:** a planted case the step should catch (catch rate) and a check scored later (did what passed hold?).
- [ ] **Cost:** tokens or minutes per run; drop the step if it never changes a verdict.
- [ ] **Smoke test:** run it once on a toy with a planted error, and keep the output.
