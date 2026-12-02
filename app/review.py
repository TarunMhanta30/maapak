"""Review material for the hand check: for every reported task, zoomed views of what decides the answer and a
plain explanation of how the reference answer is read off the image. A person compares and clicks a verdict;
the verdicts go to <tasks>/hand_check.json."""
from __future__ import annotations

import datetime as dt
import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image

from gen.families.gauge.camera import project
from gen.families.gauge.dial import bracket_labels

METHOD = ("compared the reference answer with the image and with zoomed views of the needle tip, the printed "
          "numbers on either side of it and, on panels, each boiler's plate")


def fmt(v) -> str:
    if isinstance(v, str):
        return v
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _tip(g: dict, kind: str, r: float = 0.84) -> np.ndarray:
    nd = next(n for n in g["needles"] if n["kind"] == kind)
    a = math.radians(nd["angle"])
    return np.asarray(g["center"]) + r * g["R"] * np.array([math.cos(a), math.sin(a)])


def _crop(img: Image.Image, pix: np.ndarray, pad: float, min_side: int, out_w: int) -> Image.Image:
    x0, y0 = pix.min(axis=0) - pad
    x1, y1 = pix.max(axis=0) + pad
    cx, cy, w, h = (x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, min_side), max(y1 - y0, min_side)
    box = [int(max(0, cx - w / 2)), int(max(0, cy - h / 2)), int(min(img.width, cx + w / 2)),
           int(min(img.height, cy + h / 2))]
    c = img.crop(box)
    k = out_w / c.width
    return c.resize((out_w, max(1, round(c.height * k))), Image.LANCZOS)


def _plate_max(plate: dict) -> tuple[str, float | None, str]:
    tag = plate["lines"][0]["text"]
    m = re.search(r"MAX\s*([−\-]?[\d.]+)\s*(.*)", plate["lines"][1]["text"]) if len(plate["lines"]) > 1 else None
    return tag, (float(m.group(1).replace("−", "-")) if m else None), (m.group(2).strip() if m else "")


def _reading_lines(g: dict, ring: dict, value: float) -> list[str]:
    br = bracket_labels(ring, value)
    lo = [l for l in br if l["value"] <= value]
    hi = [l for l in br if l["value"] > value]
    unit, minor = ring["unit"], ring["minor"]
    lines = []
    if lo and hi:
        k = (value - lo[0]["value"]) / minor
        lines.append(f"The needle tip is between the printed {lo[0]['text']} and {hi[0]['text']}. One small division "
                     f"is {fmt(minor)} {unit}, and the tip is {fmt(k)} small divisions past {lo[0]['text']}: "
                     f"{lo[0]['text']} + {fmt(k)} × {fmt(minor)} = {fmt(value)} {unit}.")
    elif lo:
        k = (value - lo[0]["value"]) / minor
        lines.append(f"The needle tip is {fmt(k)} small divisions ({fmt(minor)} {unit} each) past the printed "
                     f"{lo[0]['text']}: {fmt(value)} {unit}.")
    return lines


def explain(data: dict, answer=None) -> list[str]:
    sc, t = data["scene"], data["template"]
    asked = data["asked"]
    g = sc["gauges"][asked[0]["gauge"]]
    ring = g["rings"][asked[0]["ring"]]
    nd = next(n for n in g["needles"] if n["kind"] == asked[0]["needle"])
    v = ring["a"] * nd["value"] + ring["b"]
    if t == "safety_panel":
        out = ["Each boiler's plate gives its maximum. Read each needle on its own scale and compare:"]
        for i, (gg, plate) in enumerate(zip(sc["gauges"], sc["plates"])):
            tag, mx, unit = _plate_max(plate)
            r0 = gg["rings"][0]
            val = r0["a"] * gg["needles"][0]["value"] + r0["b"]
            d = (val - mx) / r0["minor"] if mx is not None else 0
            state = (f"**over** its maximum by {fmt(abs(d))} small divisions" if d > 0 else
                     f"under its maximum by {fmt(abs(d))} small divisions")
            out.append(f"{tag}: maximum {fmt(mx)} {unit}, the needle reads {fmt(val)} {unit} ({fmt(r0['minor'])} per "
                       f"small division): {state}.")
        if answer is not None:
            out.append(f"So the boiler over its maximum is {answer}.")
        return out
    out = []
    if t == "dual_scale":
        other = next(r for j, r in enumerate(g["rings"]) if j != asked[0]["ring"])
        ov = other["a"] * nd["value"] + other["b"]
        out.append(f"Two scales are printed: {ring['unit']} on the {ring['role']} ring and {other['unit']} on the "
                   f"{other['role']} ring. The question asks for {ring['unit']}.")
        out += _reading_lines(g, ring, v)
        out.append(f"(On the {other['unit']} ring the same needle reads about {fmt(round(ov, 1))}: that is the "
                   f"other-scale trap.)")
        return out
    if t == "peak_hold":
        pk = next((n for n in g["needles"] if n["kind"] == "peak"), None)
        if pk is not None:
            pv = ring["a"] * pk["value"] + ring["b"]
            out.append(f"Two pointers: the black needle shows the current value; the red drag pointer stays at the "
                       f"highest value reached ({fmt(pv)} {ring['unit']}). The question asks for the "
                       f"{'current value (black needle)' if asked[0]['needle'] == 'main' else 'highest value (red pointer)'}.")
        out += _reading_lines(g, ring, v)
        return out
    if t == "offset_scale":
        labs = sorted(ring["labels"], key=lambda l: l["value"])
        out.append(f"The scale starts at {labs[0]['text']} {ring['unit']}, not at 0.")
        out += _reading_lines(g, ring, v)
        return out
    return _reading_lines(g, ring, v)


def crops(data: dict, image: Path, out_dir: Path, stem: str) -> list[dict]:
    """Zoomed views as JPEG files; returns [{"file", "caption"}]."""
    sc = data["scene"]
    img = Image.open(image).convert("RGB")
    out_dir.mkdir(parents=True, exist_ok=True)
    views = []
    if data["template"] == "safety_panel":
        for i, (g, plate) in enumerate(zip(sc["gauges"], sc["plates"])):
            c, R = np.asarray(g["center"]), g["R"]
            ring = [c + 1.12 * R * np.array([math.cos(a), math.sin(a)]) for a in np.linspace(0, 2 * math.pi, 36)]
            px, py, w, h = plate["center"][0], plate["center"][1], plate["w"] / 2, plate["h"] / 2
            pts = np.vstack(ring + [[px - w, py - h], [px + w, py - h], [px + w, py + h], [px - w, py + h]])
            views.append((_crop(img, project(sc["H"], pts), 6, 120, 420), f"{_plate_max(plate)[0]}: gauge and plate"))
    else:
        q = data["asked"][0]
        g = sc["gauges"][q["gauge"]]
        ring = g["rings"][q["ring"]]
        nd = next(n for n in g["needles"] if n["kind"] == q["needle"])
        v = ring["a"] * nd["value"] + ring["b"]
        pts = [_tip(g, q["needle"], 0.6), _tip(g, q["needle"], 0.97)] + [l["center"] for l in bracket_labels(ring, v)]
        views.append((_crop(img, project(sc["H"], np.asarray(pts)), 40, 240, 560),
                      "needle tip and the printed numbers on either side"))
        c, R = np.asarray(g["center"]), g["R"]
        whole = [c + 1.1 * R * np.array([math.cos(a), math.sin(a)]) for a in np.linspace(0, 2 * math.pi, 36)]
        views.append((_crop(img, project(sc["H"], np.asarray(whole)), 4, 200, 560), "the whole dial"))
    out = []
    for k, (im, cap) in enumerate(views):
        f = out_dir / f"{stem}_{k}.jpg"
        im.save(f, quality=88)
        out.append({"file": f, "caption": cap})
    return out


def items(root: Path, folder: str = "tasks/final", out: str = "out/review") -> list[dict]:
    from factory.build import load_tasks
    base = root / folder
    res = []
    for t in load_tasks(base):
        data = json.loads((base / t["data"]).read_text(encoding="utf-8"))
        views = crops(data, base / t["image"], root / out, t["task_id"])
        ref = fmt(t["answer"]) + (f" ± {fmt(t['tolerance_abs'])} {t.get('unit', '')}" if t.get("tolerance_abs") else "")
        res.append({"task_id": t["task_id"], "question": t["question"], "type": t["question_type"],
                    "level": t["difficulty"], "image": f"{folder}/{t['image']}", "reference": ref,
                    "views": [{"file": v["file"].relative_to(root).as_posix(), "caption": v["caption"]} for v in views],
                    "explain": explain(data, t["answer"])})
    return res


def load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [e for e in json.loads(path.read_text(encoding="utf-8")) if e.get("verdict")]


def save(path: Path, task_id: str, verdict: str, by: str, note: str = "") -> list[dict]:
    if verdict not in ("matches", "differs"):
        raise ValueError("verdict must be 'matches' or 'differs'")
    entries = {e["task_id"]: e for e in load(path)}
    entries[task_id] = {"task_id": task_id, "by": by.strip() or "unnamed", "verdict": verdict, "note": note.strip(),
                        "method": METHOD, "time_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")}
    path.write_text(json.dumps([entries[k] for k in sorted(entries)], indent=1, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return list(entries.values())
