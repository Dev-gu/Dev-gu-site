"""Counts Claude Code usage on this PC and publishes the totals for the site.

Runs every few minutes from Windows Task Scheduler. Reads the logs in
~/.claude/projects, keeps running totals in tracker.db next to this file (so
they survive when Claude Code deletes old logs), and pushes status.json to the
"status" branch of the site's repo when there is something new.

Only totals leave this PC: token counts per model and day, minutes per day,
number of sessions, and when Claude was last used. No prompts, file names,
project names or anything else from the logs.

    python tracker.py             count and publish
    python tracker.py --no-push   count and only write status.json

Needs Python 3.9 or newer and git, nothing else. To stop it, disable the task
"Dev-gu Claude tracker" in Task Scheduler.
"""
import collections
import datetime as dt
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
REMOTE = os.environ.get("TRACKER_REMOTE", "https://github.com/Dev-gu/Dev-gu-site.git")
GAP = 10  # minutes without any activity that end a stretch of work
DAYS = 14

SCHEMA = """
create table if not exists files(path text primary key, pos integer);
create table if not exists responses(id text primary key, at text, model text, i integer, o integer, r integer, w integer);
create table if not exists minutes(m integer primary key);
create table if not exists sessions(id text primary key);
create table if not exists kept(k text primary key, v text);
"""


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_line(db, line):
    try:
        e = json.loads(line)
        at = e["timestamp"]
        minute = int(parse_time(at).timestamp() // 60)
    except (ValueError, KeyError, TypeError, AttributeError):
        return
    msg = e.get("message")
    if e.get("type") not in ("user", "assistant") or not isinstance(msg, dict):
        return
    usage, model = msg.get("usage"), str(msg.get("model", ""))
    if e["type"] == "assistant" and not model.startswith("claude-"):
        return  # "<synthetic>" and test models
    db.execute("insert or ignore into minutes values(?)", (minute,))
    if e.get("sessionId"):
        db.execute("insert or ignore into sessions values(?)", (e["sessionId"],))
    if not isinstance(usage, dict) or not msg.get("id"):
        return
    n = [usage.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
    # one response is logged several times; the entry with the most output is the finished one
    db.execute("""insert into responses values(?,?,?,?,?,?,?) on conflict(id) do update set
                  i=excluded.i, o=excluded.o, r=excluded.r, w=excluded.w where excluded.o > o""",
               (f"{msg['id']}+{e.get('requestId', '')}", at, model, *n))


def read_logs(db):
    """Reads only what was added to each log since the last run. True if anything was."""
    done, news = dict(db.execute("select path, pos from files")), False
    for f in LOGS.rglob("*.jsonl"):
        try:
            size, pos = f.stat().st_size, done.get(str(f), 0)
            if size == pos:
                continue
            pos = pos if pos < size else 0  # a shorter file was rewritten: start over
            with f.open("rb") as h:
                h.seek(pos)
                for raw in h:
                    if not raw.endswith(b"\n"):
                        break  # still being written; next run reads it
                    read_line(db, raw)
                    pos += len(raw)
        except OSError:
            continue
        if pos != done.get(str(f)):
            db.execute("insert or replace into files values(?,?)", (str(f), pos))
            news = True
    return news


def model_name(m):
    """claude-opus-5-5-20260901 -> Opus 5.5"""
    parts = [p for p in m.split("-")[1:] if not re.fullmatch(r"\d{6,}", p)]
    words = [p.capitalize() for p in parts if not p.isdigit()]
    return " ".join(words + [".".join(p for p in parts if p.isdigit())]).strip()


def summary(db):
    models, months = (collections.defaultdict(lambda: [0] * 4) for _ in range(2))
    days = collections.Counter()
    for at, model, *n in db.execute("""select substr(at, 1, 13), model, sum(i), sum(o), sum(r), sum(w)
                                       from responses group by 1, 2"""):  # by the hour, so this stays quick
        when = parse_time(at + ":00:00Z").astimezone()
        days[str(when.date())] += sum(n)
        for row in (models[model_name(model)], months[when.strftime("%Y-%m")]):
            for k in range(4):
                row[k] += n[k]
    minutes = [m for m, in db.execute("select m from minutes order by m")]
    if not minutes:
        return None
    local = [dt.datetime.fromtimestamp(m * 60).date() for m in minutes]
    worked = collections.Counter()
    for m, after, day in zip(minutes, minutes[1:] + [minutes[-1] + GAP + 1], local):
        worked[day] += after - m if after - m <= GAP else 1
    today = dt.date.today()
    last = [today - dt.timedelta(days=d) for d in reversed(range(DAYS))]
    return {
        "last_active": iso(dt.datetime.fromtimestamp(minutes[-1] * 60, dt.timezone.utc)),
        "since": str(local[0]), "as_of": str(today),
        "columns": ["input", "output", "cache_read", "cache_creation"],
        "models": dict(sorted(models.items(), key=lambda x: -sum(x[1]))), "months": dict(sorted(months.items())),
        "tokens_by_day": dict(sorted(days.items())),
        "sessions": db.execute("select count(*) from sessions").fetchone()[0],
        "active_days": len(set(local)), "minutes_by_day": {str(d): worked[d] for d in last},
    }


def git(*args, input=None):
    """input goes in as bytes: in text mode Windows adds \\r to every line, file names included."""
    now = iso(dt.datetime.now(dt.timezone.utc))
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never",
           "GIT_AUTHOR_DATE": now, "GIT_COMMITTER_DATE": now}
    for who in ("AUTHOR", "COMMITTER"):  # never the PC's own git email, this branch is public
        env[f"GIT_{who}_NAME"], env[f"GIT_{who}_EMAIL"] = "Dev-gu", "195412492+Dev-gu@users.noreply.github.com"
    return subprocess.run(["git", "-C", str(HERE / "repo"), *args], env=env, check=True, capture_output=True,
                          input=input and input.encode(), timeout=90,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.decode().strip()


def publish(text):
    """One commit without history, force-pushed, so the branch never grows."""
    (HERE / "repo").mkdir(exist_ok=True)
    git("init", "-q")
    git("prune", "--expire=now")  # what earlier runs left behind, so the folder stays small
    blob = git("hash-object", "-w", "--stdin", input=text)
    tree = git("mktree", input=f"100644 blob {blob}\tstatus.json\n")
    commit = git("commit-tree", tree, "-m", "Claude usage totals")
    git("push", "-q", "--force", REMOTE, f"{commit}:refs/heads/status")


def main():
    db = sqlite3.connect(HERE / "tracker.db", timeout=60)
    db.executescript(SCHEMA)
    kept = dict(db.execute("select k, v from kept"))
    today = str(dt.date.today())
    with db:
        if read_logs(db):
            kept["sent_on"] = ""
            db.execute("insert or replace into kept values('sent_on','')")
    if kept.get("sent_on") == today and "--no-push" not in sys.argv:
        return  # nothing new since the last publish: the usual case, done in a blink
    data = summary(db)
    if not data:
        print("No Claude Code logs found in", LOGS)
        return
    text = json.dumps(data, indent=1)
    (HERE / "status.json").write_text(text, encoding="utf-8")
    if "--no-push" in sys.argv:
        print("counted, not published")
        return
    if kept.get("sent") != text:
        publish(text)
    with db:
        db.execute("insert or replace into kept values('sent',?)", (text,))
        db.execute("insert or replace into kept values('sent_on',?)", (today,))
    print("published")


if __name__ == "__main__":
    try:
        main()
        (HERE / "error.txt").unlink(missing_ok=True)
    except Exception as e:
        detail = (getattr(e, "stderr", None) or b"").decode("utf-8", "replace")
        (HERE / "error.txt").write_text(f"{dt.datetime.now()}\n{e!r}\n{detail}", encoding="utf-8")
        raise
