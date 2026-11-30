"""Free narration: Microsoft Edge neural voices via edge-tts (no key, no payment).
Falls back to espeak-ng if edge-tts is unreachable. Each clip's narration is fitted into 10 s."""
import asyncio
import os
import subprocess

VOICE = os.environ.get("TTS_VOICE", "en-US-AndrewNeural")
RATE = os.environ.get("TTS_RATE", "+0%")


def _run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


async def _edge(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(path)


def synth(text, path):
    try:
        asyncio.run(_edge(text, path))
        if os.path.getsize(path) > 1000:
            return path
    except Exception as e:
        print("edge-tts failed, falling back to espeak-ng:", e)
    wav = path.rsplit(".", 1)[0] + ".wav"
    _run(["espeak-ng", "-s", "150", "-w", wav, text])
    return wav


def fit_to_10s(src, dst):
    d = duration(src)
    filt = "adelay=300|300"
    if d > 9.4:
        filt = f"atempo={min(d / 9.4, 1.4):.3f}," + filt
    filt += ",apad=whole_dur=10"
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", filt,
          "-ar", "44100", "-ac", "1", "-t", "10", dst])


def build_track(narrations, workdir, out_path):
    os.makedirs(workdir, exist_ok=True)
    parts = []
    for i, text in enumerate(narrations):
        raw = synth(text or "...", os.path.join(workdir, f"n{i:03d}.mp3"))
        fit = os.path.join(workdir, f"f{i:03d}.wav")
        fit_to_10s(raw, fit)
        parts.append(fit)
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w") as f:
        for p in parts:
            f.write(f"file '{os.path.abspath(p)}'\n")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out_path])
    return out_path


def mux(video, audio, out_path):
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", audio, "-c:v", "copy",
          "-c:a", "aac", "-b:a", "160k", "-shortest", out_path])
    return out_path
