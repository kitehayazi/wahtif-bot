"""Free procedural renderer: FLAT 2D characters over a shaded, perspective 3D-looking world.

No paid video/image generator is used. Frames are drawn with Pillow and piped to ffmpeg.
Characters: white circle face, thick outline, flat black eyes/brows/mouth, flat hair+shirt,
narrow torso, thin black line limbs (no shading). Props/environment: shaded with directional light.
"""
import json
import math
import os
import random
import re
import subprocess
import sys

from PIL import Image, ImageChops, ImageDraw, ImageOps

OUT_W, OUT_H = 720, 1280          # 9:16 vertical
SS = int(os.environ.get("RENDER_SS", "2"))  # supersampling (1 = faster, 2 = nicer)
CW, CH = OUT_W * SS, OUT_H * SS
FPS = 24
HOR = 0.40
BLACK = (18, 18, 24)
GOLD = (255, 214, 120)


def I(v):
    return int(round(v))


def hx(c, default=(200, 200, 200)):
    if isinstance(c, (tuple, list)):
        return tuple(c)
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(c or "").strip())
    if not m:
        return default
    v = m.group(1)
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def num(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return max(lo, min(hi, v))


def lerp(a, b, t):
    return a + (b - a) * t


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def proj(x, z):
    z = max(0.0, min(1.25, z))
    sy = CH * (HOR + (0.94 - HOR) * z)
    sc = 0.34 + 0.66 * z
    sx = CW * (0.5 + (x - 0.5) * (0.5 + 0.7 * z))
    return sx, sy, sc


# ----------------------------------------------------------------------------- background

def build_bg(theme):
    env = theme.get("env", "outdoor")
    st = hx(theme.get("sky_top"), (120, 180, 235))
    sb = hx(theme.get("sky_bottom"), (220, 240, 250))
    fl = hx(theme.get("floor"), (230, 211, 168))
    f2 = hx(theme.get("floor2"), shade(fl, 0.93))
    wall = hx(theme.get("wall"), (235, 215, 190))
    img = Image.new("RGB", (CW, CH))
    d = ImageDraw.Draw(img)
    hy = I(CH * HOR)
    if env == "void":
        for y in range(CH):
            d.line([(0, y), (CW, y)], fill=mix((238, 240, 244), (206, 209, 216), y / CH))
        return img
    if env == "indoor":
        for y in range(hy):
            d.line([(0, y), (CW, y)], fill=mix(shade(wall, 1.06), shade(wall, 0.88), y / hy))
        d.rectangle([0, hy - I(0.022 * CH), CW, hy], fill=shade(wall, 0.68))
        for (a, b) in ((0.10, 0.38), (0.62, 0.90)):
            x0, x1, y0, y1 = I(CW * a), I(CW * b), I(CH * 0.07), I(CH * 0.27)
            d.rectangle([x0 - 10 * SS, y0 - 10 * SS, x1 + 10 * SS, y1 + 10 * SS], fill=shade(wall, 0.6))
            for k in range(y1 - y0):
                d.line([(x0, y0 + k), (x1, y0 + k)], fill=mix(st, sb, k / (y1 - y0)))
            d.line([((x0 + x1) // 2, y0), ((x0 + x1) // 2, y1)], fill=shade(wall, 0.6), width=6 * SS)
            d.line([(x0, (y0 + y1) // 2), (x1, (y0 + y1) // 2)], fill=shade(wall, 0.6), width=6 * SS)
    else:
        for y in range(hy):
            d.line([(0, y), (CW, y)], fill=mix(st, sb, y / hy))
        rnd = random.Random(7)
        for _ in range(4):  # soft clouds
            cx, cy = rnd.randint(0, CW), rnd.randint(int(CH * 0.04), int(CH * 0.24))
            for k in range(4):
                r = rnd.randint(40, 80) * SS
                ox = k * 55 * SS - 80 * SS
                d.ellipse([cx + ox - r, cy - r * 0.55, cx + ox + r, cy + r * 0.55],
                          fill=mix(sb, (255, 255, 255), 0.85))
        hill = mix(fl, (90, 150, 95), 0.55)
        for i in range(5):
            cx = I(CW * (0.1 + 0.22 * i))
            r = I(CW * (0.22 + 0.05 * ((i * 7) % 3)))
            d.ellipse([cx - r, hy - r * 0.32, cx + r, hy + r * 0.5], fill=shade(hill, 0.92 + 0.05 * (i % 2)))
    # floor with perspective checker
    NZ, xs = 12, [-1.6 + 0.2 * i for i in range(0, 22)]
    zs = [1.25 * (i / NZ) ** 1.15 for i in range(NZ + 1)]
    d.rectangle([0, hy, CW, CH], fill=fl)
    for iz in range(NZ):
        for ix in range(len(xs) - 1):
            col = fl if (ix + iz) % 2 == 0 else f2
            p = [proj(xs[ix], zs[iz]), proj(xs[ix + 1], zs[iz]),
                 proj(xs[ix + 1], zs[iz + 1]), proj(xs[ix], zs[iz + 1])]
            d.polygon([(a, b) for a, b, _ in p], fill=shade(col, 0.82 + 0.18 * (iz / NZ)))
    return img


_bg_cache = {}


def get_bg(theme):
    key = json.dumps(theme, sort_keys=True)
    if key not in _bg_cache:
        if len(_bg_cache) > 6:
            _bg_cache.clear()
        _bg_cache[key] = build_bg(theme)
    return _bg_cache[key]


# ----------------------------------------------------------------------------- props (shaded 3D look)

def box3(d, sx, sy, w, h, c, depth=0.28):
    x0, x1 = sx - w / 2, sx + w / 2
    top = sy - h
    ox, oy = w * depth, -w * depth * 0.8
    d.polygon([(x0, top), (x1, top), (x1 + ox, top + oy), (x0 + ox, top + oy)], fill=shade(c, 1.18))
    d.polygon([(x1, top), (x1 + ox, top + oy), (x1 + ox, sy + oy), (x1, sy)], fill=shade(c, 0.66))
    d.rectangle([x0, top, x1, sy], fill=shade(c, 0.96))


def cyl3(d, sx, sy, r, h, c):
    d.ellipse([sx - r, sy - r * 0.35, sx + r, sy + r * 0.35], fill=shade(c, 0.62))
    d.rectangle([sx - r, sy - h, sx + r, sy], fill=c)
    d.rectangle([sx - r * 0.65, sy - h, sx - r * 0.3, sy], fill=shade(c, 1.12))
    d.rectangle([sx + r * 0.45, sy - h, sx + r, sy], fill=shade(c, 0.78))
    d.ellipse([sx - r, sy - h - r * 0.35, sx + r, sy - h + r * 0.35], fill=shade(c, 1.2))


def sphere3(d, cx, cy, r, c):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=shade(c, 0.7))
    d.ellipse([cx - r * 0.9, cy - r * 0.92, cx + r * 0.8, cy + r * 0.8], fill=c)
    d.ellipse([cx - r * 0.62, cy - r * 0.72, cx + r * 0.2, cy + r * 0.1], fill=shade(c, 1.18))
    d.ellipse([cx - r * 0.5, cy - r * 0.6, cx - r * 0.2, cy - r * 0.35], fill=shade(c, 1.42))


SHADOW_RX = {"box": 70, "crate": 70, "house": 140, "tree": 62, "pedestal": 52, "lamp": 26,
             "table": 95, "sphere": 50, "cylinder": 52, "bench": 105, "door": 46}
GLOW_H = {"pedestal": 125, "lamp": 185, "sphere": 55, "box": 50, "crate": 50, "cylinder": 60,
          "house": 80, "tree": 120, "table": 70, "bench": 40, "door": 80}
DEFAULT_COL = {"box": "#c58b4e", "crate": "#a8743c", "house": "#f0a78a", "tree": "#4f9e55",
               "pedestal": "#9aa3ad", "lamp": "#6b6f78", "table": "#8b5a33", "sphere": "#d64545",
               "cylinder": "#6aa9d9", "bench": "#9a6a3a", "door": "#4a76b5"}


def draw_prop(d, canvas, p, sx, sy, u, glows):
    t = p.get("type", "box")
    c = hx(p.get("color"), hx(DEFAULT_COL.get(t, "#c0c0c0")))
    lift = num(p.get("lift"), 0, 0, 2) * 150 * u
    sy -= lift
    if t in ("box", "crate"):
        box3(d, sx, sy, 110 * u, 100 * u, c)
        if t == "crate":
            for k in (0.33, 0.66):
                d.line([(sx - 55 * u, sy - 100 * u * k), (sx + 55 * u, sy - 100 * u * k)],
                       fill=shade(c, 0.55), width=max(1, I(3 * u)))
    elif t == "house":
        w, h = 210 * u, 150 * u
        box3(d, sx, sy, w, h, c)
        roof = shade(c, 0.55)
        top = sy - h
        ox, oy = w * 0.28, -w * 0.22
        d.polygon([(sx + w / 2 + 12 * u, top), (sx, top - 95 * u), (sx + ox, top - 95 * u + oy),
                   (sx + w / 2 + 12 * u + ox, top + oy)], fill=shade(roof, 0.8))
        d.polygon([(sx - w / 2 - 12 * u, top), (sx + w / 2 + 12 * u, top), (sx, top - 95 * u)], fill=roof)
        d.rectangle([sx - 20 * u, sy - 80 * u, sx + 20 * u, sy], fill=shade(c, 0.45))
        for wx in (-70, 55):
            d.rectangle([sx + wx * u, sy - 110 * u, sx + (wx + 35) * u, sy - 70 * u], fill=(170, 215, 240))
    elif t == "tree":
        box3(d, sx, sy, 26 * u, 95 * u, (110, 78, 48), depth=0.15)
        g = c
        sphere3(d, sx, sy - 160 * u, 78 * u, g)
        sphere3(d, sx - 38 * u, sy - 130 * u, 48 * u, shade(g, 0.95))
    elif t in ("pedestal", "cylinder"):
        h = 125 * u if t == "pedestal" else 90 * u
        cyl3(d, sx, sy, 42 * u, h, c)
        if t == "pedestal":
            pressed = p.get("state") == "pressed"
            bh = 5 * u if pressed else 16 * u
            red = hx(p.get("button_color"), (214, 40, 48))
            cyl3(d, sx, sy - h, 24 * u, bh, red)
    elif t == "lamp":
        d.rectangle([sx - 5 * u, sy - 180 * u, sx + 5 * u, sy], fill=shade(c, 0.9))
        d.ellipse([sx - 20 * u, sy - 8 * u, sx + 20 * u, sy + 6 * u], fill=shade(c, 0.6))
        d.polygon([(sx - 14 * u, sy - 200 * u), (sx + 14 * u, sy - 200 * u),
                   (sx + 28 * u, sy - 165 * u), (sx - 28 * u, sy - 165 * u)], fill=(250, 226, 140))
    elif t == "table":
        for lx in (-58, 50):
            d.rectangle([sx + lx * u, sy - 70 * u, sx + (lx + 9) * u, sy], fill=shade(c, 0.6))
        box3(d, sx, sy - 62 * u, 150 * u, 16 * u, c)
    elif t == "bench":
        for lx in (-70, 62):
            d.rectangle([sx + lx * u, sy - 42 * u, sx + (lx + 9) * u, sy], fill=shade(c, 0.55))
        box3(d, sx, sy - 40 * u, 170 * u, 14 * u, c)
        box3(d, sx, sy - 70 * u, 170 * u, 46 * u, shade(c, 0.95), depth=0.05)
    elif t == "sphere":
        sphere3(d, sx, sy - 55 * u, 55 * u, c)
    elif t == "door":
        d.rectangle([sx - 48 * u, sy - 170 * u, sx + 48 * u, sy], fill=shade(c, 0.6))
        d.rectangle([sx - 40 * u, sy - 162 * u, sx + 40 * u, sy], fill=c)
        d.ellipse([sx + 24 * u, sy - 90 * u, sx + 34 * u, sy - 80 * u], fill=(240, 210, 110))
    else:
        box3(d, sx, sy, 100 * u, 100 * u, c)
    if p.get("state") == "glowing":
        glows.append((sx, sy - GLOW_H.get(t, 60) * u, 130 * u, (255, 236, 150)))


def paint_glow(canvas, gx, gy, r, col):
    r = I(r)
    mask = Image.new("L", (2 * r, 2 * r), 0)
    md = ImageDraw.Draw(mask)
    for k in range(12):
        rr = r * (1 - k / 12)
        md.ellipse([r - rr, r - rr, r + rr, r + rr], fill=I(150 * (k + 1) / 12))
    canvas.paste(col, (I(gx - r), I(gy - r)), mask)


# ----------------------------------------------------------------------------- characters (flat 2D)

EXPR = {  # brow_raise, brow_tilt (+angry / -worried), mouth, eye_scale
    "neutral": (0.0, 0.0, "flat", 1.0),
    "happy": (0.03, -0.02, "smile", 1.0),
    "smirk": (0.0, 0.07, "smirk", 1.0),
    "sad": (0.0, -0.14, "frown", 1.0),
    "shock": (0.16, 0.0, "open_o", 1.25),
    "angry": (-0.02, 0.15, "frown_flat", 1.0),
    "worried": (0.06, -0.14, "wobble", 1.05),
    "scared": (0.16, -0.10, "open", 1.25),
    "thinking": (0.0, 0.0, "flat", 1.0),
    "laugh": (0.08, 0.0, "laugh", 0.8),
}

POSES = {  # (L upper, L fore, R upper, R fore) in degrees: 0 = down, +90 = right, 180 = up
    "idle": (-14, -8, 14, 8),
    "wave": (-14, -8, 150, 175),
    "point_left": (-92, -92, 14, 8),
    "point_right": (-14, -8, 92, 92),
    "arms_up": (-160, -172, 160, 172),
    "shrug": (-52, -150, 52, 150),
    "hands_out": (-62, -88, 62, 88),
    "arms_crossed": (22, 98, -22, -98),
    "hand_up": (-14, -8, 122, 172),
    "press": (-14, -8, 52, 30),
    "cover_face": (-48, 150, 48, -150),
}


def pose_angles(name, t, seed):
    a = list(POSES.get(name, POSES["idle"]))
    if name == "wave":
        a[3] += 22 * math.sin(t * 2 * math.pi * 2.2)
    elif name in ("idle", "hands_out", "shrug"):
        s = 3 * math.sin(t * 2 * math.pi * 0.7 + seed)
        a[0] -= s
        a[2] += s
    return a


def crescent(cx, cy, R, rin, a0, a1, dy=0.0, n=18):
    pts = []
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cx + R * math.cos(a), cy + R * math.sin(a)))
    for i in range(n, -1, -1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        pts.append((cx + rin * math.cos(a), cy + dy + rin * math.sin(a)))
    return pts


def draw_actor(d, sx, sy, u, st, expr, angles, walk, t, seed, cast):
    """Draw one flat 2D character with feet at (sx, sy). u = pixels per unit."""
    W = lambda k: max(1, I(k * u))
    bob = (abs(math.sin(t * 2 * math.pi * 2.2)) * 7 * u) if walk else math.sin(t * 2 * math.pi * 0.7 + seed) * 3 * u
    leg, torso_h, torso_w, r = 70 * u, 80 * u, 54 * u, 58 * u
    hip_y = sy - leg - bob
    sh_y = hip_y - torso_h
    cx, cy = sx, sh_y - r * 0.92
    hair_c, shirt_c = hx(cast.get("hair_color"), (30, 30, 30)), hx(cast.get("shirt_color"), (60, 190, 140))
    hs = cast.get("hair_style", "short")

    # legs + feet
    swing = math.sin(t * 2 * math.pi * 2.2) * 28 if walk else 0
    for side, base in ((-1, -6), (1, 6)):
        ang = math.radians(base + (swing if side < 0 else -swing))
        hx0 = sx + side * 12 * u
        fx, fy = hx0 + math.sin(ang) * leg, sy
        d.line([(hx0, hip_y), (fx, fy)], fill=BLACK, width=W(5))
        d.ellipse([fx - 11 * u, fy - 4 * u, fx + 11 * u, fy + 5 * u], fill=BLACK)

    # long/bob hair behind the body
    if hs in ("bob", "long"):
        bottom = cy + (0.85 * r if hs == "bob" else 2.1 * r)
        d.rounded_rectangle([cx - 1.12 * r, cy - 0.9 * r, cx + 1.12 * r, bottom], radius=I(0.5 * r),
                            fill=hair_c, outline=BLACK, width=W(3))

    # torso (flat, narrow)
    d.rounded_rectangle([sx - torso_w / 2, sh_y, sx + torso_w / 2, hip_y + 6 * u], radius=I(14 * u),
                        fill=shirt_c, outline=BLACK, width=W(3))

    # arms (thin black line limbs) + flat hands
    for side, (iu, jf) in ((-1, (0, 1)), (1, (2, 3))):
        p0 = (sx + side * torso_w / 2, sh_y + 10 * u)
        a1, a2 = math.radians(angles[iu]), math.radians(angles[jf])
        if walk and cast.get("_pose") == "idle":
            a1 += math.radians(14 * math.sin(t * 2 * math.pi * 2.2) * -side)
            a2 = a1
        p1 = (p0[0] + math.sin(a1) * 52 * u, p0[1] + math.cos(a1) * 52 * u)
        p2 = (p1[0] + math.sin(a2) * 50 * u, p1[1] + math.cos(a2) * 50 * u)
        d.line([p0, p1, p2], fill=BLACK, width=W(5), joint="curve")
        d.ellipse([p2[0] - 7 * u, p2[1] - 7 * u, p2[0] + 7 * u, p2[1] + 7 * u], fill=BLACK)

    # head: white circle, thick outline
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255), outline=BLACK, width=W(6))

    # hair (front), flat colour
    ol = W(3)
    if hs in ("short", "bob", "long", "spiky", "bun", "curly"):
        inner = 0.52 if hs in ("bob", "long") else 0.62
        d.polygon(crescent(cx, cy, 1.07 * r, inner * r, -172, -8, dy=0.1 * r), fill=hair_c, outline=BLACK, width=ol)
    if hs == "spiky":
        for ang in (-135, -100, -65, -35):
            a = math.radians(ang)
            b0, b1 = math.radians(ang - 13), math.radians(ang + 13)
            d.polygon([(cx + 1.0 * r * math.cos(b0), cy + 1.0 * r * math.sin(b0)),
                       (cx + 1.5 * r * math.cos(a), cy + 1.5 * r * math.sin(a)),
                       (cx + 1.0 * r * math.cos(b1), cy + 1.0 * r * math.sin(b1))], fill=hair_c, outline=BLACK, width=ol)
    elif hs == "bun":
        d.ellipse([cx - 0.36 * r, cy - 1.55 * r, cx + 0.36 * r, cy - 0.85 * r], fill=hair_c, outline=BLACK, width=ol)
    elif hs == "curly":
        for ang in range(-160, -19, 28):
            a = math.radians(ang)
            px, py = cx + 1.02 * r * math.cos(a), cy + 1.02 * r * math.sin(a)
            d.ellipse([px - 0.3 * r, py - 0.3 * r, px + 0.3 * r, py + 0.3 * r], fill=hair_c, outline=BLACK, width=ol)

    # face: flat black oval eyes, separate brows, drawn mouth
    raise_, tilt, mouth, es = EXPR.get(expr, EXPR["neutral"])
    blink = (t % 3.4) < 0.12
    for side in (-1, 1):
        ex, ey = cx + side * 0.36 * r, cy + 0.02 * r
        ew, eh = 0.1 * r * es, (0.02 if blink else 0.16) * r * es
        d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh], fill=BLACK)
        by = cy - (0.34 + raise_) * r - (0.1 * r if (expr == "thinking" and side > 0) else 0)
        outer = (ex + side * 0.2 * r, by - tilt * r * 0.3)
        inner_p = (ex - side * 0.2 * r, by + tilt * r)
        d.line([outer, inner_p], fill=BLACK, width=W(5))
    my = cy + 0.46 * r
    lw = W(4)
    if mouth == "flat":
        d.line([(cx - 0.18 * r, my), (cx + 0.18 * r, my)], fill=BLACK, width=lw)
    elif mouth == "frown_flat":
        d.line([(cx - 0.2 * r, my + 0.03 * r), (cx + 0.2 * r, my - 0.03 * r)], fill=BLACK, width=lw)
    elif mouth == "smile":
        d.arc([cx - 0.3 * r, my - 0.28 * r, cx + 0.3 * r, my + 0.14 * r], 20, 160, fill=BLACK, width=lw)
    elif mouth == "frown":
        d.arc([cx - 0.25 * r, my - 0.05 * r, cx + 0.25 * r, my + 0.3 * r], 200, 340, fill=BLACK, width=lw)
    elif mouth == "smirk":
        d.line([(cx - 0.2 * r, my + 0.04 * r), (cx + 0.12 * r, my + 0.04 * r), (cx + 0.25 * r, my - 0.06 * r)],
               fill=BLACK, width=lw)
    elif mouth == "open_o":
        d.ellipse([cx - 0.09 * r, my - 0.12 * r, cx + 0.09 * r, my + 0.14 * r], fill=BLACK)
    elif mouth == "open":
        d.ellipse([cx - 0.14 * r, my - 0.12 * r, cx + 0.14 * r, my + 0.16 * r], fill=BLACK)
    elif mouth == "laugh":
        d.chord([cx - 0.3 * r, my - 0.22 * r, cx + 0.3 * r, my + 0.3 * r], 0, 180, fill=BLACK)
    elif mouth == "wobble":
        d.line([(cx - 0.2 * r, my + 0.02 * r), (cx - 0.07 * r, my - 0.04 * r), (cx + 0.07 * r, my + 0.04 * r),
                (cx + 0.2 * r, my - 0.02 * r)], fill=BLACK, width=lw)

    acc = cast.get("accessory", "none")
    if acc == "glasses":
        for side in (-1, 1):
            ex, ey = cx + side * 0.36 * r, cy + 0.02 * r
            d.ellipse([ex - 0.27 * r, ey - 0.27 * r, ex + 0.27 * r, ey + 0.27 * r], outline=BLACK, width=W(3))
        d.line([(cx - 0.09 * r, cy), (cx + 0.09 * r, cy)], fill=BLACK, width=W(3))
    elif acc == "hat":
        hc = shade(shirt_c, 0.8)
        pts = [(cx + 1.1 * r * math.cos(math.radians(a)), cy - 0.25 * r + 0.95 * r * math.sin(math.radians(a)))
               for a in range(-180, 1, 10)]
        d.polygon(pts, fill=hc, outline=BLACK, width=ol)
        d.rounded_rectangle([cx - 1.35 * r, cy - 0.38 * r, cx + 1.35 * r, cy - 0.2 * r], radius=I(0.08 * r),
                            fill=hc, outline=BLACK, width=ol)


_noise_cache = {}


def _noise(seed, w, h):
    key = (seed, w, h)
    if key not in _noise_cache:
        if len(_noise_cache) > 12:
            _noise_cache.clear()
        rng = random.Random(seed)
        sw, sh = w // 10 + 2, h // 10 + 2
        small = Image.frombytes("L", (sw, sh), bytes(rng.getrandbits(8) for _ in range(sw * sh)))
        _noise_cache[key] = ImageOps.autocontrast(small.resize((w, h), Image.BICUBIC))
    return _noise_cache[key]


# ----------------------------------------------------------------------------- scene engine

class Scene:
    def __init__(self, story):
        self.theme = dict(story.get("theme") or {})
        self.cast = {c["name"]: c for c in story["cast"]}
        self.actors = {}
        for i, c in enumerate(story["cast"]):
            s = c.get("start") or {}
            self.actors[c["name"]] = {"x": num(s.get("x"), 0.3 + 0.2 * i, -0.6, 1.6),
                                      "z": num(s.get("z"), 0.65, 0.1, 1.1),
                                      "expr": "neutral", "pose": "idle", "gone": False}
        self.props = {}
        for i, p in enumerate(story.get("scenery") or []):
            self._merge_prop(p, f"prop{i}")
        self.motion = {}
        self.pmotion = {}
        self.cam = {}

    def _merge_prop(self, p, fallback_id=None):
        pid = str(p.get("id") or fallback_id)
        cur = self.props.setdefault(pid, {"id": pid, "type": "box", "x": 0.5, "z": 0.5, "scale": 1.0,
                                          "state": "normal", "visible": True, "lift": 0})
        for k, v in p.items():
            if v is not None:
                cur[k] = v
        return cur

    def begin_beat(self, beat):
        env = beat.get("env")
        if isinstance(env, dict):
            self.theme.update({k: v for k, v in env.items() if k in
                               ("env", "sky_top", "sky_bottom", "floor", "floor2", "wall")})
        self.pmotion = {}
        for pu in beat.get("props") or []:
            if isinstance(pu, dict) and pu.get("id") is not None:
                cur = self._merge_prop({k: v for k, v in pu.items() if k not in ("to_x", "to_z")})
                self.pmotion[cur["id"]] = (num(cur.get("x"), 0.5, -0.6, 1.6), num(cur.get("z"), 0.5, 0.05, 1.1),
                                           num(pu.get("to_x"), num(cur.get("x"), 0.5, -0.6, 1.6), -0.6, 1.6),
                                           num(pu.get("to_z"), num(cur.get("z"), 0.5, 0.05, 1.1), 0.05, 1.1))
        for pid, p in self.props.items():
            if pid not in self.pmotion:
                x, z = num(p.get("x"), 0.5, -0.6, 1.6), num(p.get("z"), 0.5, 0.05, 1.1)
                self.pmotion[pid] = (x, z, x, z)
        self.motion = {}
        listed = {}
        for a in beat.get("actors") or []:
            if isinstance(a, dict) and a.get("name") in self.actors:
                listed[a["name"]] = a
        for n, st in self.actors.items():
            a = listed.get(n, {})
            if st["gone"]:
                continue
            x0 = num(a.get("x"), st["x"], -0.6, 1.6)
            z0 = num(a.get("z"), st["z"], 0.1, 1.1)
            x1 = num(a.get("to_x"), x0, -0.6, 1.6)
            z1 = num(a.get("to_z"), z0, 0.1, 1.1)
            expr = a.get("expr") if a.get("expr") in EXPR else st["expr"]
            pose = a.get("pose") if a.get("pose") in POSES else st["pose"]
            self.motion[n] = {"x0": x0, "z0": z0, "x1": x1, "z1": z1, "expr": expr, "pose": pose,
                              "prev_pose": st["pose"], "vanish": bool(a.get("vanish")) and a.get("vanish") != "no"}
        cam = beat.get("cam") if isinstance(beat.get("cam"), dict) else {}
        z = cam.get("zoom", [1.0, 1.08])
        if not isinstance(z, (list, tuple)) or not z:
            z = [z, z]
        self.cam = {"z0": num(z[0], 1.0, 1.0, 2.4), "z1": num(z[-1], 1.08, 1.0, 2.4),
                    "focus": cam.get("focus", [0.5, 0.62])}

    def end_beat(self):
        for n, m in self.motion.items():
            st = self.actors[n]
            st.update(x=m["x1"], z=m["z1"], expr=m["expr"], pose=m["pose"])
            if m["vanish"]:
                st["gone"] = True
        for pid, (x0, z0, x1, z1) in self.pmotion.items():
            if pid in self.props:
                self.props[pid]["x"], self.props[pid]["z"] = x1, z1

    def _focus(self, tn):
        f = self.cam.get("focus")
        if isinstance(f, (list, tuple)) and len(f) == 2:
            return num(f[0], 0.5, 0, 1), num(f[1], 0.62, 0, 1)
        if f in self.motion:
            m = self.motion[f]
            sx, sy, sc = proj(lerp(m["x0"], m["x1"], ease(tn)), lerp(m["z0"], m["z1"], ease(tn)))
            return sx / CW, (sy - 150 * SS * sc) / CH
        if f in self.pmotion:
            x0, z0, x1, z1 = self.pmotion[f]
            sx, sy, sc = proj(lerp(x0, x1, ease(tn)), lerp(z0, z1, ease(tn)))
            return sx / CW, (sy - 80 * SS * sc) / CH
        return 0.5, 0.62

    def draw(self, tn, tl, t_abs):
        canvas = get_bg(self.theme).copy()
        d = ImageDraw.Draw(canvas)
        ents, shadows, glows = [], [], []
        for pid, p in self.props.items():
            if not p.get("visible", True):
                continue
            x0, z0, x1, z1 = self.pmotion.get(pid, (0.5, 0.5, 0.5, 0.5))
            sx, sy, sc = proj(lerp(x0, x1, ease(tn)), lerp(z0, z1, ease(tn)))
            u = SS * sc * num(p.get("scale"), 1.0, 0.3, 3.0)
            rx = SHADOW_RX.get(p.get("type", "box"), 70) * u
            shadows.append((sx + rx * 0.22, sy, rx, rx * 0.28))
            ents.append((sy, "prop", p, sx, sy, u))
        for n, m in self.motion.items():
            ease_t = ease(tn)
            x, z = lerp(m["x0"], m["x1"], ease_t), lerp(m["z0"], m["z1"], ease_t)
            sx, sy, sc = proj(x, z)
            u = SS * sc
            vp = 0.0
            if m["vanish"]:
                vp = max(0.0, min(1.0, (tn - 0.12) / 0.75))
            if vp < 1.0:
                shadows.append((sx + 10 * u, sy, 42 * u * (1 - 0.6 * vp), 11 * u * (1 - 0.6 * vp)))
            ents.append((sy, "actor", n, sx, sy, u, m, vp))
        for (sx, sy, rx, ry) in shadows:
            w, h = I(2 * rx) + 2, I(2 * ry) + 2
            patch = Image.new("L", (w, h), 0)
            ImageDraw.Draw(patch).ellipse([0, 0, w - 1, h - 1], fill=88)
            canvas.paste((24, 24, 40), (I(sx - rx), I(sy - ry)), patch)
        d = ImageDraw.Draw(canvas)
        for e in sorted(ents, key=lambda e: e[0]):
            if e[1] == "prop":
                _, _, p, sx, sy, u = e
                draw_prop(d, canvas, p, sx, sy, u, glows)
            else:
                _, _, n, sx, sy, u, m, vp = e
                cast = dict(self.cast[n])
                cast["_pose"] = m["pose"]
                seed = sum(ord(c) for c in n)
                walk = (abs(m["x1"] - m["x0"]) + abs(m["z1"] - m["z0"]) > 0.02) and 0.0 < tn < 1.0
                k = min(1.0, tl / 0.3)
                a0, a1 = pose_angles(m["prev_pose"], t_abs, seed), pose_angles(m["pose"], t_abs, seed)
                ang = [lerp(a0[i], a1[i], ease(k)) for i in range(4)]
                expr = m["expr"] if tn > 0.08 or m["prev_pose"] == m["pose"] else m["expr"]
                if vp > 0:
                    draw_vanishing(canvas, sx, sy, u, vp, seed, (None, expr, ang, walk, t_abs, seed, cast))
                    d = ImageDraw.Draw(canvas)
                else:
                    draw_actor(d, sx, sy, u, None, expr, ang, walk, t_abs, seed, cast)
        for (gx, gy, r, col) in glows:
            paint_glow(canvas, gx, gy, r, col)
        # camera: crop + resize (push-ins, pans)
        zoom = lerp(self.cam["z0"], self.cam["z1"], ease(tn))
        fx, fy = self._focus(tn)
        cw, ch = CW / zoom, CH / zoom
        l = max(0, min(CW - cw, fx * CW - cw / 2))
        t = max(0, min(CH - ch, fy * CH - ch / 2))
        return canvas.resize((OUT_W, OUT_H), Image.BICUBIC, box=(l, t, l + cw, t + ch))


def draw_vanishing(canvas, sx, sy, u, p, seed, args):
    lw, lh = I(320 * u), I(470 * u)
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    draw_actor(ld, lw / 2, lh - 20 * u, u, None, *args[1:])
    thr = I(255 * p)
    mask = _noise(seed, lw, lh).point(lambda v: 255 if v > thr else 0)
    layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    ox, oy = I(sx - lw / 2), I(sy - lh + 20 * u)
    canvas.paste(layer, (ox, oy), layer)
    rng = random.Random(seed + 99)
    d = ImageDraw.Draw(canvas)
    n = 70
    for i in range(n):
        px = ox + rng.uniform(0.25, 0.75) * lw
        py = oy + rng.uniform(0.15, 0.95) * lh
        birth = i / n * 0.85
        if p > birth:
            age = (p - birth) / 0.5
            if age > 1.4:
                continue
            py -= age * 70 * u
            px += math.sin(i * 1.7 + age * 3) * 12 * u
            rr = max(1.0, (3.2 - age) * u * 1.4)
            col = mix(GOLD, (255, 255, 255), 0.2) if i % 3 == 0 else GOLD
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=col)



def _beat_frames(beats, total=FPS * 10):
    durs = [max(0.5, num(b.get("dur"), 3, 0.5, 10)) for b in beats]
    s = sum(durs)
    frames = [max(1, I(total * d / s)) for d in durs]
    frames[-1] += total - sum(frames)
    if frames[-1] < 1:
        frames[-1] = 1
    return frames


def render_story(story, out_path, progress=None, thumb_path=None, max_clips=None):
    scene = Scene(story)
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{OUT_W}x{OUT_H}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path],
        stdin=subprocess.PIPE)
    clips = story["clips"][:max_clips] if max_clips else story["clips"]
    thumb_clip = len(clips) // 2
    frame_no = 0
    try:
        for ci, clip in enumerate(clips):
            beats = [b for b in clip.get("beats", []) if isinstance(b, dict)] or [{}]
            for bi, (beat, nf) in enumerate(zip(beats, _beat_frames(beats))):
                scene.begin_beat(beat)
                for f in range(nf):
                    tn = f / max(1, nf - 1)
                    img = scene.draw(tn, f / FPS, frame_no / FPS)
                    ff.stdin.write(img.tobytes())
                    frame_no += 1
                    if thumb_path and ci == thumb_clip and bi == 0 and f == int(nf * 0.8):
                        img.convert("RGB").save(thumb_path, quality=90)
                scene.end_beat()
            if progress:
                progress(ci + 1, len(clips))
    finally:
        ff.stdin.close()
        ff.wait()
    return out_path


if __name__ == "__main__":
    # python -m bot.render sample_story.json out.mp4
    story = json.load(open(sys.argv[1]))
    render_story(story, sys.argv[2], thumb_path="thumb.jpg", max_clips=1)
