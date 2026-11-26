#!/usr/bin/env python3
"""Render the Guess the Zoom Short: "Guess the Word From 2 Emojis! 🧩"

Output: guess-the-zoom-emoji-words-01.mp4 — 1080x1920, 30 fps, H.264 + AAC, 30.0 s.
All emoji art (Twemoji SVGs) and fonts (Inter) are bundled, so it renders the
same on a laptop or a GitHub Actions runner.

    pip install pillow numpy cairosvg
    python3 render.py [output.mp4]
    PREVIEW=1.0,9.5 PREVIEW_DIR=/tmp python3 render.py   # stills only
"""
import io
import math
import os
import subprocess
import sys
import wave

import cairosvg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "guess-the-zoom-emoji-words-01.mp4")

W, H, FPS, DUR = 1080, 1920, 30, 30.0
NFRAMES = int(DUR * FPS)
SR = 48000

ROUND_LEN, GUESS_LEN = 9.0, 7.0          # 7 s to guess + 2 s reveal
FIRST = 1.0                              # round 1 guessing starts at 1 s (0-1 s = opening on the clues)
TRANS = 0.22                             # push transition at the end of each reveal

ROUNDS = [
    dict(level="EASY", level_col=(46, 204, 64), a="1f9b7", b="1faa5", word="TOOTHBRUSH",
         bg=((24, 92, 255), (0, 170, 255))),            # bright blue
    dict(level="MEDIUM", level_col=(255, 196, 0), a="2b50", b="1f41f", word="STARFISH",
         bg=((118, 40, 230), (196, 80, 255))),          # purple
    dict(level="HARD", level_col=(255, 59, 48), a="1f9e0", b="26c8", word="BRAINSTORM",
         bg=((255, 98, 0), (255, 170, 30))),            # orange
]
END_BG = ((24, 92, 255), (150, 50, 240))

# Round 1: 0-8 guess (0-1 s opening on the clues), 8-10 reveal; R2 10-17 / 17-19; R3 19-26 / 26-28; end card 28-30.

# --- Fonts & emoji ---------------------------------------------------------
def font(weight, size):
    return ImageFont.truetype(os.path.join(ROOT, "assets", "fonts", f"Inter-{weight}.otf"), size)

_emoji_cache = {}
def emoji(code, size):
    key = (code, size)
    if key not in _emoji_cache:
        svg = open(os.path.join(HERE, "assets", "emoji", f"{code}.svg"), "rb").read()
        png = cairosvg.svg2png(bytestring=svg, output_width=size, output_height=size)
        _emoji_cache[key] = Image.open(io.BytesIO(png)).convert("RGBA")
    return _emoji_cache[key]

# --- Easing ------------------------------------------------------------------
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))
def ease_out_back(t, s=1.7):
    t = clamp(t) - 1
    return 1 + (s + 1) * t ** 3 + s * t ** 2
def ease_io(t):
    t = clamp(t)
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2
def ease_out(t):
    return 1 - (1 - clamp(t)) ** 3

# --- Drawing helpers ---------------------------------------------------------
def text_layer(s, fnt, fill, stroke=0, stroke_fill=(0, 0, 0, 255), shadow=True):
    bb = fnt.getbbox(s, stroke_width=stroke)
    pad = 24
    w, h = bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2
    layer = Image.new("RGBA", (w, h + 10), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pad - bb[0], pad - bb[1] + 8), s, font=fnt, fill=(0, 0, 0, 110),
                                stroke_width=stroke, stroke_fill=(0, 0, 0, 110))
        layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4)))
    ImageDraw.Draw(layer).text((pad - bb[0], pad - bb[1]), s, font=fnt, fill=fill,
                               stroke_width=stroke, stroke_fill=stroke_fill)
    return layer

def paste_center(img, layer, cx, cy, scale=1.0, alpha=1.0):
    if scale <= 0.01 or alpha <= 0.01:
        return
    if abs(scale - 1) > 1e-3:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))), Image.BICUBIC)
    if alpha < 0.999:
        a = layer.getchannel("A").point(lambda v: int(v * alpha))
        layer = layer.copy(); layer.putalpha(a)
    img.alpha_composite(layer, (int(round(cx - layer.width / 2)), int(round(cy - layer.height / 2))))

def fit_font(s, weight, size, max_w, stroke=0):
    while size > 20 and font(weight, size).getbbox(s, stroke_width=stroke)[2] > max_w:
        size -= 2
    return font(weight, size)

# --- Backgrounds -------------------------------------------------------------
YY, XX = np.mgrid[0:H, 0:W].astype(np.float32)
ANG = np.arctan2(YY - 860, XX - 540)
RAD = np.sqrt((XX - 540) ** 2 + (YY - 860) ** 2)

def make_bg(cols, rot):
    c0, c1 = (np.array(c, np.float32) for c in cols)
    k = np.clip(1 - RAD / 1300, 0, 1)[..., None]
    base = c0 * (1 - k) + c1 * k
    rays = (np.sin(ANG * 12 + rot) > 0.25).astype(np.float32)[..., None]
    base = base * (1 - 0.10 * rays) + 255 * 0.10 * rays * k
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")

# Ray rotation is quantised so backgrounds can be cached.
_bg_cache = {}
def background(cols, t):
    step = int(t * 6) % 120
    key = (cols, step)
    if key not in _bg_cache:
        _bg_cache[key] = make_bg(cols, step * (2 * math.pi / 12) / 120 * 3)
    return _bg_cache[key].copy()

# Confetti (fixed seed, drifting slowly)
RNG = np.random.default_rng(3)
CONFETTI = [(RNG.uniform(0, W), RNG.uniform(0, H), RNG.uniform(10, 22), RNG.uniform(20, 60),
             tuple(int(v) for v in RNG.choice([(255, 230, 0), (255, 255, 255), (255, 80, 160), (0, 230, 200)])),
             RNG.uniform(0, 6.28)) for _ in range(26)]
def draw_confetti(img, t):
    d = ImageDraw.Draw(img)
    for x, y, r, v, col, ph in CONFETTI:
        yy = (y + v * t) % (H + 60) - 30
        xx = x + 14 * math.sin(t * 1.3 + ph)
        # keep confetti out of the central play area
        if 560 < yy < 1460 and 90 < xx < 990:
            continue
        d.ellipse([xx - r / 2, yy - r / 2, xx + r / 2, yy + r / 2], fill=col + (150,))

# --- Static UI pieces --------------------------------------------------------
F_TITLE = fit_font("GUESS THE WORD!", "Black", 104, 900, stroke=8)
TITLE = text_layer("GUESS THE WORD!", F_TITLE, (255, 255, 255, 255), stroke=8, stroke_fill=(20, 20, 40, 255))
F_PILL = font("Black", 42)
F_PLUS = font("Black", 150)
F_TILE = font("Black", 66)
F_TIMER = font("Black", 54)
F_SMALL = font("ExtraBold", 40)

CARD = 384
CARD_CY = 880
CARD_X = (310, 770)
EMOJI_SZ = 300

def card_layer(code):
    s = CARD + 40
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sh = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([20, 32, 20 + CARD, 32 + CARD], 64, fill=(0, 0, 0, 90))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
    ImageDraw.Draw(layer).rounded_rectangle([20, 20, 20 + CARD, 20 + CARD], 64, fill=(255, 255, 255, 255),
                                            outline=(255, 214, 0, 255), width=10)
    e = emoji(code, EMOJI_SZ)
    layer.alpha_composite(e, (20 + (CARD - EMOJI_SZ) // 2, 20 + (CARD - EMOJI_SZ) // 2))
    return layer
CARDS = {c: card_layer(c) for r in ROUNDS for c in (r["a"], r["b"])}

def pill(text, col):
    tl = text_layer(text, F_PILL, (255, 255, 255, 255), shadow=False)
    w, h = tl.width + 30, 84
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle([0, 0, w - 1, h - 1], h // 2, fill=col + (255,),
                                            outline=(255, 255, 255, 255), width=5)
    layer.alpha_composite(tl, ((w - tl.width) // 2, (h - tl.height) // 2 + 2))
    return layer

TILE_W, TILE_GAP, TILE_Y = 72, 8, 1185
def tiles_layer(word, shown, t_reveal, col):
    """Letter tiles: blank while guessing (shows letter count), letters pop in on reveal."""
    n = len(word)
    total = n * TILE_W + (n - 1) * TILE_GAP
    x0 = (W - total) / 2
    layer = Image.new("RGBA", (W, 160), (0, 0, 0, 0))
    for i, ch in enumerate(word):
        x = x0 + i * (TILE_W + TILE_GAP)
        lt = t_reveal - 0.35 - i * 0.035 if shown else -1
        s = ease_out_back(lt / 0.22) if lt > 0 else 0
        filled = lt > 0
        tile = Image.new("RGBA", (TILE_W + 20, 120), (0, 0, 0, 0))
        dd = ImageDraw.Draw(tile)
        dd.rounded_rectangle([10, 14, 10 + TILE_W, 14 + 92], 16, fill=(0, 0, 0, 70))
        dd.rounded_rectangle([10, 8, 10 + TILE_W, 8 + 92], 16,
                             fill=(255, 214, 0, 255) if filled else (255, 255, 255, 60),
                             outline=(255, 255, 255, 255), width=4)
        if filled:
            tl = text_layer(ch, F_TILE, (25, 20, 50, 255), shadow=False)
            paste_center(tile, tl, 10 + TILE_W / 2, 8 + 46 + 2, scale=max(0.01, s))
        layer.alpha_composite(tile, (int(x - 10), 20))
    return layer

def timer_bar(img, frac, secs_left, urgent):
    x0, x1, y, h = 150, 930, 1360, 48
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0 - 6, y - 6, x1 + 6, y + h + 6], (h + 12) // 2, fill=(20, 20, 40, 200))
    d.rounded_rectangle([x0, y, x1, y + h], h // 2, fill=(255, 255, 255, 70))
    if frac > 0:
        col = (255, 59, 48) if urgent else (255, 214, 0)
        xe = x0 + max(h, (x1 - x0) * frac)
        d.rounded_rectangle([x0, y, xe, y + h], h // 2, fill=col + (255,))
    label = text_layer(f"{secs_left}s", F_TIMER, (255, 255, 255, 255), stroke=5, stroke_fill=(20, 20, 40, 255))
    paste_center(img, label, 540, y + h + 62)

# --- Round frame ---------------------------------------------------------------
def guess_window(i):
    g0 = 0.0 if i == 0 else FIRST + i * ROUND_LEN
    g1 = FIRST + i * ROUND_LEN + GUESS_LEN
    return g0, g1, FIRST + (i + 1) * ROUND_LEN

def frame_round(i, t):
    r = ROUNDS[i]
    g0, g1, end = guess_window(i)
    img = background(r["bg"], t)
    draw_confetti(img, t)
    paste_center(img, TITLE, 540, 350)
    paste_center(img, pill(f"ROUND {i + 1}/3  ·  {r['level']}", r["level_col"]), 540, 485)

    revealing = t >= g1
    tr = t - g1
    # Clues slide together on the reveal
    k = ease_io(tr / 0.35) if revealing else 0.0
    ax = CARD_X[0] + (540 - 150 - CARD_X[0]) * k
    bx = CARD_X[1] + (540 + 150 - CARD_X[1]) * k
    sc = 1.0 - 0.18 * k
    bump = 1.0 + 0.08 * math.sin(math.pi * clamp((tr - 0.3) / 0.25)) if revealing else 1.0
    cy = CARD_CY
    paste_center(img, CARDS[r["a"]], ax, cy, scale=sc * bump)
    paste_center(img, CARDS[r["b"]], bx, cy, scale=sc * bump)
    # "+" between the clues (stays readable when they meet)
    plus = text_layer("+", F_PLUS, (255, 255, 255, 255), stroke=10, stroke_fill=(20, 20, 40, 255))
    paste_center(img, plus, 540, cy - 6, scale=1.0 - 0.25 * k)

    img.alpha_composite(tiles_layer(r["word"], revealing, tr, r["level_col"]), (0, TILE_Y - 20 - 60))

    if not revealing:
        # timer counts the 7 s of guessing; round 1's opening second shows a full bar
        gs = FIRST + i * ROUND_LEN
        left = clamp((g1 - t) / GUESS_LEN)
        secs = min(7, max(1, math.ceil(g1 - t - 1e-6)))
        timer_bar(img, left, secs, urgent=(g1 - t) <= 2.0)
        hint = text_layer(f"{len(r['word'])} LETTERS", F_SMALL, (255, 255, 255, 235), stroke=4,
                          stroke_fill=(20, 20, 40, 255))
        paste_center(img, hint, 540, 1300)
    else:
        s = ease_out_back((tr - 0.3) / 0.3)
        banner = text_layer("CORRECT ANSWER!", font("Black", 64), (255, 255, 255, 255), stroke=6,
                            stroke_fill=(20, 20, 40, 255))
        paste_center(img, banner, 540, 1390, scale=max(0.01, s))
    return img

# --- End card ----------------------------------------------------------------
SCORES = [("0/3", (255, 59, 48)), ("1/3", (255, 140, 0)), ("2/3", (255, 196, 0)), ("3/3", (46, 204, 64))]
def frame_end(t):
    lt = t - (FIRST + 3 * ROUND_LEN)
    img = background(END_BG, t)
    draw_confetti(img, t)
    paste_center(img, emoji("1f9e9", 150), 540, 340, scale=ease_out_back(lt / 0.3))
    f = fit_font("How many did", "Black", 104, 900, stroke=8)
    paste_center(img, text_layer("How many did", f, (255, 255, 255, 255), stroke=8, stroke_fill=(20, 20, 40, 255)),
                 540, 520, scale=ease_out_back(lt / 0.3))
    paste_center(img, text_layer("you get?", f, (255, 255, 255, 255), stroke=8, stroke_fill=(20, 20, 40, 255)),
                 540, 640, scale=ease_out_back((lt - 0.05) / 0.3))
    for j, (s, col) in enumerate(SCORES):
        x = 330 + (j % 2) * 420
        y = 870 + (j // 2) * 250
        tt = lt - 0.15 - j * 0.08
        if tt <= 0:
            continue
        chip = Image.new("RGBA", (380, 210), (0, 0, 0, 0))
        dd = ImageDraw.Draw(chip)
        dd.rounded_rectangle([10, 22, 370, 202], 44, fill=(0, 0, 0, 80))
        dd.rounded_rectangle([10, 10, 370, 190], 44, fill=col + (255,), outline=(255, 255, 255, 255), width=8)
        tl = text_layer(s, font("Black", 110), (255, 255, 255, 255), stroke=6, stroke_fill=(20, 20, 40, 255),
                        shadow=False)
        paste_center(chip, tl, 190, 100)
        paste_center(img, chip, x, y, scale=ease_out_back(tt / 0.25))
    if lt > 0.5:
        cta = text_layer("Comment your score!", font("Black", 62), (255, 230, 0, 255), stroke=6,
                         stroke_fill=(20, 20, 40, 255))
        paste_center(img, cta, 540, 1380, scale=ease_out_back((lt - 0.5) / 0.3))
    return img

# --- Compose ---------------------------------------------------------------
def scene(t):
    for i in range(3):
        if t < FIRST + (i + 1) * ROUND_LEN:
            return frame_round(i, t)
    return frame_end(t)

def render_frame(n):
    t = n / FPS
    img = scene(t)
    # quick push transition: last TRANS seconds of each reveal slide out to the left
    for i in range(3):
        b = FIRST + (i + 1) * ROUND_LEN
        if b - TRANS <= t < b:
            k = ease_io((t - (b - TRANS)) / TRANS)
            nxt = frame_round(i + 1, b) if i < 2 else frame_end(b)
            out = Image.new("RGBA", (W, H))
            off = int(W * k)
            out.alpha_composite(img, (-off, 0)) if off < W else None
            out.alpha_composite(nxt, (W - off, 0)) if off > 0 else None
            img = out
    return img.convert("RGB")

# --- Audio (all synthesised here: original music + SFX) --------------------
def env_tone(freqs, dur, decay, amp, attack=0.004, kind="sine"):
    n = int(SR * dur)
    tt = np.arange(n) / SR
    sig = np.zeros(n)
    for f in np.atleast_1d(freqs):
        ph = 2 * np.pi * f * tt
        if kind == "sine":
            sig += np.sin(ph)
        elif kind == "pluck":
            sig += np.sin(ph) + 0.35 * np.sin(2 * ph) + 0.12 * np.sin(3 * ph)
        elif kind == "square":
            sig += np.tanh(3 * np.sin(ph)) * 0.6
    env = np.minimum(1, tt / attack) * np.exp(-tt / decay)
    return amp * sig * env / max(1, len(np.atleast_1d(freqs)))

def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)

def music():
    """Original 128 BPM game-show loop: I–V–vi–IV in D major, bass + stabs + hats + kick."""
    bpm = 128
    beat = 60 / bpm
    out = np.zeros(int(SR * (DUR + 2)))
    def add(sig, at):
        o = int(at * SR)
        e = min(len(out), o + len(sig))
        out[o:e] += sig[: e - o]
    prog = [(62, [62, 66, 69]), (69, [61, 64, 69]), (71, [62, 66, 71]), (67, [62, 67, 71])]  # D A Bm G
    melody = [74, 76, 78, 76, 73, 74, 76, 81, 78, 76, 74, 71, 74, 76, 79, 78]
    nbeats = int(DUR / beat) + 1
    for b in range(nbeats):
        t0 = b * beat
        bar = (b // 4) % 4
        root, chord = prog[bar]
        # kick on every beat, snare-ish clap on 2 & 4
        add(env_tone([55, 110], 0.18, 0.05, 0.42), t0)
        if b % 2 == 1:
            nz = np.random.default_rng(b).normal(0, 1, int(SR * 0.12)) * np.exp(-np.arange(int(SR * 0.12)) / (SR * 0.03))
            add(0.10 * nz, t0)
        # off-beat hats
        hz = np.random.default_rng(1000 + b).normal(0, 1, int(SR * 0.04)) * np.exp(-np.arange(int(SR * 0.04)) / (SR * 0.008))
        add(0.05 * np.diff(hz, prepend=0), t0 + beat / 2)
        # bass on 1 and the "and" of 2
        add(env_tone(midi(root - 24), beat * 0.9, 0.22, 0.30, kind="pluck"), t0)
        # chord stabs on the off-beat
        add(env_tone([midi(m) for m in chord], beat * 0.45, 0.09, 0.16, kind="square"), t0 + beat / 2)
        # light bell melody every beat in bars 2 & 4 of each phrase
        if (b // 4) % 2 == 1:
            add(env_tone(midi(melody[b % 16]), beat, 0.18, 0.10, kind="pluck"), t0)
    return out[: int(SR * DUR)]

def tick():
    return env_tone([1800], 0.05, 0.010, 0.20) + env_tone([700], 0.05, 0.015, 0.10)

def chime():
    s = np.zeros(int(SR * 1.0))
    for k, m in enumerate((84, 88, 91, 96)):           # C6 E6 G6 C7 arpeggio
        tone = env_tone([midi(m), midi(m) * 2.01], 0.8, 0.28, 0.20)
        o = int(SR * 0.055 * k)
        s[o:o + len(tone)] += tone[: len(s) - o]
    return s

def pop():
    n = int(SR * 0.1)
    tt = np.arange(n) / SR
    f = 300 + 900 * tt / 0.1
    return 0.40 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt / 0.03)

def whoosh():
    n = int(SR * 0.3)
    nz = np.random.default_rng(9).normal(0, 1, n)
    # band-limited by simple moving average, swelled envelope
    k = 24
    nz = np.convolve(nz, np.ones(k) / k, mode="same") * 3
    env = np.sin(np.pi * np.arange(n) / n) ** 2
    return 0.22 * nz * env

def fanfare():
    s = np.zeros(int(SR * 1.6))
    for k, (m, d) in enumerate([(74, 0.12), (78, 0.12), (81, 0.12), (86, 0.9)]):
        tone = env_tone([midi(m), midi(m - 12)], d + 0.4, 0.35, 0.20, kind="pluck")
        o = int(SR * 0.12 * k)
        s[o:o + len(tone)] += tone[: len(s) - o]
    return s

def build_audio(path):
    buf = 0.45 * music()
    def add(sig, at):
        o = int(at * SR)
        e = min(len(buf), o + len(sig))
        if e > o:
            buf[o:e] += sig[: e - o]
    for i in range(3):
        g0, g1, end = guess_window(i)
        gs = FIRST + i * ROUND_LEN
        for s in range(7):
            add(tick(), gs + s)                 # tick each second of the 7 s guess
        add(chime(), g1 + 0.02)                 # chime as the clues come together
        add(pop(), g1 + 0.33)                   # pop as the answer appears
        add(whoosh(), end - 0.28)               # quick transition
    add(fanfare(), FIRST + 3 * ROUND_LEN + 0.05)
    # gentle fade at the very end
    fl = int(SR * 0.4)
    buf[-fl:] *= np.linspace(1, 0, fl)
    peak = np.max(np.abs(buf))
    buf = buf / max(1.0, peak / 0.95)
    pcm = (buf * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(np.repeat(pcm[:, None], 2, axis=1).tobytes())

def main():
    wav = OUT[:-4] + ".wav"
    build_audio(wav)
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", wav, "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-profile:v", "high", "-preset", "medium", "-crf", "17",
           "-pix_fmt", "yuv420p", "-g", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
           "-t", f"{DUR}", "-movflags", "+faststart", OUT]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for n in range(NFRAMES):
        p.stdin.write(render_frame(n).tobytes())
        if n % 90 == 0:
            print(f"frame {n}/{NFRAMES}", flush=True)
    p.stdin.close()
    if p.wait() != 0:
        sys.exit("ffmpeg failed")
    os.remove(wav)
    print("wrote", OUT)

if __name__ == "__main__":
    if os.environ.get("PREVIEW"):
        d = os.environ.get("PREVIEW_DIR", ".")
        for t in map(float, os.environ["PREVIEW"].split(",")):
            render_frame(int(round(t * FPS))).save(os.path.join(d, f"preview_{t:05.2f}.png"))
    else:
        main()
