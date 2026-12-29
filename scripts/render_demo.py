"""Render docs/demo.gif from the recorded transcript docs/demo_session.txt.

The transcript is the captured stdout of real `nba-scout chat` runs (Gemini free tier).
This script only replays it as an animated terminal: the typing of each command and the
pause before each answer are simulated, the text of the answers is not edited.

    python scripts/render_demo.py            # needs Pillow (pip install pillow)
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "demo_session.txt"
OUT = ROOT / "docs" / "demo.gif"

COLS, ROWS, FONT_SIZE = 96, 26, 15
BG, FG, DIM, PROMPT = (22, 24, 29), (220, 223, 228), (130, 137, 150), (122, 200, 140)
FONT_CANDIDATES = [
    "C:/Windows/Fonts/consola.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "DejaVuSansMono.ttf",
]


def load_font() -> ImageFont.FreeTypeFont:
    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, FONT_SIZE)
        except OSError:
            continue
    raise SystemExit("no monospace TTF font found; edit FONT_CANDIDATES")


def parse(text: str) -> list[tuple[str, list[str]]]:
    """Split the transcript into (command, output lines) blocks."""
    blocks: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("$ "):
            blocks.append((line, []))
        elif blocks:
            blocks[-1][1].append(line)
    return [(cmd, [ln for ln in out]) for cmd, out in blocks]


def wrap(line: str) -> list[str]:
    return textwrap.wrap(line, COLS, subsequent_indent="  ") or [""]


def main() -> None:
    font = load_font()
    char_w = int(font.getlength("M"))
    line_h = FONT_SIZE + 5
    width, height = COLS * char_w + 32, ROWS * line_h + 24

    def frame(lines: list[tuple[str, tuple[int, int, int]]]) -> Image.Image:
        img = Image.new("RGB", (width, height), BG)
        draw = ImageDraw.Draw(img)
        for i, (line, colour) in enumerate(lines[-ROWS:]):
            draw.text((16, 12 + i * line_h), line, font=font, fill=colour)
        return img

    frames: list[Image.Image] = []
    durations: list[int] = []
    screen: list[tuple[str, tuple[int, int, int]]] = []

    def add(extra: list[tuple[str, tuple[int, int, int]]], ms: int) -> None:
        frames.append(frame(screen + extra))
        durations.append(ms)

    for command, output in parse(SRC.read_text(encoding="utf-8")):
        wrapped_cmd = wrap(command)
        for step in range(0, len(command) + 1, 4):
            shown = wrap(command[:step] + "_")
            add([(ln, PROMPT) for ln in shown], 40)
        screen.extend((ln, PROMPT) for ln in wrapped_cmd)
        add([("thinking...", DIM)], 1800)
        for line in output:
            for part in wrap(line):
                screen.append((part, FG))
        add([], 4500)
        screen.append(("", FG))

    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    print(f"wrote {OUT.relative_to(ROOT)} ({len(frames)} frames, {OUT.stat().st_size // 1024} KiB)")


if __name__ == "__main__":
    main()
