"""Heavy pipeline (runs in the 'render' workflow): plan -> render -> narrate -> mux -> upload -> report."""
import json
import os
import traceback

from . import render, state, story, tg, tts, youtube

OUT = "out"


def progress_update(job, text, push=False):
    job["progress"] = text
    state.save_job(job)
    if push:
        state.push("job progress")


def run():
    job = state.load_job()
    if job.get("status") != "queued":
        print("no queued job")
        return
    os.makedirs(OUT, exist_ok=True)
    job["status"] = "running"
    progress_update(job, "starting", push=True)
    clips = job["clips"]
    try:
        tg.send("Step 1/4: writing the story with a free LLM...")
        st = story.plan(job["idea"], clips, progress=lambda m: tg.send(m))
        json.dump(st, open(f"{OUT}/story.json", "w"), indent=1)
        progress_update(job, "story written", push=True)

        tg.send(f"Step 2/4: drawing {clips} clips ({clips * 10}s). This takes a while, I'll ping you at milestones.")
        silent = f"{OUT}/silent.mp4"
        thumb = f"{OUT}/thumbnail.jpg"
        marks = {max(1, round(clips * q)) for q in (0.25, 0.5, 0.75)}

        def prog(i, n):
            progress_update(job, f"rendered clip {i}/{n}")
            if i in marks:
                tg.send(f"Rendered {i}/{n} clips...")
        render.render_story(st, silent, progress=prog, thumb_path=thumb)

        tg.send("Step 3/4: recording the narrator voice and mixing...")
        narr = [c["narration"] for c in st["clips"]]
        audio = tts.build_track(narr, f"{OUT}/audio", f"{OUT}/narration.wav")
        final = tts.mux(silent, audio, f"{OUT}/final.mp4")
        progress_update(job, "video ready", push=True)

        up = st["upload"]
        pkg = (f"TITLE (recommended): {up['title']}\n\nOther titles:\n" +
               "\n".join(f"- {t}" for t in up["titles"]) +
               f"\n\nDESCRIPTION:\n{up['description']}\n\nTHUMBNAIL PROMPT (for an image generator, optional):\n"
               f"{up['thumbnail_prompt']}\nOptional text: {up['thumbnail_text']}\n\nVOICE DIRECTION: {up['voice_direction']}\n\n"
               "NARRATION SCRIPT:\n" + " ".join(narr))
        open(f"{OUT}/upload_package.txt", "w").write(pkg)

        video_id = None
        if youtube.configured():
            tg.send("Step 4/4: uploading to YouTube...")
            try:
                video_id = youtube.upload(final, up["title"], up["description"], up["hashtags"])
            except Exception as e:
                tg.send(f"YouTube upload failed: {e}\nThe video is still being sent to you here.")
        else:
            tg.send("Step 4/4: YouTube credentials are not set, so I'm only sending the video here.")

        if video_id:
            url = f"https://youtube.com/shorts/{video_id}" if clips <= 18 else f"https://youtu.be/{video_id}"
            job["url"] = url
            tg.send(f"Posted: {url}\n(If it shows as private, see the README note about the YouTube API audit.)")
        tg.send_video(final, caption=up["title"])
        if os.path.exists(thumb):
            tg.send_photo(thumb, caption="Thumbnail frame")
        tg.send(pkg)
        job["status"] = "done"
        progress_update(job, "done", push=True)
    except Exception as e:
        traceback.print_exc()
        job["status"] = "failed"
        progress_update(job, f"failed: {e}", push=True)
        tg.send(f"The video failed: {e}\nSend /video to try again.")
        raise


if __name__ == "__main__":
    run()
