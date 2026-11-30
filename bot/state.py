"""Tiny JSON state + git sync so the bot remembers things between GitHub Actions runs."""
import json
import os
import subprocess
import time

STATE = "state.json"
JOB = "job.json"


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def load():
    s = _read(STATE, {})
    s.setdefault("offset", 0)
    s.setdefault("stage", "idle")
    s.setdefault("data", {})
    return s


def save(s):
    with open(STATE, "w") as f:
        json.dump(s, f, indent=1)


def load_job():
    return _read(JOB, {})


def save_job(j):
    with open(JOB, "w") as f:
        json.dump(j, f, indent=1)


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def on_actions():
    return bool(os.environ.get("GITHUB_ACTIONS"))


def sync():
    """Pull the latest state (e.g. job status written by the render workflow)."""
    if on_actions():
        _git("pull", "--rebase", "--autostash")


def push(msg="bot state"):
    if not on_actions():
        return
    _git("config", "user.name", "whatif-bot")
    _git("config", "user.email", "whatif-bot@users.noreply.github.com")
    files = [f for f in (STATE, JOB) if os.path.exists(f)]
    _git("add", *files)
    if _git("diff", "--cached", "--quiet").returncode == 0:
        return
    _git("commit", "-m", msg)
    for _ in range(5):
        _git("pull", "--rebase", "--autostash")
        if _git("push").returncode == 0:
            return
        time.sleep(3)
