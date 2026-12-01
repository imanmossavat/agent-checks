"""Label user prompts with a local model. Counts come from SQL; the model only labels.

Generic: the label list and the prompt text come from the project (proj.LABELS, proj.label_prompt).
Incremental: a prompt is sent only when labels has no row for (prompt_key, model).
A reply that does not validate is counted as failed and left unlabelled, so the next run retries it.
A failing Ollama call stops the run (loud), keeping the rows already written.
"""
import json
import random
import time

from . import store


class LabelError(ValueError):
    pass


def parse_label(raw, labels):
    """The model's JSON reply -> (label, confidence or None, reason). Raises LabelError on anything off-spec."""
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as e:
        raise LabelError(f"not JSON: {str(raw)[:80]!r}") from e
    if not isinstance(obj, dict):
        raise LabelError(f"not an object: {str(raw)[:80]!r}")
    label = obj.get("label")
    if label not in labels:
        raise LabelError(f"label {label!r} not in {sorted(labels)}")
    conf = obj.get("confidence")  # optional: the model sometimes leaves it out; then stored as NULL
    if conf is not None and (isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0 <= conf <= 1):
        raise LabelError(f"confidence {conf!r} not a number in 0..1")
    reason = str(obj.get("reason") or "").strip()[:300]
    return label, (float(conf) if conf is not None else None), reason


def _scope(day=None, cutoffs=None):
    """WHERE clause over prompts p: counted prompts only, the day if given, and the day cutoffs."""
    sql = "p.excluded_as IS NULL"
    args = []
    if day:
        sql += " AND p.day = ?"
        args.append(day)
    for d, c in (cutoffs or {}).items():
        sql += " AND NOT (p.day = ? AND p.clock > ?)"
        args += [d, c]
    return sql, args


def pending(con, model, day=None, cutoffs=None, limit=None):
    """Counted prompts of this model with no label yet: list of (prompt_key, text), oldest first."""
    where, args = _scope(day, cutoffs)
    sql = f"""SELECT p.prompt_key, p.text FROM prompts p
              WHERE {where} AND NOT EXISTS (SELECT 1 FROM labels l WHERE l.prompt_key = p.prompt_key AND l.model = ?)
              GROUP BY p.prompt_key ORDER BY MIN(p.ts)"""
    rows = con.execute(sql, args + [model]).fetchall()
    return rows[:limit] if limit else rows


def run(con, proj, model, client, day=None, limit=None):
    """Label pending prompts. client(model, prompt) -> text. Returns a summary dict."""
    store.ensure_labels(con)
    cutoffs = getattr(proj, "CUTOFFS", None)
    rows = pending(con, model, day, cutoffs, limit)
    t0 = time.time()
    done, failed, errors = 0, 0, []
    for key, text in rows:
        raw = client(model, proj.label_prompt(text))  # already cut in store  # OllamaError propagates: loud
        try:
            label, conf, reason = parse_label(raw, proj.LABELS)
        except LabelError as e:
            failed += 1
            errors.append((key, str(e)))
            continue
        con.execute("INSERT INTO labels (prompt_key, model, label, confidence, reason, ts) VALUES (?,?,?,?,?,?)",
                    (key, model, label, conf, reason, time.strftime("%Y-%m-%dT%H:%M:%S%z")))
        con.commit()
        done += 1
    return {"considered": len(rows), "labelled": done, "failed": failed, "errors": errors[:5],
            "seconds": round(time.time() - t0, 1)}


def report(con, proj, model, day=None, examples=5, seed=None):
    """Counts per day x label, and up to `examples` random labelled prompts per label."""
    store.ensure_labels(con)
    where, args = _scope(day, getattr(proj, "CUTOFFS", None))
    counts = con.execute(f"""SELECT p.day, l.label, COUNT(*) FROM prompts p
                             JOIN labels l ON l.prompt_key = p.prompt_key AND l.model = ?
                             WHERE {where} GROUP BY p.day, l.label ORDER BY p.day""", [model] + args).fetchall()
    unlabelled = len(pending(con, model, day, getattr(proj, "CUTOFFS", None)))
    rows = con.execute(f"""SELECT p.day, p.clock, l.label, l.confidence, l.reason, p.text FROM prompts p
                           JOIN labels l ON l.prompt_key = p.prompt_key AND l.model = ?
                           WHERE {where} GROUP BY p.prompt_key ORDER BY p.ts""", [model] + args).fetchall()
    rng = random.Random(seed)
    by_label = {}
    for r in rows:
        by_label.setdefault(r[2], []).append(r)
    sample = {k: rng.sample(v, min(examples, len(v))) for k, v in sorted(by_label.items())}
    return {"counts": counts, "unlabelled": unlabelled, "sample": sample}
