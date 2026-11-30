"""Story planning with a free LLM: ideas -> outline -> per-clip scene scripts -> upload package.

This mirrors the What-If Story Engine stages. Instead of writing text prompts for an external
video generator, the planner outputs scene scripts in the vocabulary of our own renderer
(bot/render.py), which draws the permanent style: FLAT 2D characters in a shaded 3D-looking world.
"""
import json
import re
import time
from . import llm

STYLE = """PERMANENT VISUAL STYLE (implemented by our renderer; you only choose content):
- Characters are strictly flat 2D: white circle face with thick dark outline, flat black oval eyes,
  separate graphic eyebrows, simple drawn mouth, flat solid-colour hair and shirt, small narrow torso,
  extremely thin black line arms and legs. No shading on characters. Silent: nobody speaks.
- Environments and props are stylized 3D-looking: perspective floor, shaded objects, directional light, shadows.
- Everything is communicated through poses, facial expressions, movement, props and camera. No text on screen."""

VOCAB = """RENDERER VOCABULARY (use ONLY these values):
expr: neutral, happy, smirk, sad, shock, angry, worried, scared, thinking, laugh
pose: idle, wave, point_left, point_right, arms_up, shrug, hands_out, arms_crossed, hand_up, press, cover_face
hair_style: short, bob, bald, spiky, long, bun, curly      accessory: none, glasses, hat
prop type: box, crate, house, tree, pedestal, lamp, table, sphere, cylinder, bench, door
prop state: normal, pressed, glowing     prop 'visible': true/false     prop 'lift': 0..1 (floating height)
theme env: outdoor, indoor, void (void = empty pale-gray space)
vanish: "dust" makes an actor dissolve into gold particles (they stay gone afterwards)
World coordinates: x 0..1 left to right (use -0.2 or 1.2 for off-screen entrances), z 0.1 (far) .. 1.0 (near camera).
Camera: "cam": {"zoom":[start,end] between 1.0 and 2.2, "focus": an actor name, a prop id, or [x,y] fractions 0..1}"""

IDEAS_SYS = """You generate ideas for short silent animated what-if stories.
Return JSON: {"ideas":[{"title":"short title","hook":"one-sentence hook"}, ... exactly 10 ...]}.
Focus on imaginative what-if stories, strange everyday discoveries, mysterious objects, unexpected rules,
unintended consequences and visual twists. Vary premises and locations. Do NOT make every idea a button, mirror,
time-freeze device or horror story. Each must be achievable with readable physical actions in a short video.
Keep it family friendly and non-graphic."""

OUTLINE_SYS = STYLE + "\n\n" + VOCAB + """

You are the planner of a What-If animated story. Plan the WHOLE story (beginning, escalation, ending) before anything else.
Longer stories must add meaningful developments, discoveries, setbacks and consequences, not repeat actions or stretch pauses.
Do not resolve early. Keep the cast small (2-4 people), each with an unmistakable visual identifier (distinct hair style/colour and shirt colour).
Pick a palette/location suited to THIS story (do not default to prison, laboratory, pink room or teal corridor).
Invented science is fiction; never present it as fact. Keep the story non-graphic and family friendly.

Return JSON:
{"title":"working title","summary":"2-3 sentences","rule":"what causes each consequence, what does/doesn't change",
 "theme":{"env":"outdoor|indoor|void","sky_top":"#hex","sky_bottom":"#hex","floor":"#hex","floor2":"#hex","wall":"#hex"},
 "cast":[{"name":"Mia","role":"main","hair_style":"bob","hair_color":"#hex","shirt_color":"#hex","accessory":"none","start":{"x":0.4,"z":0.6}}],
 "scenery":[{"id":"p1","type":"pedestal","color":"#hex","x":0.5,"z":0.5,"scale":1.0}],
 "beats":["exactly N one-sentence story beats, one per 10-second clip, in order, last one is the ending"]}"""

CLIP_SYS = STYLE + "\n\n" + VOCAB + """

You write ONE 10-second clip as a scene script plus its narration. Rules:
- 2 to 4 beats; beat 'dur' values (seconds) must add up to exactly 10. Each beat has a clear action, expression, framing and camera move.
- The engine remembers every actor and prop between beats and clips. Actors/props you don't mention stay exactly where they were.
  Omit x,z unless an actor enters from off-screen; use to_x,to_z to make them walk. Vanished actors and removed props stay gone.
- Set 'expr' and 'pose' for the actors who matter in each beat. Show reactions with expressions.
- Continue directly from the previous clip's last beat. End on a readable composition (no chaos in the last beat).
- Visible events must match the clip's story beat. Do not resolve the story early unless this is the final clip.
- narration: natural storytelling English, 20-25 words, describing what is seen, with curiosity, cause and effect and rising stakes.
  Characters never speak. Original narrator voice. No stage directions or brackets.

Return JSON:
{"narration":"...","beats":[{"dur":3,"cam":{"zoom":[1.0,1.2],"focus":"Mia"},
 "actors":[{"name":"Mia","to_x":0.4,"to_z":0.6,"expr":"happy","pose":"wave","vanish":false}],
 "props":[{"id":"p1","state":"pressed","visible":true}]}]}"""

PACKAGE_SYS = """You write the upload package for a finished silent animated what-if video.
Return JSON: {"titles":["5 curiosity-driven English titles, under 90 characters, no misleading factual claims"],
"recommended":0,
"description":"A strong opening explaining the premise WITHOUT spoiling the ending, then a natural invitation to comment on the dilemma, then a brief invitation to subscribe for more animated what-if stories. 3-5 sentences. Include story keywords naturally. Do not call it a tutorial, list tools, or invent links or claims.",
"hashtags":["#a","#b","#c"],
"thumbnail_prompt":"One detailed image prompt in the same style (flat 2D characters with white circle faces and thick outlines, flat colour hair/clothes, thin black line limbs; shaded 3D-looking environment) with the exact story characters and clothing, a strong readable expression, a recognizable key object, a clear focal point, vertical 9:16, no text in the image",
"thumbnail_text":"2-4 word optional overlay text",
"voice_direction":"short: tone, pace, emotional progression, pauses"}"""


def ideas():
    data = llm.chat_json(IDEAS_SYS, "Generate the 10 ideas now.", temp=1.0)
    items = data.get("ideas") if isinstance(data, dict) else data
    out = []
    for i in items or []:
        out.append({"title": str(i.get("title", "Untitled")), "hook": str(i.get("hook", ""))})
    return out[:10]


HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _hex(v, default):
    return v if isinstance(v, str) and HEX.match(v) else default


def _fix_outline(o, clips):
    o.setdefault("theme", {})
    th = o["theme"]
    th["env"] = th.get("env") if th.get("env") in ("outdoor", "indoor", "void") else "outdoor"
    th["sky_top"] = _hex(th.get("sky_top"), "#7fb8ec")
    th["sky_bottom"] = _hex(th.get("sky_bottom"), "#dff0fa")
    th["floor"] = _hex(th.get("floor"), "#e6d3a8")
    th["floor2"] = _hex(th.get("floor2"), "#dcc79a")
    th["wall"] = _hex(th.get("wall"), "#ebd7bd")
    cast = []
    for i, c in enumerate((o.get("cast") or [])[:4]):
        name = str(c.get("name") or f"Person{i + 1}")
        start = c.get("start") or {}
        cast.append({
            "name": name, "role": c.get("role", ""),
            "hair_style": c.get("hair_style") if c.get("hair_style") in
            ("short", "bob", "bald", "spiky", "long", "bun", "curly") else "short",
            "hair_color": _hex(c.get("hair_color"), "#222222"),
            "shirt_color": _hex(c.get("shirt_color"), ["#3fbf8f", "#f2c230", "#8a56c9", "#3d6fd1"][i % 4]),
            "accessory": c.get("accessory") if c.get("accessory") in ("none", "glasses", "hat") else "none",
            "start": {"x": float(start.get("x", 0.25 + 0.5 * i / max(1, 3))),
                      "z": float(start.get("z", 0.65))},
        })
    if not cast:
        raise RuntimeError("planner returned no cast")
    o["cast"] = cast
    o["scenery"] = [p for p in (o.get("scenery") or []) if isinstance(p, dict)][:12]
    beats = [str(b) for b in (o.get("beats") or [])]
    while len(beats) < clips:
        beats.append("The situation escalates with a new complication, then the consequences become clear.")
    o["beats"] = beats[:clips]
    return o


def _ok_clip(c):
    return (isinstance(c, dict) and isinstance(c.get("narration"), str)
            and isinstance(c.get("beats"), list) and c["beats"])


def plan(idea_text, clips, progress=None):
    user = f"Story idea (keep its central events and ending): {idea_text}\nN = {clips} clips of 10 seconds each ({clips * 10} seconds total)."
    outline = None
    for _ in range(2):
        outline = llm.chat_json(OUTLINE_SYS, user)
        if isinstance(outline, dict) and len(outline.get("beats", [])) >= clips:
            break
        user += f"\nIMPORTANT: 'beats' must contain exactly {clips} entries."
    outline = _fix_outline(outline, clips)
    story = {"title": outline.get("title", "What If"), "summary": outline.get("summary", ""),
             "rule": outline.get("rule", ""), "theme": outline["theme"], "cast": outline["cast"],
             "scenery": outline["scenery"], "beats": outline["beats"], "clips": []}
    if progress:
        progress(f"Story planned: \"{story['title']}\"\n{story['summary']}")

    ctx = {"theme": story["theme"], "cast": story["cast"], "scenery": story["scenery"],
           "rule": story["rule"], "all_story_beats": story["beats"]}
    prev_last, prev_narr = None, []
    step = max(1, clips // 4)
    for i in range(clips):
        payload = {"story": ctx, "clip_number": i + 1, "of": clips,
                   "this_clip_story_beat": story["beats"][i],
                   "is_final_clip": i == clips - 1,
                   "previous_clip_last_beat": prev_last,
                   "previous_narrations": prev_narr[-3:]}
        clip = None
        for _ in range(3):
            try:
                clip = llm.chat_json(CLIP_SYS, json.dumps(payload))
                if _ok_clip(clip):
                    break
            except Exception as e:
                print("clip retry:", e)
        if not _ok_clip(clip):
            raise RuntimeError(f"Could not script clip {i + 1}")
        clip["narration"] = re.sub(r"[\[\(].*?[\]\)]", "", clip["narration"]).strip()
        story["clips"].append(clip)
        prev_last = clip["beats"][-1]
        prev_narr.append(clip["narration"])
        if progress and (i + 1) % step == 0 and i + 1 < clips:
            progress(f"Scripted {i + 1}/{clips} clips...")
        time.sleep(1.5)  # stay polite to free-tier rate limits

    pk = llm.chat_json(PACKAGE_SYS, json.dumps({
        "title": story["title"], "summary": story["summary"], "cast": story["cast"],
        "narration": prev_narr, "aspect": "9:16"}))
    titles = [str(t)[:95] for t in (pk.get("titles") or [story["title"]])][:5]
    rec = pk.get("recommended", 0)
    rec = rec if isinstance(rec, int) and 0 <= rec < len(titles) else 0
    tags = [h if h.startswith("#") else "#" + h.lstrip("#") for h in (pk.get("hashtags") or [])][:3]
    while len(tags) < 3:
        tags.append(["#WhatIf", "#Animation", "#ShortStory"][len(tags)])
    if clips <= 18 and "#shorts" not in [t.lower() for t in tags]:
        tags[2] = "#Shorts"
    desc = str(pk.get("description", story["summary"])).strip()
    desc += "\n\nAn AI-assisted fictional animation created for entertainment.\n\n" + " ".join(tags)
    story["upload"] = {"titles": titles, "recommended": rec, "title": titles[rec],
                       "description": desc, "hashtags": tags,
                       "thumbnail_prompt": pk.get("thumbnail_prompt", ""),
                       "thumbnail_text": pk.get("thumbnail_text", ""),
                       "voice_direction": pk.get("voice_direction", "")}
    return story
