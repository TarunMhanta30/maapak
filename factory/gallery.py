"""A contact sheet of a task folder: every image with its question type, level, style and answer, so a
person can look over a whole set at once."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .build import load_tasks

CELL = 380
CAPTION = 58


def _answer(t: dict) -> str:
    if t["answer_type"] == "number":
        unit = (t.get("unit") or "").replace("²", "2")  # the caption font has no superscript 2
        return f"{t['answer']:g} {unit} (±{t['tolerance_abs']:g})".strip()
    return str(t["answer"])


def gallery(folder: Path, out: Path, cols: int = 4, limit: int = 40) -> Path:
    tasks = load_tasks(folder)[:limit]
    rows = (len(tasks) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * CELL, rows * (CELL + CAPTION)), "#f2f3f5")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=15)
    bold = ImageFont.load_default(size=17)
    for i, t in enumerate(tasks):
        im = Image.open(folder / t["image"]).convert("RGB")
        im.thumbnail((CELL - 12, CELL - 12))
        x, y = (i % cols) * CELL, (i // cols) * (CELL + CAPTION)
        sheet.paste(im, (x + (CELL - im.width) // 2, y + 6 + (CELL - 12 - im.height) // 2))
        draw.text((x + 10, y + CELL), f"{i + 1}. {t['question_type']}  ·  L{t['difficulty']}  ·  {t['style']}",
                  fill="#1d2533", font=font)
        draw.text((x + 10, y + CELL + 22), f"answer: {_answer(t)}", fill="#b3261e", font=bold)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
