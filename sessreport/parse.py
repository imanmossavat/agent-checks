"""Generic reader for Claude Code session JSONL files.

Knows nothing about any project. Rules follow the parser notes in
the claude-session-parser README (usage rows repeat per content block and share
message.id; <synthetic> rows are not real turns; tiered cache writes).
Streaming, read-only, stdlib only.
"""
import glob
import json
import os
import re
from datetime import datetime

USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def local_day(ts):
    """ISO timestamp (UTC, 'Z') -> local (date 'YYYY-MM-DD', hour 'HH', clock 'HH:MM')."""
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()
    return dt.strftime("%Y-%m-%d"), dt.strftime("%H"), dt.strftime("%H:%M")


def iter_files(root):
    """All session JSONL files under a project folder, including subagent transcripts."""
    yield from sorted(glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True))


def iter_rows(path):
    """Yield parsed JSON objects, skipping lines that do not parse (loud count via caller)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                yield {"__bad__": True}


def usage_row(entry, path):
    """One usage record per assistant row with usage, or None (synthetic or no usage)."""
    msg = entry.get("message") or {}
    usage = msg.get("usage")
    model = msg.get("model") or ""
    if not usage or model == "<synthetic>" or not msg.get("id"):
        return None
    cc = usage.get("cache_creation") or {}
    content = msg.get("content") or []
    tool_ids = [b.get("id") for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
    return {
        "msg_id": msg["id"],
        "file": path,
        "session": os.path.basename(path).rsplit(".", 1)[0],
        "ts": entry.get("timestamp") or "",
        "model": model,
        "sidechain": 1 if entry.get("isSidechain") else 0,
        "input": usage.get("input_tokens") or 0,
        "output": usage.get("output_tokens") or 0,
        "cw": usage.get("cache_creation_input_tokens") or 0,
        "cw_5m": cc.get("ephemeral_5m_input_tokens") or 0,
        "cw_1h": cc.get("ephemeral_1h_input_tokens") or 0,
        "cr": usage.get("cache_read_input_tokens") or 0,
        "fast": 1 if usage.get("speed") == "fast" else 0,
        "tool_ids": tool_ids,
    }


def queued_text(entry):
    """Text of a prompt the person typed while the agent was busy. Claude Code stores it as
    type 'attachment', attachment.type 'queued_command', origin.kind 'human', not as a user row.
    Other origins (task-notification, peer, coordinator) are harness messages: None."""
    a = entry.get("attachment") if entry.get("type") == "attachment" else None
    if not isinstance(a, dict) or a.get("type") != "queued_command" or (a.get("origin") or {}).get("kind") != "human":
        return None
    p = a.get("prompt")
    if isinstance(p, str):
        return p
    if isinstance(p, list):
        return "\n".join(b.get("text", "") for b in p if isinstance(b, dict) and b.get("type") == "text")
    return None


def user_text(entry):
    """Text of a user row when it is a plain prompt (string, or text blocks only). None otherwise."""
    if entry.get("type") != "user" or entry.get("isMeta"):
        return None
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list) and content and all(isinstance(b, dict) and b.get("type") == "text" for b in content):
        return "\n".join(b.get("text", "") for b in content)
    return None


# File reads: which files a tool call put into context. Read takes file_path; a Bash call counts
# when its verb (after any leading "cd X &&" / "cd X ;") only prints files and nothing is written.
READ_VERBS = ("cat", "sed", "head", "tail", "grep", "awk", "wc")
READ_EXTS = ("md", "py", "json", "sql", "txt", "yaml", "toml")
_CD = re.compile(r"^(cd \S+ (&&|;) )+")
_PATH = re.compile(r"[\w./~-]+\.(?:" + "|".join(READ_EXTS) + r")\b['\"]?")
_WORKTREE = (re.compile(r"^.*?/\.claude/worktrees/[^/]+/"), re.compile(r"^.*?/worktrees?/[^/]+/"))


def tool_uses(entry):
    """tool_use blocks of an assistant row: [(id, name, input)]."""
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return []
    return [(b.get("id"), b.get("name") or "", b.get("input") or {})
            for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]


def tool_results(entry):
    """tool_result blocks of a user row: [(tool_use_id, chars of text)]."""
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return []
    out = []
    for b in content:
        if isinstance(b, dict) and b.get("type") == "tool_result":
            c = b.get("content")
            n = len(c) if isinstance(c, str) else sum(len(x.get("text", "")) for x in c or [] if isinstance(x, dict))
            out.append((b.get("tool_use_id"), n))
    return out


def norm_path(p, repo_root=None):
    """Repo-relative path: strip repo_root (and sibling checkouts repo_root-*/) and any worktree prefix."""
    if repo_root:
        p = re.sub(r"^" + re.escape(repo_root.rstrip("/")) + r"(-[^/]+)?/", "", p)
    for w in _WORKTREE:
        p = w.sub("", p)
    return p


def file_read(name, inp, repo_root=None):
    """(verb, paths, whole) for one tool call. verb: the Bash verb (None for other tools).
    paths: files it read, [] if none. whole: 1 when the whole file was read (Read without limit, cat)."""
    if name == "Read":
        p = inp.get("file_path")
        return None, ([norm_path(p, repo_root)] if p else []), 0 if inp.get("limit") else 1
    if name != "Bash":
        return None, [], 0
    cmd = inp.get("command") or ""
    verb = _CD.sub("", cmd.strip()).split(" ")[0]
    if verb not in READ_VERBS or "<<" in cmd or " > " in cmd:
        return verb, [], 0
    paths = list(dict.fromkeys(x.strip("'\"") for x in _PATH.findall(cmd)))
    return verb, [norm_path(p, repo_root) for p in paths], 1 if verb == "cat" and paths else 0
