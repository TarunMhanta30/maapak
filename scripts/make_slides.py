"""Make slides/JAAL_slides.pptx: 5 slides in the organisers' template order, numbers read from results.

    python scripts/make_slides.py
Run it again after the evaluation so slide 4 carries the real scores.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

INK = RGBColor(0x16, 0x18, 0x1B)
MUTED = RGBColor(0x5B, 0x63, 0x6D)
ACCENT = RGBColor(0xC2, 0x1E, 0x9C)
BAR = RGBColor(0x10, 0x18, 0x2E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def _text(slide, x, y, w, h, text, size=16, bold=False, color=INK, font="Calibri"):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    paras = text if isinstance(text, list) else [text]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.text = p
        para.space_after = Pt(6)
        for r in para.runs:
            r.font.size = Pt(size)
            r.font.bold = bold
            r.font.color.rgb = color
            r.font.name = font
    return tb


def _header(slide, n, secs, title):
    bar = slide.shapes.add_shape(1, 0, 0, Inches(13.333), Inches(0.9))
    bar.fill.solid()
    bar.fill.fore_color.rgb = BAR
    bar.line.fill.background()
    _text(slide, 0.4, 0.18, 9, 0.6, title, 26, True, WHITE)
    _text(slide, 9.6, 0.28, 3.4, 0.5, f"Slide {n} of 5 · {secs}", 12, False, RGBColor(0xC7, 0xD0, 0xE4))


def _load():
    tasks = [json.loads(x) for x in (ROOT / "tasks/final/tasks.jsonl").read_text().splitlines() if x.strip()]
    res = ROOT / "results/final/summary.json"
    s = json.loads(res.read_text()) if res.exists() else None
    pool = ROOT / "results/pilot0/summary.json"
    p0 = json.loads(pool.read_text()) if pool.exists() else None
    return tasks, s, p0


def main():
    tasks, s, p0 = _load()
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    ex = next((t for t in tasks if t["template"] == "trace_vlan" and t["style"] == "doc"), tasks[0])
    img = ROOT / "tasks/final" / ex["image"]
    sol = ROOT / "tasks/final/solutions" / f"{ex['task_id']}.png"

    # 1 · project
    sl = prs.slides.add_slide(blank)
    _header(sl, 1, "30 seconds", "JAAL: can a frontier model follow one cable?")
    _text(sl, 0.5, 1.15, 6.3, 0.5, "Team Anonymous hackers · Tarun Mhanta (lead), Atharv Nimbargi, Shivprasad Dornal · Visual Task Factory", 14, False, MUTED)
    _text(sl, 0.5, 1.75, 6.3, 3.6, [
        "Our pipeline generates network-rack images with patch cords to test whether a model can follow one cord "
        "through crossings to the port it ends in, then use that answer.",
        "Where it matters: remote hands unplugging the wrong cord takes a service down; an audit that misses one "
        "OT-to-IT cord reports a plant network as segmented when it is not (IEC 62443, PCI DSS req. 1).",
        "A confident wrong answer is worse than no answer: it gets acted on."], 17)
    sl.shapes.add_picture(str(img), Inches(7.0), Inches(1.2), width=Inches(5.9))
    _text(sl, 7.0, 5.55, 5.9, 1.4, f"“{ex['question'][:180]}…”  Reference: {ex['answer']}", 11, False, MUTED)

    # 2 · how a task is generated
    sl = prs.slides.add_slide(blank)
    _header(sl, 2, "30 seconds", "How we generate a task")
    cols = [("STARTING INPUT", ["A seed → structured scene data: devices at 19-inch proportions, ports, and which "
                                 "ports are cabled. Data JSON is written first; the PNG is drawn from that file."]),
            ("WHAT OUR CODE DOES", ["1 · Routes each cord as a Bézier path, accepted only if fair: crossings ≥ 30° "
                                     "and straight, no merges, plugs and labels visible.",
                                     "2 · Computes the reference answer and the wrong answers each failure mode "
                                     "would give (wrong turn at crossing k, same colour, straight across).",
                                     "3 · Runs 10 checks; a pixel-only solver must recover the answer from the PNG."]),
            ("WHAT CHANGES BETWEEN TASKS", ["The reasoning: follow one cord · follow + read the port map · follow "
                                             "all cords and count · search for an OT→IT breach · find the server a "
                                             "switch failure isolates. Plus difficulty knobs: cords, colours, "
                                             "same-colour crossings, slack."])]
    for i, (h, body) in enumerate(cols):
        _text(sl, 0.5 + i * 4.2, 1.25, 3.9, 0.4, h, 13, True, ACCENT)
        _text(sl, 0.5 + i * 4.2, 1.75, 3.9, 5.2, body, 15)

    # 3 · live demo
    sl = prs.slides.add_slide(blank)
    _header(sl, 3, "2½ minutes", "Live demo")
    _text(sl, 0.5, 1.3, 12.3, 2.0, [
        "A judge picks the seed:",
        'docker run --rm -e OPENROUTER_API_KEY -v "$PWD/out:/app/out" jaal fresh --seed <your number>',
        "→ new scene, question, reference answer, all 10 checks, both models answer, scored.",
        "Then: site/index.html · try to beat the AI on a reported task, reveal the traced cord."], 18,
          False, INK, "Consolas")
    sl.shapes.add_picture(str(sol), Inches(4.2), Inches(3.55), width=Inches(4.9))

    # 4 · results
    sl = prs.slides.add_slide(blank)
    _header(sl, 4, "1 minute", "What the runs showed")
    if p0:
        valid = f"{p0['accepted']} of {p0['generated']} generated pool tasks were valid (all 10 checks)."
    else:
        valid = "[run: python -m factory audit --tasks tasks/pool --out results/pilot0]"
    if s:
        ms = list(s["per_model"].items())
        scores = " and ".join(f"{m.split('/')[-1]} answered {v['correct']}/{v['n']}" for m, v in ms)
        modes = {}
        for m, d in s["failure_modes"].items():
            for k, v in d.items():
                modes[k] = modes.get(k, 0) + v
        top = max(modes, key=modes.get) if modes else None
        res_line = f"On the 10 hand-checked tasks, {scores} correctly."
        mode_line = (f"Most common failure: {top.replace('_', ' ')} ({modes[top]} wrong answers)." if top else "")
    else:
        res_line = "On the 10 hand-checked tasks, [model A] answered [__/10] and [model B] [__/10] correctly."
        mode_line = "[run the evaluation, then python scripts/make_slides.py]"
    _text(sl, 0.5, 1.3, 6.6, 5.6, [valid, "We submitted 10 hand-checked tasks.", res_line, mode_line,
                                   "Change after a pilot: cords must run straight through every crossing; the pixel "
                                   "solver stopped taking wrong turns and now abstains instead (task rejected)."], 17)
    sl.shapes.add_picture(str(img), Inches(7.3), Inches(1.3), width=Inches(5.6))

    # 5 · learned
    sl = prs.slides.add_slide(blank)
    _header(sl, 5, "30 seconds", "What we learned")
    for i, (h, body) in enumerate([
            ("FINDING", "A 200-line deterministic tracer recovers every reported answer from pixels alone. "
                        "If frontier models miss them, the failure is in following the cord, not in what the image shows."),
            ("LIMITATION", "Clean 2-D renders with enforced fair crossings, not photos: real racks add depth, glare "
                           "and blur. 10 tasks × 1 reply gives wide intervals."),
            ("NEXT TEST", "Ask the model to list every crossing it passes (transcribe-then-answer) to separate "
                          "misreading from mis-tracing; add a second family (CCTV coverage on floor plans).")]):
        _text(sl, 0.5 + i * 4.2, 1.3, 3.9, 0.4, h, 13, True, ACCENT)
        _text(sl, 0.5 + i * 4.2, 1.8, 3.9, 5.0, body, 16)

    out = ROOT / "slides" / "JAAL_slides.pptx"
    out.parent.mkdir(exist_ok=True)
    prs.save(out)
    print(f"wrote {out.relative_to(ROOT)} (5 slides, {'with' if s else 'without'} model results)")


if __name__ == "__main__":
    main()
