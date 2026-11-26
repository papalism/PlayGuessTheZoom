# Guess the Zoom — "Guess the Word From 2 Emojis! 🧩"

Output: `guess-the-zoom-emoji-words-01.mp4`. The file is 1080×1920, 30 fps, H.264 High with AAC 48 kHz stereo, and runs exactly 30.0 s.

| Time | Content | Background |
|------|---------|------------|
| 0–1 s | Opens on 🦷 + 🪥 with "GUESS THE WORD!" | blue |
| 1–8 s / 8–10 s | EASY: guess / reveal **TOOTHBRUSH** | blue |
| 10–17 s / 17–19 s | MEDIUM: ⭐ + 🐟, then **STARFISH** | purple |
| 19–26 s / 26–28 s | HARD: 🧠 + ⛈️, then **BRAINSTORM** | orange |
| 28–30 s | "How many did you get?" with 0/3 · 1/3 · 2/3 · 3/3 | blue–purple |

**While guessing:** the screen shows two oversized emoji cards, blank letter tiles with a letter count, and a horizontal timer bar that drains over 7 s. The bar turns red for the last 2 s and shows the seconds left.

**At the reveal:** the cards slide together, the letters pop into the tiles with "CORRECT ANSWER!", and a chime plays. A quick 0.2 s push transition moves to the next round. Everything appears as text, so the game works with sound off.

## Re-render

```bash
pip install pillow numpy cairosvg
python3 render.py
```

The script needs ffmpeg with libx264. It uses only bundled emoji and fonts, so the output looks the same locally and in GitHub Actions. The `.github/workflows/render-shorts.yml` workflow renders the video and uploads it as an artifact.
