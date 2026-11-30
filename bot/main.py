"""Chat side of the bot. Runs inside a GitHub Action, long-polls Telegram for ~4.5 minutes,
then exits (the cron starts it again). Heavy work is handed to the 'render' workflow."""
import os
import re
import time
import requests

from . import llm, state, story, tg

MENU = [30, 60, 120, 180, 300, 600]
DURATION_Q = (
    "How long do you want your video to be?\n"
    "1. 30 seconds — 3 clips\n2. 60 seconds — 6 clips\n3. 2 minutes — 12 clips\n"
    "4. 3 minutes — 18 clips\n5. 5 minutes — 30 clips\n6. 10 minutes — 60 clips\n"
    "Or enter a custom duration between 30 seconds and 10 minutes, in 10-second increments."
)
IDEA_Q = "Do you already have a video idea?\n1. Yes — I'll describe it.\n2. No — generate 10 ideas for me."
HELP = (
    "What-If Story bot\n"
    "/video — make a new video (I'll guide you step by step)\n"
    "/status — what the render job is doing\n"
    "/cancel — stop the current question or running render\n"
    "Or just ask me a question.\n"
    "Tip: /video 60s a cat that can only meow in rhymes  (skips the questions)"
)


def gh(method, path, **kw):
    repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    return requests.request(method, f"https://api.github.com/repos/{repo}{path}",
                            headers={"Authorization": f"Bearer {tok}",
                                     "Accept": "application/vnd.github+json"}, timeout=30, **kw)


def dispatch_render():
    r = gh("POST", "/actions/workflows/render.yml/dispatches",
           json={"ref": os.environ.get("GITHUB_REF_NAME", "main")})
    return r.status_code == 204


def cancel_render():
    r = gh("GET", "/actions/workflows/render.yml/runs", params={"status": "in_progress"})
    n = 0
    for run in r.json().get("workflow_runs", []):
        gh("POST", f"/actions/runs/{run['id']}/cancel")
        n += 1
    return n


def parse_duration(t):
    t = t.lower().strip()
    if re.fullmatch(r"\d+", t):
        n = int(t)
        return MENU[n - 1] if 1 <= n <= 6 else n
    m = re.search(r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m)\b", t)
    if m:
        v = float(m.group(1))
        return int(v * 60) if m.group(2).startswith("m") else int(v)
    return None


def check_duration(sec):
    if sec is None:
        return None, "I didn't catch a duration. Try something like 60 seconds or 2 minutes."
    if sec < 30 or sec > 600:
        return None, "Pick a duration between 30 seconds and 10 minutes."
    if sec % 10:
        lo, hi = sec - sec % 10, sec - sec % 10 + 10
        lo = max(lo, 30)
        return None, f"Durations go in 10-second steps. Nearest valid options: {lo} seconds or {hi} seconds. Which one?"
    return sec, None


def job_busy():
    j = state.load_job()
    return j.get("status") in ("queued", "running")


def queue_job(s, seconds, idea):
    if job_busy():
        tg.send("A video is already being made. Use /status to check it, or /cancel to stop it.")
        s["stage"], s["data"] = "idle", {}
        return
    clips = seconds // 10
    state.save_job({"id": int(time.time()), "status": "queued", "seconds": seconds, "clips": clips,
                    "idea": idea, "progress": "queued"})
    s["stage"], s["data"] = "idle", {}
    state.save(s)
    state.push("queue video job")
    if dispatch_render():
        tg.send(f"Locked in: {seconds} seconds ({clips} clips), vertical 9:16.\nIdea: {idea}\n"
                "Render started on GitHub. I'll send progress updates here.")
    else:
        tg.send("I queued the job but could not start the render workflow. Check that Actions are enabled "
                "and workflow permissions are set to read/write, then run the 'render' workflow manually.")


def ask_idea_stage(s, seconds):
    s["stage"], s["data"] = "idea_choice", {"seconds": seconds}
    tg.send(IDEA_Q)


def handle(s, text):
    t = text.strip()
    low = t.lower()
    if low in ("/start", "/help", "help"):
        tg.send(HELP)
        return
    if low.startswith("/cancel"):
        n = cancel_render() if job_busy() else 0
        if n:
            j = state.load_job()
            j["status"] = "cancelled"
            state.save_job(j)
        s["stage"], s["data"] = "idle", {}
        tg.send("Cancelled." + (" The running render was stopped." if n else ""))
        return
    if low.startswith("/status"):
        state.sync()
        j = state.load_job()
        if not j:
            tg.send("No video job yet. Send /video to start one.")
        else:
            tg.send(f"Last job: {j.get('status')}\nProgress: {j.get('progress', '-')}\n"
                    f"Idea: {j.get('idea', '-')}\n{j.get('url', '')}".strip())
        return
    if low.startswith("/video") or low in ("make a video", "new video"):
        rest = t[6:].strip() if low.startswith("/video") else ""
        s["stage"], s["data"] = "duration", {}
        if rest:
            m = re.match(r"(\d+\s*(?:seconds?|secs?|s|minutes?|mins?|m)\b)\s*(.*)", rest, re.I | re.S)
            if m:
                sec, err = check_duration(parse_duration(m.group(1)))
                if err:
                    tg.send(err)
                    return
                if m.group(2).strip():
                    queue_job(s, sec, m.group(2).strip())
                else:
                    ask_idea_stage(s, sec)
                return
        tg.send(DURATION_Q)
        return

    stage = s.get("stage", "idle")
    d = s.get("data", {})
    if stage == "duration":
        sec, err = check_duration(parse_duration(t))
        if err:
            tg.send(err)
            return
        ask_idea_stage(s, sec)
    elif stage == "idea_choice":
        if low in ("1", "yes", "y", "yeah", "yep"):
            s["stage"] = "idea_describe"
            tg.send("Great, describe your idea (keep the central events and ending you want).")
        elif low in ("2", "no", "n", "nope"):
            tg.send("Generating 10 ideas...")
            try:
                ideas = story.ideas()
            except Exception as e:
                tg.send(f"Idea generation failed: {e}")
                return
            d["ideas"] = ideas
            s["stage"] = "idea_pick"
            tg.send("\n".join(f"{i + 1}. {x['title']} — {x['hook']}" for i, x in enumerate(ideas))
                    + "\n\nWhich one do you want? (number)")
        elif len(t.split()) >= 4:
            queue_job(s, d["seconds"], t)
        else:
            tg.send("Please answer 1 (I have an idea) or 2 (generate ideas).")
    elif stage == "idea_describe":
        queue_job(s, d["seconds"], t)
    elif stage == "idea_pick":
        m = re.fullmatch(r"\s*#?(\d+)\s*", t)
        ideas = d.get("ideas", [])
        if m and 1 <= int(m.group(1)) <= len(ideas):
            x = ideas[int(m.group(1)) - 1]
            queue_job(s, d["seconds"], f"{x['title']}: {x['hook']}")
        elif len(t.split()) >= 4:
            queue_job(s, d["seconds"], t)
        else:
            tg.send(f"Pick a number from 1 to {len(ideas)}, or describe your own idea.")
    else:
        # free-form question
        j = state.load_job()
        ctx = f"Latest render job: {j.get('status', 'none')}, progress: {j.get('progress', '-')}, idea: {j.get('idea', '-')}."
        try:
            ans = llm.chat(
                "You are the helper inside a Telegram bot that makes silent animated 'what-if' YouTube Shorts "
                "(flat 2D characters in 3D-looking scenes, AI-written story, synthetic narrator voice) on GitHub for free. "
                "Answer briefly and plainly. The user can send /video to make one, /status for progress. " + ctx,
                t, temp=0.6)
            tg.send(ans.strip())
        except Exception as e:
            tg.send(f"I couldn't reach any free LLM right now ({e}). /video and /status still work.")


def main():
    window = int(os.environ.get("POLL_WINDOW", "270"))
    deadline = time.time() + window
    s = state.load()
    while time.time() < deadline:
        ups = tg.updates(s["offset"], wait=min(25, max(1, int(deadline - time.time()))))
        if not ups:
            continue
        for u in ups:
            s["offset"] = u["update_id"] + 1
            msg = u.get("message") or {}
            if msg.get("chat", {}).get("id") != tg.OWNER:
                continue
            try:
                handle(s, msg.get("text", "") or "")
            except Exception as e:
                tg.send(f"Something went wrong: {e}")
            state.save(s)
        state.push("bot state")
    state.save(s)
    state.push("bot state")


if __name__ == "__main__":
    main()
