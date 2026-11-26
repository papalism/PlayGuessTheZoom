#!/usr/bin/env python3
"""Render the Guess the Zoom Short: "Can You Guess 3 App Logos in 15 Seconds?"

Output: guess-the-zoom-app-logos-01.mp4 — 1080x1920, 30 fps, H.264 + AAC, 15.0 s.

Requirements: python3, pillow, numpy, cairosvg, ffmpeg (libx264 + aac).
    pip install pillow numpy cairosvg
    python3 render.py [output.mp4]
"""
import io
import math
import os
import re
import subprocess
import sys
import wave

import cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "guess-the-zoom-app-logos-01.mp4")

W, H, FPS, DUR = 1080, 1920, 30, 15.0
NFRAMES = int(DUR * FPS)
SR = 48000

# --- Guess the Zoom palette -------------------------------------------------
CHARCOAL = (30, 30, 33)
CHARCOAL_2 = (44, 44, 49)
YELLOW = (255, 212, 0)
WHITE = (255, 255, 255)
GREY = (170, 170, 178)

FONT_DIR = os.path.join(HERE, "assets", "fonts")  # bundled Inter (OFL)
def font(weight, size):
    for p in (os.path.join(FONT_DIR, f"Inter-{weight}.otf"), os.path.join(HERE, "assets", "fonts", f"Inter-{weight}.otf")):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)

# --- Layout (kept inside the Shorts safe zone) ------------------------------
PANEL = 700                       # zoom window size (px)
PANEL_X, PANEL_Y = (W - PANEL) // 2, 540
RING_C = (540, 1352)              # countdown ring centre
RING_R = 98

# --- Logos (official marks, via Simple Icons, CC0 — sources in assets/SOURCES.md)
def logo_path(slug):
    svg = open(os.path.join(HERE, "assets", "logos", f"{slug}.svg")).read()
    return re.search(r'<path d="([^"]+)"', svg).group(1)

# Tile is 32x32 units; the 24-unit mark is scaled 0.8 about the centre: T(u)=6.4+0.8u
TILE = 32.0
def to_tile(u, v):
    return 6.4 + 0.8 * u, 6.4 + 0.8 * v

ROUNDS = [
    dict(name="Snapchat", slug="snapchat", level="EASY",
         tile_bg="#FFFC00", body=lambda d: f'<path d="{d}" fill="#FFFFFF" stroke="#000000" stroke-width="1.0" stroke-linejoin="round"/>',
         clue=(5.6, 7.0, 12.0)),          # top-left of the ghost's head outline (logo units: cx, cy, width)
    dict(name="Discord", slug="discord", level="MEDIUM",
         tile_bg="#5865F2", body=lambda d: f'<path d="{d}" fill="#FFFFFF"/>',
         clue=(5.0, 13.4, 11.0)),         # left eye + left edge of the controller body
    dict(name="Spotify", slug="spotify", level="HARD",
         tile_bg="#000000", body=lambda d: f'<path d="{d}" fill="#1ED760"/>',
         clue=(5.6, 8.8, 4.4)),          # a short piece of the top curved line
]

def tile_svg(r, vb, size):
    x, y, w = vb
    d = logo_path(r["slug"])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="{x:.5f} {y:.5f} {w:.5f} {w:.5f}">'
            f'<rect x="-200" y="-200" width="432" height="432" fill="#2C2C31"/>'
            f'<rect x="0" y="0" width="32" height="32" rx="7.2" fill="{r["tile_bg"]}"/>'
            f'<g transform="translate(6.4 6.4) scale(0.8)">{r["body"](d)}</g></svg>')

def render_tile(r, vb, size):
    png = cairosvg.svg2png(bytestring=tile_svg(r, vb, size).encode(), output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert("RGB")

FULL_VB = (-1.2, -1.2, 34.4)   # whole tile with a little margin

def clue_vb(r):
    cx, cy, w = r["clue"]
    tx, ty = to_tile(cx, cy)
    tw = 0.8 * w
    return (tx - tw / 2, ty - tw / 2, tw)

# --- Helpers ---------------------------------------------------------------
def ease_io(t):
    t = min(max(t, 0.0), 1.0)
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2

def ease_out_back(t, s=1.9):
    t = min(max(t, 0.0), 1.0) - 1
    return 1 + (s + 1) * t ** 3 + s * t ** 2

def lerp_vb(a, b, k):
    # interpolate centre linearly and width geometrically for a natural zoom
    ac = (a[0] + a[2] / 2, a[1] + a[2] / 2)
    bc = (b[0] + b[2] / 2, b[1] + b[2] / 2)
    w = math.exp(math.log(a[2]) * (1 - k) + math.log(b[2]) * k)
    cx = ac[0] + (bc[0] - ac[0]) * k
    cy = ac[1] + (bc[1] - ac[1]) * k
    return (cx - w / 2, cy - w / 2, w)

def rounded_mask(size, radius):
    m = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size * 2 - 1, size * 2 - 1], radius * 2, fill=255)
    return m.resize((size, size), Image.LANCZOS)

def text_center(img, xy, s, fnt, fill, scale=1.0, tracking=0):
    """Draw text centred at xy, optionally scaled (for pop animations)."""
    if scale <= 0.01:
        return
    if tracking:
        s = s  # tracking handled below
    bbox = fnt.getbbox(s)
    tw = bbox[2] - bbox[0] + tracking * max(len(s) - 1, 0)
    th = bbox[3] - bbox[1]
    pad = 20
    layer = Image.new("RGBA", (int(tw) + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if tracking:
        x = pad - bbox[0]
        for ch in s:
            d.text((x, pad - bbox[1]), ch, font=fnt, fill=fill)
            x += fnt.getlength(ch) + tracking
    else:
        d.text((pad - bbox[0], pad - bbox[1]), s, font=fnt, fill=fill)
    if abs(scale - 1.0) > 1e-3:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.LANCZOS)
    img.alpha_composite(layer, (int(xy[0] - layer.width / 2), int(xy[1] - layer.height / 2)))

# --- Static assets ---------------------------------------------------------
def make_background():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H * 0.45) / H) ** 2)
    k = np.clip(1.0 - d * 1.1, 0, 1)[..., None]
    base = np.array(CHARCOAL, np.float32)
    hi = np.array((40, 40, 44), np.float32)
    arr = base * (1 - k) + hi * k
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")

F_BRAND = font("ExtraBold", 34)
F_HEAD = font("Black", 88)
F_SUB = font("Bold", 38)
F_TIMER = font("Black", 150)
F_NAME = font("Black", 104)
F_SMALL = font("ExtraBold", 40)
F_ROW = font("Black", 82)
F_ROWNUM = font("Black", 60)
F_END = font("Black", 96)
F_CTA = font("ExtraBold", 50)

BG = make_background()
PANEL_MASK = rounded_mask(PANEL, 56)
FULL_TILES = {r["slug"]: render_tile(r, (0, 0, 32), 220) for r in ROUNDS}
TILE_MASK = rounded_mask(220, 50)

ROUND_LEN = 4.0
REVEAL_AT = 3.0      # countdown 3-2-1 runs 0..3s, zoom-out reveal at 3s
ZOOM_LEN = 0.45

def draw_ring(img, frac, number, num_scale):
    d = ImageDraw.Draw(img)
    cx, cy = RING_C
    box = [cx - RING_R, cy - RING_R, cx + RING_R, cy + RING_R]
    d.ellipse(box, fill=(24, 24, 27, 255), outline=(62, 62, 68, 255), width=14)
    if frac > 0:
        d.arc(box, -90, -90 + 360 * frac, fill=YELLOW + (255,), width=14)
    text_center(img, (cx, cy - 6), str(number), F_TIMER, YELLOW + (255,), scale=num_scale)

def frame_round(img, ri, t):
    r = ROUNDS[ri]
    # Header
    text_center(img, (540, 300), "GUESS THE ZOOM", F_BRAND, YELLOW + (255,), tracking=6)
    text_center(img, (540, 395), "Guess the app!", F_HEAD, WHITE + (255,))
    text_center(img, (540, 478), f"ROUND {ri + 1} OF 3  ·  {r['level']}", F_SUB, GREY + (255,), tracking=2)

    # Zoom window
    k = ease_io((t - REVEAL_AT) / ZOOM_LEN) if t >= REVEAL_AT else 0.0
    vb = lerp_vb(clue_vb(r), FULL_VB, k)
    tile = render_tile(r, vb, PANEL).convert("RGBA")
    # soft shadow + border
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([PANEL_X - 8, PANEL_Y - 8, PANEL_X + PANEL + 8, PANEL_Y + PANEL + 8], 62,
                        fill=(16, 16, 18, 255))
    img.paste(tile, (PANEL_X, PANEL_Y), PANEL_MASK)
    border = YELLOW if t >= REVEAL_AT else (78, 78, 86)
    d.rounded_rectangle([PANEL_X - 4, PANEL_Y - 4, PANEL_X + PANEL + 4, PANEL_Y + PANEL + 4], 60,
                        outline=border + (255,), width=6)
    if t < REVEAL_AT:
        # "zoomed" badge
        bx, by = PANEL_X + PANEL - 96, PANEL_Y + 56
        d.rounded_rectangle([bx - 62, by - 32, bx + 62, by + 32], 32, fill=(20, 20, 22, 235))
        text_center(img, (bx, by), f"{FULL_VB[2] / clue_vb(r)[2]:.0f}x", F_SMALL, YELLOW + (255,))

    if t < REVEAL_AT:
        sec = int(t)
        number = 3 - sec
        frac = 1.0 - t / REVEAL_AT
        local = t - sec
        num_scale = 0.75 + 0.25 * ease_out_back(local / 0.22)
        draw_ring(img, frac, number, num_scale)
    else:
        lt = t - REVEAL_AT
        s = ease_out_back(lt / 0.3)
        text_center(img, (540, 1318), r["name"], F_NAME, WHITE + (255,), scale=s)
        text_center(img, (540, 1418), "ANSWER", F_SMALL, YELLOW + (255,), scale=s, tracking=8)

def frame_end(img, t):
    text_center(img, (540, 300), "GUESS THE ZOOM", F_BRAND, YELLOW + (255,), tracking=6)
    text_center(img, (540, 410), "Did you get 3/3?", F_END, WHITE + (255,), scale=ease_out_back(t / 0.3))
    for i, r in enumerate(ROUNDS):
        lt = t - 0.12 - i * 0.14
        if lt <= 0:
            continue
        s = ease_out_back(lt / 0.3)
        cy = 640 + i * 262
        # icon
        size = max(1, int(220 * s))
        icon = FULL_TILES[r["slug"]].resize((size, size), Image.LANCZOS).convert("RGBA")
        mask = TILE_MASK.resize((size, size), Image.LANCZOS)
        img.paste(icon, (int(290 - size / 2), int(cy - size / 2)), mask)
        # number + name
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        text_center(layer, (450, cy), f"{i + 1}", F_ROWNUM, YELLOW + (255,))
        d = ImageDraw.Draw(layer)
        bb = F_ROW.getbbox(r["name"])
        d.text((500 - bb[0], cy - (bb[1] + bb[3]) / 2), r["name"], font=F_ROW, fill=WHITE + (255,))
        if s < 0.999:
            a = np.array(layer)
            a[..., 3] = (a[..., 3] * min(1.0, max(0.0, lt / 0.2))).astype(np.uint8)
            layer = Image.fromarray(a)
        img.alpha_composite(layer)
    if t > 0.7:
        text_center(img, (540, 1440), "Comment your score!", F_CTA, YELLOW + (255,), scale=ease_out_back((t - 0.7) / 0.3))

def render_frame(i):
    t = i / FPS
    img = BG.copy()
    if t < 12.0:
        ri = int(t // ROUND_LEN)
        frame_round(img, ri, t - ri * ROUND_LEN)
    else:
        frame_end(img, t - 12.0)
    return img.convert("RGB")

# --- Audio -----------------------------------------------------------------
def tone(freq0, freq1, dur, decay, amp):
    n = int(SR * dur)
    tt = np.arange(n) / SR
    f = freq0 + (freq1 - freq0) * (tt / dur)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.exp(-tt / decay) * np.minimum(1, tt / 0.002)
    return amp * np.sin(ph) * env

def tick():
    # soft wooden tick: short high sine + a quieter lower body
    return tone(2100, 1900, 0.06, 0.010, 0.22) + tone(900, 850, 0.06, 0.016, 0.12)

def pop():
    # short bubbly pop: fast upward sweep with a little noise transient
    s = tone(260, 1100, 0.11, 0.035, 0.55)
    n = int(SR * 0.012)
    s[:n] += np.random.default_rng(7).normal(0, 0.08, n) * np.linspace(1, 0, n)
    return s

def chime():
    out = np.zeros(int(SR * 0.9))
    for k, f in enumerate((784.0, 987.8, 1174.7)):  # G5 B5 D6
        s = tone(f, f, 0.8, 0.25, 0.14)
        o = int(SR * 0.07 * k)
        out[o:o + len(s)] += s[: len(out) - o]
    return out

def build_audio(path):
    buf = np.zeros(int(SR * DUR) + SR)
    def add(sig, at):
        o = int(at * SR)
        buf[o:o + len(sig)] += sig
    for rr in range(3):
        base = rr * ROUND_LEN
        for s in range(3):
            add(tick(), base + s)               # tick on every countdown second
        add(pop(), base + REVEAL_AT)            # pop on reveal
    add(pop(), 12.0)
    add(chime(), 12.05)
    buf = buf[: int(SR * DUR)]
    buf = np.clip(buf, -0.98, 0.98)
    pcm = (buf * 32767).astype(np.int16)
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(stereo.tobytes())

# --- Main ------------------------------------------------------------------
def main():
    wav = OUT[:-4] + ".wav"
    build_audio(wav)
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav,
           "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "16",
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
           "-t", f"{DUR}", "-movflags", "+faststart", OUT]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(NFRAMES):
        p.stdin.write(render_frame(i).tobytes())
        if i % 60 == 0:
            print(f"frame {i}/{NFRAMES}", flush=True)
    p.stdin.close()
    if p.wait() != 0:
        sys.exit("ffmpeg failed")
    os.remove(wav)
    print("wrote", OUT)

if __name__ == "__main__":
    if os.environ.get("PREVIEW"):
        for t in map(float, os.environ["PREVIEW"].split(",")):
            render_frame(int(round(t * FPS))).save(os.path.join(os.environ.get("PREVIEW_DIR", "."), f"preview_{t:05.2f}.png"))
    else:
        main()
