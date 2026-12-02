"""Legible at model size: shrink the finished picture to 768 px on its short side (a conservative size a
vision model may be given), cut out every printed text the answer depends on, straighten it with the known
camera homography, and have Tesseract read it. Every one must read back exactly, and be at least 9 px tall at that size (Tesseract can read text that
is too small for a person once it is enlarged, so size is checked on its own).

Texts the answer depends on: on each side of every pointer asked about, the visible printed numbers
within two steps (at least one per side must read back); the unit of the scale asked about; and on a
panel, every tag plate (tag and maximum). Straightening only undoes the camera geometry so Tesseract can
work; it does not sharpen, de-glare or denoise, so blur, glare and noise count against legibility.
"""
from __future__ import annotations

import re

import cv2
import numpy as np
import pytesseract
from PIL import Image

from gen.families.gauge import camera as C
from gen.families.gauge.render import text_box, text_size
from gen.families.gauge.templates import model_scale

from .fairness import readable_numbers

NUM_WL = "0123456789.-"
MIN_TEXT_PX = 9.0  # smallest text height, at model size, that counts as legible to a person
CROP_H = 64


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9.\-]", "", s.lower().replace("²", "2").replace("°", ""))


def _num(s: str):
    s = s.strip().replace("\u2212", "-").replace("—", "-").replace("–", "-").replace(" ", "")
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    return float(s)


def _crop(img: np.ndarray, H, item: dict) -> np.ndarray:
    box = text_box(item["text"], item["font"], item["h"], item["center"], pad=0.32)
    quad = C.project(H, box).astype(np.float32)
    w, h = text_size(item["text"], item["font"], item["h"])
    ow = int(round(CROP_H * (w + 0.64 * item["h"]) / (h + 0.64 * item["h"])))
    dst = np.array([[0, CROP_H - 1], [ow - 1, CROP_H - 1], [ow - 1, 0], [0, 0]], dtype=np.float32)
    M = cv2.getPerspectiveTransform(quad - 0.5, dst)
    out = cv2.warpPerspective(img, M, (ow, CROP_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return out


def text_px(H, item: dict) -> float:
    """Height in pixels of a text as drawn: the distance between the midpoints of its box's bottom and top."""
    b = C.project(H, text_box(item["text"], item["font"], item["h"], item["center"]))
    return float(np.linalg.norm((b[2] + b[3]) / 2 - (b[0] + b[1]) / 2))


def _variants(crop: np.ndarray):
    g = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    g = cv2.copyMakeBorder(g, 16, 16, 16, 16, cv2.BORDER_REPLICATE)
    yield g
    _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield b


def read_text(crop: np.ndarray, numeric: bool):
    """Tesseract readings of a crop, tried in turn (grey and Otsu-binarised, line and word modes)."""
    for v in _variants(crop):
        for psm in (7, 8):
            cfg = f"--psm {psm} -c tessedit_char_whitelist={NUM_WL}" if numeric else f"--psm {psm}"
            yield pytesseract.image_to_string(Image.fromarray(v), config=cfg).strip()


def _reads(crop: np.ndarray, item: dict) -> tuple[bool, list[str]]:
    seen = []
    numeric = item["kind"] == "number"
    for t in read_text(crop, numeric):
        seen.append(t)
        if numeric:
            v = _num(t)
            if v is not None and abs(v - item["value"]) < 1e-9:
                return True, seen
        else:
            got, want = _norm(t), _norm(item["text"])
            if item["kind"] == "unit":
                core = re.sub(r"[^a-z]", "", want.replace("kgcm2", "kgcm"))
                if core and core in re.sub(r"[^a-z]", "", got):
                    return True, seen
            elif item["kind"] == "max":
                mw = re.match(r"max(-?[\d.]+)([a-z]+)", want.replace("kgcm2", "kgcm"))
                mg = re.match(r"max(-?[\d.]+?)([a-z]+)", got.replace("kgcm2", "kgcm"))
                if mw and mg and mg.group(1) == mw.group(1) and mg.group(2).startswith(mw.group(2)):
                    return True, seen
            elif got == want:
                return True, seen
    return False, seen


def required_texts(data: dict) -> list[dict]:
    sc = data["scene"]
    items = []
    for q in data["asked"]:
        g = sc["gauges"][q["gauge"]]
        ring = g["rings"][q["ring"]]
        nd = next(n for n in g["needles"] if n["kind"] == q["needle"])
        val = ring["a"] * nd["value"] + ring["b"]
        below, above = readable_numbers(g, ring, val)
        for side, labs in (("low", below), ("high", above)):
            for lab in labs:
                items.append({"kind": "number", "text": lab["text"], "value": lab["value"], "font": lab["font"],
                              "h": lab["h"], "center": lab["center"], "group": f"{g['id']}:{q['needle']}:{side}"})
        if data["template"] != "safety_panel":
            for t in g.get("texts", []):
                if t.get("role") == "unit" and t.get("ring") == q["ring"]:
                    items.append({"kind": "unit", "text": t["text"], "font": t["font"], "h": t["h"],
                                  "center": t["center"], "group": f"{g['id']}:unit"})
    for p in sc.get("plates", []):
        if p.get("protect"):
            for k, ln in enumerate(p["lines"]):
                items.append({"kind": "tag" if k == 0 else "max", "text": ln["text"], "font": ln["font"],
                              "h": ln["h"], "center": ln["center"], "group": f"plate:{ln['text']}"})
    return items


def check_legibility(data: dict, rgb: np.ndarray) -> dict:
    sc = data["scene"]
    s = model_scale(sc["canvas"])
    h, w = rgb.shape[:2]
    small = np.asarray(Image.fromarray(rgb).resize((round(w * s), round(h * s)), Image.BICUBIC))
    Hs = (np.diag([s, s, 1.0]) @ np.asarray(sc["H"]).reshape(3, 3)).ravel()
    groups: dict[str, list] = {}
    detail = []
    for it in required_texts(data):
        px = text_px(Hs, it)
        ok, seen = _reads(_crop(small, Hs, it), it) if px >= MIN_TEXT_PX else (False, ["(too small)"])
        groups.setdefault(it["group"], []).append(ok)
        detail.append({"text": it["text"], "group": it["group"], "read": ok, "height_px": round(px, 1),
                       "tesseract": seen[-1] if seen else ""})
    probs = []
    for gname, oks in groups.items():
        if ":low" in gname or ":high" in gname:
            if not any(oks):
                probs.append(f"no printed number on the {gname.split(':')[-1]} side of {gname.rsplit(':', 1)[0]} "
                             "reads back at model size")
        elif not all(oks):
            probs.append(f"{gname} does not read back at model size")
    return {"pass": not probs, "problems": probs, "model_scale": round(s, 4), "texts": detail}
