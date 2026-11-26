# Guess the Zoom — Short 01: "Can You Guess 3 App Logos in 15 Seconds?"

Output: `guess-the-zoom-app-logos-01.mp4`. The file is 1080×1920, 30 fps, H.264 (High) with AAC 48 kHz stereo, and runs exactly 15.0 s.

| Time | Content |
|------|---------|
| 0–4 s | Snapchat: 4× crop of the ghost outline, 3-2-1 countdown, zoom-out reveal at 3 s |
| 4–8 s | Discord: 4× crop of one eye and the controller edge, countdown, reveal at 7 s |
| 8–12 s | Spotify: 10× crop of one curved line, countdown, reveal at 11 s |
| 12–15 s | Recap of all three answers and "Did you get 3/3?" |

Sound: a soft tick on every countdown second and a pop on each reveal, plus a chime on the recap. All information is on screen, so the quiz works with sound off. Text and the timer stay between y≈280 and y≈1460 and are horizontally centred, which keeps them clear of the Shorts UI.

## Re-render

```bash
pip install pillow numpy cairosvg
python3 render.py
```

Requires ffmpeg with libx264 and aac. Adjust each round's `clue=(cx, cy, width)` in `render.py` to change the crops; units are the logo's 24-unit SVG grid.
