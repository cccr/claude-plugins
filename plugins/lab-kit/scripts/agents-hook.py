#!/usr/bin/env python3
"""lab-kit agents hook: append one JSON line per agent event to <project>/.cache/agents.jsonl.

Events (Claude Code hooks): SessionStart, UserPromptSubmit and Stop (the Lead's turns and what
woke it), PreToolUse (every tool call, with agent_id when a subagent made it; the Agent tool call
also logs a "spawn" row with the prompt), SubagentStart and SubagentStop (agent id, type, the
transcript for model, tokens and the report; last_assistant_message when the transcript has none).

Never blocks: always exit 0, prints nothing. Never logs file contents or command bodies: a tool
call is summarised by its description, a path, a pattern or a host (see summary()). Prompts and
reports are logged in full up to a cap, with secret-looking values masked.
Project root: $CLAUDE_PROJECT_DIR, else the git top level of the cwd; without ledger/cards it
does nothing. The log rotates to agents.jsonl.1 past $LAB_KIT_AGENTS_MAX_BYTES (default 5 MB).
"""
import json
import os
import re
import subprocess
import sys
import time

CAP = 20000
SECRET = re.compile(
    r"(?i)((?:api[_-]?key|tok(?:en)?|secret|passw(?:or)?d|pwd|authorization|private[_-]?key|credentials?)[\w-]*[\"']?\s*[=:]?\s*"
    r"(?:bearer\s+|basic\s+)?)(?:\"[^\"]{3,}\"|'[^']{3,}'|[^\s\"',;]{6,})")
# curl -u user:pw, --user, --password x, and the attached -pSECRET (not -print, -perm, ...)
CLIARG = re.compile(r"(?<!\S)(-u|--user|--password)(\s+)(?!\*\*\*)\S+|(?<!\S)(-p)(?!rint|erm|ath|rune|\*\*\*)(?=[^\s;&|-])[^\s;&|]+")
# -p <word> is a password only for the database clients and sshpass (mkdir -p, cp -p, ls -p, ssh -p
# stay readable); redis-cli takes it as -a
DBPASS = re.compile(r"(\b(?:mysql\w*|psql|mariadb\w*|sshpass)\b[^;|&\n]*?\s-p\s+)(?!\*\*\*)\S+"
                    r"|(\bredis-cli\b[^;|&\n]*?\s-a\s+)(?!\*\*\*)\S+")
BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}")
SHAPES = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,})")
PRIVKEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
URLCRED = re.compile(r"(\w+://)\S*@")  # greedy to the last @ of the word: over-masks, never leaks
CARD = re.compile(r"\bE-\d{4}\b")


def mask(s):
    s = PRIVKEY.sub("[private key]", s)
    s = URLCRED.sub(r"\1***@", s)
    s = SHAPES.sub("***", s)
    s = BEARER.sub(lambda m: m.group(1) + " ***", s)
    s = CLIARG.sub(lambda m: (m.group(1) + m.group(2) if m.group(1) else m.group(3)) + "***", s)
    s = DBPASS.sub(lambda m: (m.group(1) or m.group(2)) + "***", s)
    return SECRET.sub(lambda m: m.group(1) + "***", s)


def clip(s, n=CAP):
    s = mask(str(s or ""))
    return s if len(s) <= n else s[:n] + "...[cut]"


SETUP = {"cd", "export", "set", "unset", "source", ".", "pushd", "popd", "true", ":"}  # skip the whole segment
WRAP = {"sudo", "env", "exec", "time", "nohup"}  # skip the word only


def program(cmd):
    """The first real program of a shell command: not cd/export/VAR=x, which only set the scene."""
    for seg in re.split(r"&&|\|\||[;|\n]", cmd):
        for w in seg.split():
            if re.match(r"^[A-Za-z_]\w*=", w) or w in WRAP:
                continue
            if w in SETUP:
                break
            return os.path.basename(w)
    return ""


def summary(tool, ti):
    """A short, content-free description of a tool call."""
    ti = ti if isinstance(ti, dict) else {}
    if ti.get("description"):
        return clip(ti["description"], 160)
    if ti.get("file_path") or ti.get("notebook_path"):
        return clip(ti.get("file_path") or ti.get("notebook_path"), 200)
    if tool == "Bash":
        return clip(program(str(ti.get("command", ""))), 60)
    if tool in ("Grep", "Glob"):
        return clip(ti.get("pattern", ""), 100)
    if tool == "WebFetch":
        m = re.match(r"\w+://([^/\s]+)", str(ti.get("url", "")))
        return m.group(1).rsplit("@", 1)[-1] if m else ""
    if tool == "WebSearch":
        return clip(ti.get("query", ""), 100)
    return ""


def root_of(d):
    r = os.environ.get("CLAUDE_PROJECT_DIR")
    if not r:
        try:
            r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=d or None, capture_output=True,
                               text=True, timeout=3).stdout.strip()
        except Exception:
            r = ""
    return r if r and os.path.isdir(os.path.join(r, "ledger", "cards")) else ""


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def transcript(path):
    """(first user prompt, model, tokens, report) of a subagent transcript; fields only, no tool output.

    One API message is written once per content block, all with the same id and usage: count it once.
    Tokens are input + output + cache creation (what the agent consumed; cache reads re-count the same
    context every turn). The report is the text of the last assistant message, or the message of a final hand-back
    tool call (SubagentHandback), which is where an agent that ends on a tool call leaves it."""
    prompt, model, tokens, report = "", "", 0, ""
    seen, last_id = set(), None
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            for line in f:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                m = o.get("message") or {}
                if o.get("type") == "user" and not prompt:
                    prompt = text_of(m.get("content"))
                elif o.get("type") == "assistant":
                    model = model or m.get("model", "")
                    mid = m.get("id")
                    if not mid or mid != last_id:
                        last_id, report = mid, ""  # a new message: only the last one is the report
                    if not mid or mid not in seen:
                        seen.add(mid)
                        u = m.get("usage") or {}
                        tokens += sum(int(u.get(k) or 0) for k in
                                      ("input_tokens", "output_tokens", "cache_creation_input_tokens"))
                    c = m.get("content")
                    for blk in c if isinstance(c, list) else []:
                        if not isinstance(blk, dict):
                            continue
                        if blk.get("type") == "text" and blk.get("text", "").strip():
                            report = (report + "\n" + blk["text"]).strip()
                        elif blk.get("type") == "tool_use" and blk.get("name") == "SubagentHandback":
                            msg = (blk.get("input") or {}).get("message")
                            if isinstance(msg, str) and msg.strip():
                                report = msg
    except Exception:
        pass
    return prompt, model, tokens, report


def sub_transcript(d):
    if d.get("agent_transcript_path"):
        return d["agent_transcript_path"]
    tp, sid, aid = d.get("transcript_path"), d.get("session_id"), d.get("agent_id")
    if tp and sid and aid:
        return os.path.join(os.path.dirname(os.path.expanduser(tp)), sid, "subagents", "agent-%s.jsonl" % aid)
    return ""


def events(d):
    ev, aid = d.get("hook_event_name", ""), d.get("agent_id") or ""
    base = {"session": d.get("session_id", "")}
    if ev == "SessionStart":
        return [dict(base, ev="session", agent="lead", source=d.get("source", ""), model=d.get("model", ""))]
    if ev == "UserPromptSubmit":
        p = d.get("prompt", "")
        if p.lstrip().startswith("<task-notification"):
            m = re.search(r"<summary>(.*?)</summary>", p, re.S)
            return [dict(base, ev="signal", agent="lead", kind="task-notification",
                         text=clip(m.group(1) if m else p, 400), cards=sorted(set(CARD.findall(p))))]
        return [dict(base, ev="prompt", agent="lead", text=clip(p), cards=sorted(set(CARD.findall(p))))]
    if ev == "Stop":
        return [dict(base, ev="turn_end", agent="lead", text=clip(d.get("last_assistant_message", "")))]
    if ev == "PreToolUse":
        tool, ti = d.get("tool_name", ""), d.get("tool_input") or {}
        out = [dict(base, ev="tool", agent=aid or "lead", tool=tool, summary=summary(tool, ti))]
        if tool in ("Agent", "Task") and isinstance(ti, dict):
            p = str(ti.get("prompt", ""))
            out.append(dict(base, ev="spawn", agent="lead", type=ti.get("subagent_type", ""),
                            model=ti.get("model", ""), description=clip(ti.get("description", ""), 200),
                            prompt=clip(p), cards=sorted(set(CARD.findall(p))),
                            background=bool(ti.get("run_in_background"))))
        return out
    if ev == "SubagentStart":
        p, model, _, _ = transcript(sub_transcript(d))
        return [dict(base, ev="start", agent=aid, type=d.get("agent_type", ""), model=model,
                     prompt=clip(p), cards=sorted(set(CARD.findall(p))))]
    if ev == "SubagentStop":
        p, model, tokens, rep = transcript(sub_transcript(d))
        return [dict(base, ev="stop", agent=aid, type=d.get("agent_type", ""), model=model,
                     prompt=clip(p), cards=sorted(set(CARD.findall(p))), tokens=tokens,
                     report=clip(rep or d.get("last_assistant_message", "")))]
    return []


def append(root, rows):
    path = os.path.join(root, ".cache", "agents.jsonl")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        if os.path.getsize(path) > int(os.environ.get("LAB_KIT_AGENTS_MAX_BYTES", 5 << 20)):
            os.replace(path, path + ".1")
    except OSError:
        pass
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(dict(t=now, **r), ensure_ascii=False) + "\n")


def main():
    d = json.load(sys.stdin)
    root = root_of(d.get("cwd"))
    if root:
        append(root, events(d))


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
