"""Example project file. Copy it to projects/<name>.py and set TRANSCRIPTS.

Holds everything project-specific: the transcript folder, the rule that tells a
typed prompt from harness or agent text, and the label set. sessreport/ knows no project.
Your own copies are git-ignored (see .gitignore); only this example is tracked.
"""
import os
import re

# Your project path with "/" replaced by "-". Run: ls ~/.claude/projects
TRANSCRIPTS = os.path.expanduser("~/.claude/projects/-Users-me-myproject")

# Optional: the repo checkout. --file-reads strips it from paths (also sibling checkouts REPO_ROOT-*/) and reads file sizes here.
REPO_ROOT = None

# Optional: a hand-written MD with a "## The week in one table" section to compare against.
REPORT_MD = None

# Optional: {"YYYY-MM-DD": "HH:MM"} counts that day only up to that local clock time.
CUTOFFS = {}

# Prefixes of user rows written by another agent, not typed by the user.
AGENT_PREFIXES = (
    "Another Claude session sent a message",
    "<agent-message",
    "[Subagent hand-back]",
)

# Text the Claude Code harness writes into user rows (not typed by the user).
# Typed text with pasted content or an IDE selection is kept (it is a real prompt).
INJECTED = (
    ("<task-notification>", "task-notification"),
    ("<command-name>", "slash-command"),
    ("<local-command-stdout>", "slash-command-output"),
    ("<local-command-caveat>", "slash-command-output"),
    ("This session is being continued from a previous", "compaction-summary"),
    ("[Request interrupted by user", "interrupt-marker"),
)


def is_prompt(text, entry):
    """Return None when the text is a real prompt, else the reason it is left out."""
    t = text.lstrip()
    if "/subagents/" in entry.get("_file", ""):
        return "subagent-brief"  # Claude wrote these to a subagent; not typed by the user
    for p in AGENT_PREFIXES:
        if t.startswith(p):
            return "agent-message"
    if t.startswith("<ide_opened_file>"):
        # The IDE event comes first, the user's own text after it: only an event with nothing after it is left out.
        rest = re.sub(r"^(?:\s*<ide_opened_file>.*?</ide_opened_file>)+", "", t, flags=re.S).strip()
        return None if rest else "ide-opened-file"
    for prefix, reason in INJECTED:
        if t.startswith(prefix):
            return reason
    return None


# Dollar price per million tokens, per model (Anthropic API list price, checked 2026-11-03). Key: a part of the model
# id; the longest matching key wins. in, out, cr = input, output, cache read. Cache writes cost 1.25x input (5 min) and
# 2x input (1 h). "long": (prompt tokens above which, rates) for models priced higher on long prompts. "fast": price
# factor for fast-mode turns. A model with no entry is reported as unpriced, never guessed.
# Haiku 5.5 cache read is not in the price list: 0.1x input is assumed here.
MODEL_PRICES = {
    "opus-5-5": {"in": 4.00, "out": 20.00, "cr": 0.20, "fast": 2.0},
    "sonnet-5-5": {"in": 2.00, "out": 10.00, "cr": 0.10},
    "haiku-5-5": {"in": 0.10, "out": 0.50, "cr": 0.01, "long": (100_000, {"in": 0.50, "out": 2.50, "cr": 0.05})},
}


# Labels for user prompts (one each). The local model picks one; the counts are SQL.
LABEL_MODEL = "gemma4:12b"
LABELS = {
    "steer": "corrects or redirects the agent's current work (no, wrong, use X instead, stop doing that)",
    "new_goal": "starts a different task or sets a new goal",
    "scope_add": "asks for more than the open task (also do, and then, add a feature)",
    "question": "asks a question or asks for an explanation, without asking for a change",
    "approve": "agrees or confirms (yes, go ahead, ok, looks good, commit it)",
    "paste": "mostly pasted text (logs, output, code, a document) with little typed by the user",
    "other": "none of the above",
}


def label_prompt(text):
    """The prompt the local model sees for one user message (text already cut to the limit)."""
    options = "\n".join(f"- {k}: {v}" for k, v in LABELS.items())
    return (
        "You label one message that a user typed to a coding agent. Pick exactly one label:\n"
        f"{options}\n\n"
        'Reply with JSON only: {"label": "<one label>", "confidence": <number from 0 to 1>, '
        '"reason": "<one short sentence>"}\n\n'
        "Message:\n<<<\n" + text + "\n>>>"
    )
