"""One command: python3 -m sessreport <project> [--db PATH] [--label [--day D] [--limit N]] [--label-report]"""
import argparse
import importlib
import os
import re
import time

from . import label, ollama, store

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fmt(v, w=8, p=1):
    return f"{v:>{w}.{p}f}"


def md_week_table(path):
    """Rows of the MD section 'The week in one table': day -> (wM, prompts).
    Loud: a missing section or zero parsed rows raises, and so does any table row that
    starts with a date but does not parse."""
    out = {}
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if "## The week in one table" not in text:
        raise ValueError(f"{path}: section '## The week in one table' not found")
    start = text.index("## The week in one table")
    end = text.find("\n## ", start + 5)
    end = len(text) if end < 0 else end
    for line in text[start:end].splitlines():
        if not re.match(r"\|\s*\**\s*(?:\w{3}\s+)?\d{2}-\d{2}", line):
            continue
        m = re.match(r"\|\s*\**\s*(?:\w{3}\s+)?(\d{2}-\d{2})[^|]*\|\s*\**([\d.]+)\**\s*\|\s*\**[\d.]+%?\**\s*\|\s*\**(\d+)\**\s*\|", line)
        if not m:
            raise ValueError(f"{path}: unparsed week-table row: {line[:80]}")
        out["2026-" + m.group(1)] = (float(m.group(2)), int(m.group(3)))
    if not out:
        raise ValueError(f"{path}: week table has no rows")
    return out


def run_labels(con, proj, model, args, db):
    """--label: label what is pending (incremental). --label-report: counts and samples."""
    print(f"model {model}   db {db}")
    failed = 0
    if args.label:
        t0 = time.time()
        res = label.run(con, proj, model, ollama.generate_json, day=args.day, limit=args.limit)
        failed = res["failed"]
        per = f"{res['seconds'] / res['labelled']:.2f}s per label" if res["labelled"] else "nothing new"
        print(f"labelled {res['labelled']}   failed {res['failed']}   considered {res['considered']}   "
              f"wall {time.time() - t0:.1f}s   ({per})")
        for key, why in res["errors"]:
            print(f"  failed {key[:12]}: {why}")
    if args.label_report:
        rep = label.report(con, proj, model, day=args.day)
        days = {}
        for day, lab, n in rep["counts"]:
            days.setdefault(day, {})[lab] = n
        names = list(proj.LABELS)
        print(f"\n{'day':<11}" + "".join(f"{n:>10}" for n in names) + f"{'total':>8}")
        tot = {n: 0 for n in names}
        for day in sorted(days):
            row = days[day]
            for n in names:
                tot[n] += row.get(n, 0)
            print(f"{day:<11}" + "".join(f"{row.get(n, 0):>10}" for n in names) + f"{sum(row.values()):>8}")
        print(f"{'TOTAL':<11}" + "".join(f"{tot[n]:>10}" for n in names) + f"{sum(tot.values()):>8}")
        print(f"unlabelled (counted, no label yet): {rep['unlabelled']}")
        for lab, rows in rep["sample"].items():
            print(f"\n== {lab}: {len(rows)} shown")
            for day, clock, _, conf, reason, text in rows:
                cs = "  -- " if conf is None else f"{conf:.2f}"
                print(f"  {day} {clock} conf {cs}  {' '.join(text.split())[:160]}")
                print(f"      why: {reason}")
    if failed:
        raise SystemExit(1)


def print_file_reads(con, repo_root, since, ext):
    stats = store.file_reads(con, since)
    tot = sum(v[4] for v in stats.values())
    print(f"reads {sum(v[0] for v in stats.values())}   chars {tot / 1e6:.1f}M (~{tot / 4e6:.1f}M tokens)"
          + (f"   since {since}" if since else ""))
    print(f"{'file':55} {'reads':>5} {'sub':>4} {'sess':>4} {'whole':>5} {'kchars':>7} {'avg_k':>6} {'size_k':>6} {'%':>5}")
    for p, (n, sub, sess, whole, ch) in sorted(stats.items(), key=lambda kv: -kv[1][4]):
        if ext and not p.endswith(ext):
            continue
        try:
            size = f"{os.path.getsize(os.path.join(repo_root, p)) / 1e3:6.1f}" if repo_root else f"{'':>6}"
        except OSError:
            size = f"{'-':>6}"  # gone, renamed, or outside the repo
        print(f"{p[-55:]:55} {n:5} {sub:4} {len(sess):4} {whole:5} {ch / 1e3:7.0f} {ch / n / 1e3:6.1f} {size} "
              f"{100 * ch / tot if tot else 0:5.1f}")


def main():
    ap = argparse.ArgumentParser(prog="sessreport")
    ap.add_argument("project", help="name of a file in projects/ (e.g. example)")
    ap.add_argument("--db", default=None, help="SQLite file (default: REPO/<project>.db, reused so labels survive; ':memory:' for a throwaway run)")
    ap.add_argument("--list-prompts", metavar="DAY", help="print every prompt of DAY (YYYY-MM-DD) with its count/exclude reason, then exit")
    ap.add_argument("--label", action="store_true", help="label unlabelled counted prompts with the local model, then print the summary")
    ap.add_argument("--label-report", action="store_true", help="counts per day x label, and 5 random examples per label")
    ap.add_argument("--day", metavar="YYYY-MM-DD", help="with --label/--label-report: only this day")
    ap.add_argument("--limit", type=int, metavar="N", help="with --label: at most N prompts this run")
    ap.add_argument("--file-reads", action="store_true", help="files put into context by Read and Bash cat/sed/grep/..., by chars")
    ap.add_argument("--since", metavar="YYYY-MM-DD", help="with --file-reads: only tool calls on or after this day")
    ap.add_argument("--ext", metavar=".md", help="with --file-reads: only show files ending in this (%% stays of all files)")
    ap.add_argument("--model", default=None, help="Ollama model for labels (default: the project's LABEL_MODEL)")
    args = ap.parse_args()
    labelling = args.label or args.label_report

    proj = importlib.import_module(f"projects.{args.project}")
    model = args.model or proj.LABEL_MODEL
    # One DB per project, always the same path: a rebuild keeps labels and saved queries only if the path is reused.
    db = args.db or os.path.join(REPO, f"{args.project}.db")
    if not os.path.isdir(proj.TRANSCRIPTS):
        raise SystemExit(f"transcript folder not found: {proj.TRANSCRIPTS}\n"
                         f"set TRANSCRIPTS in projects/{args.project}.py (ls ~/.claude/projects)")
    cutoffs = getattr(proj, "CUTOFFS", {})
    repo_root = getattr(proj, "REPO_ROOT", None)
    con, files = store.build(proj.TRANSCRIPTS, proj.is_prompt, db, repo_root)
    if labelling:
        return run_labels(con, proj, model, args, db)
    if args.file_reads:
        return print_file_reads(con, repo_root, args.since, args.ext)
    if args.list_prompts:
        rows = store.prompts_on(con, args.list_prompts, cutoffs)
        for clock, reason, kind, text in rows:
            print(f"{clock} {kind:<4} {'COUNT' if reason is None else reason:<20} {' '.join(text.split())[:100]}")
        print(f"{len(rows)} prompts, {sum(1 for r in rows if r[1] is None)} counted")
        return
    days = store.per_day(con, cutoffs)
    prices = getattr(proj, "MODEL_PRICES", {})
    cost, unpriced = store.costs(con, prices, cutoffs)
    usd, sub_usd = {}, {}
    for (day, side, _), (_, u, _) in cost.items():
        usd[day] = usd.get(day, 0) + u
        if side:
            sub_usd[day] = sub_usd.get(day, 0) + u
    for d in days:
        d["usd"], d["sub_usd"] = usd.get(d["day"], 0.0), sub_usd.get(d["day"], 0.0)
    report_md = getattr(proj, "REPORT_MD", None)
    md = md_week_table(report_md) if report_md else {}  # optional: compare with a hand-written report

    print(f"db {db}")
    print(f"files {files}   bad lines {con.execute('SELECT COALESCE(SUM(n),0) FROM bad_lines').fetchone()[0]}")
    print(f"{'day':<11}{'turns':>7}{'wM_md':>8}{'wM_tier':>9}{'wM_raw':>9}{'prompts':>9}{'all':>6}{'tools':>7}{'sub T':>7}{'sub wM':>8}{'sub tl':>7}{'$':>8}{'sub $':>8}"
          + (f"{'MD wM':>8}{'MD pr':>7}{'dwM%':>7}{'dpr%':>7}" if report_md else ""))
    tot = {"wM_md": 0, "wM_tier": 0, "wM_raw": 0, "prompts": 0, "prompts_all": 0, "tool_calls": 0, "turns": 0,
           "sub_turns": 0, "sub_wM_md": 0, "sub_tools": 0, "usd": 0, "sub_usd": 0}
    for d in days:
        mdw, mdp = md.get(d["day"], (None, None))
        dw = (100 * (d["wM_md"] - mdw) / mdw) if mdw else float("nan")
        dp = (100 * (d["prompts"] - mdp) / mdp) if mdp else float("nan")
        print(f"{d['day']:<11}{d['turns']:>7}{fmt(d['wM_md'])}{fmt(d['wM_tier'],9)}{fmt(d['wM_raw'],9)}"
              f"{d['prompts']:>9}{d['prompts_all']:>6}{d['tool_calls']:>7}"
              f"{d['sub_turns']:>7}{fmt(d['sub_wM_md'])}{d['sub_tools']:>7}{fmt(d['usd'], 8, 0)}{fmt(d['sub_usd'], 8, 0)}"
              + (f"{fmt(mdw) if mdw is not None else '':>8}{str(mdp) if mdp is not None else '':>7}"
                 f"{fmt(dw,7,0)}{fmt(dp,7,0)}" if report_md else ""))
        for k in tot:
            tot[k] += d.get(k, 0)
    print(f"{'TOTAL':<11}{tot['turns']:>7}{fmt(tot['wM_md'])}{fmt(tot['wM_tier'],9)}{fmt(tot['wM_raw'],9)}"
          f"{tot['prompts']:>9}{tot['prompts_all']:>6}{tot['tool_calls']:>7}"
          f"{tot['sub_turns']:>7}{fmt(tot['sub_wM_md'])}{tot['sub_tools']:>7}{fmt(tot['usd'], 8, 0)}{fmt(tot['sub_usd'], 8, 0)}")
    print("\nper model: turns, wM_tier (tokens, same weights for every model), $ (list price, MODEL_PRICES)")
    by_model = {}
    for (_, _, model), (n, u, w) in cost.items():
        a = by_model.setdefault(model, [0, 0.0, 0.0])
        a[0] += n; a[1] += w; a[2] += u
    for model, (n, w, u) in sorted(by_model.items(), key=lambda kv: -kv[1][2]):
        print(f"  {model:<24}{n:>7}{fmt(w)}{fmt(u, 9, 0)}" + ("   UNPRICED: add to MODEL_PRICES" if model in unpriced else ""))
    if unpriced:
        print(f"  WARNING: {sum(unpriced.values())} turns on unpriced models count as $0: {', '.join(unpriced)}")
    print("\nprompts left out, by reason:")
    for reason, n in store.excluded_prompts(con):
        print(f"  {n:>5}  {reason}")
    print("\ncache writes (deduped, M tokens): day, file kind, turns, 5m, 1h, untiered")
    t5 = t1 = tu = 0.0
    for day, side, n, c5, c1, cu in store.cache_tiers(con):
        print(f"  {day} {'sub ' if side else 'main'} {n:>5} {c5:>8.2f} {c1:>8.2f} {cu:>8.2f}")
        t5 += c5; t1 += c1; tu += cu
    tot_w = t5 + t1 + tu
    print(f"  share of cache writes: 5m {100*t5/tot_w:.0f}%  1h {100*t1/tot_w:.0f}%  untiered {100*tu/tot_w:.0f}%" if tot_w else "  no cache writes")
    fast = sum(d["fast_turns"] for d in days)
    print(f"\nfast-mode turns: {fast}  (wM_tier counts 1h cache writes at 2x; wM_md at 1.25x)")


if __name__ == "__main__":
    main()
