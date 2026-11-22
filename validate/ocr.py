"""Legibility at the size a model actually sees, checked with Tesseract OCR.

Providers shrink large images before a model sees them (one common rule: the short side becomes 768 px,
i.e. 2/3 of our 1152 px). We shrink the PNG the same way, crop every label the question depends on and
read it with Tesseract. A label that OCR cannot read at that size is not reliably legible, and the task is
rejected: difficulty must come from tracing, never from unreadable print.
"""
from __future__ import annotations

import re

import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps

from gen.families.rack.render import card_layout

MODEL_SCALE = 768 / 1152
DIGITS = "0123456789"


def _glyphs(img: Image.Image, box, scale: float, pad: int = 2, up: int = 6) -> Image.Image:
    """Crop a label, enlarge it, binarise it (dark text on white) and drop anything touching the crop's
    top or bottom edge (slivers of port frames or cords next to the label), leaving only the glyphs."""
    x0, y0, x1, y1 = (v * scale for v in box)
    crop = img.crop((int(x0 - pad - 2), int(y0 - pad), int(x1 + pad + 3), int(y1 + pad + 1)))
    crop = crop.resize((crop.width * up, crop.height * up), Image.LANCZOS).convert("L")
    arr = np.asarray(crop)
    if np.median(arr) < 128:                   # light text on a dark faceplate
        arr = 255 - arr
    thr = _otsu(arr)
    ink = (arr <= thr).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    h, w = ink.shape
    keep = np.zeros_like(ink)
    for i in range(1, n):
        x, y, ww, hh, area = stats[i]
        if y == 0 or y + hh >= h or area < 2 * up:   # frame slivers enter from above or below
            continue
        keep[lab == i] = 1
    bw = Image.fromarray(((1 - keep) * 255).astype(np.uint8))
    return ImageOps.expand(bw, border=24, fill=255)


def _read(img: Image.Image, box, whitelist: str, psm: int = 8, scale: float = 1.0, pad: int = 2) -> list:
    """Tesseract on the cleaned glyphs, in its single-word, single-line, raw-line and (for one glyph)
    single-character modes, at two enlargements. Returns every non-empty reading: a label counts as
    legible when a standard OCR setting reads it exactly."""
    seen = []
    modes = [psm, 7, 13] + ([10] if len(whitelist) <= 11 else [])
    for up in (6, 4):
        bw = _glyphs(img, box, scale, pad, up)
        for mode in dict.fromkeys(modes):
            cfg = f"--psm {mode} --oem 1 -c tessedit_char_whitelist={whitelist}"
            txt = pytesseract.image_to_string(bw, config=cfg).strip()
            if txt:
                seen.append(txt)
    return seen


def _otsu(a: np.ndarray) -> int:
    hist = np.bincount(a.ravel(), minlength=256).astype(float)
    total = a.size
    sum_all = (np.arange(256) * hist).sum()
    w_b = sum_b = 0.0
    best, thr = -1.0, 127
    for t in range(256):
        w_b += hist[t]
        if w_b == 0 or w_b == total:
            continue
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / (total - w_b)
        between = w_b * (total - w_b) * (m_b - m_f) ** 2
        if between > best:
            best, thr = between, t
    return thr


def _text_box(x, y, text, px, ha="left"):
    w = 0.62 * px * len(text) + 2
    x0 = x if ha == "left" else x - w / 2
    return (x0, y - px * 0.62, x0 + w, y + px * 0.62)


def labels_to_read(data: dict) -> list[dict]:
    """The printed text the question depends on: (box, expected text, whitelist, critical?)."""
    t, q, scene = data["template"], data["question"], data["scene"]
    ports = {f"{p['device']}:{p['name']}": p for d in scene["devices"] for p in d["ports"]}
    items = []

    def port(key, critical):
        p = ports[key]
        items.append({"what": f"port label {key}", "box": p["label_box"], "expect": p["name"],
                      "whitelist": DIGITS if p["name"].isdigit() else "eth0123456789", "critical": critical})

    traps = [tr for tr in data["traps"] if "answer" in tr]
    if t in ("trace_port", "trace_vlan"):
        port(q["start"], True)
        port(q["end"], True)
        end_dev = q["end"].split(":")[0]
        for tr in traps:
            num = tr.get("port", tr["answer"]) if t == "trace_vlan" else tr["answer"]
            key = f"{end_dev}:{num}"
            if key in ports and key != q["end"]:
                port(key, False)
    if t in ("trace_vlan", "count_vlan"):
        lay = card_layout(scene["card"])
        for row in lay["rows"]:
            x, v = row["vlan"]
            items.append({"what": f"port map VLAN {v}", "box": _text_box(x, row["y"], v, 14), "expect": v,
                          "whitelist": DIGITS, "critical": True})
            x, rng_ = row["ports"]
            lo, hi = rng_.split("–")
            items.append({"what": f"port map range {rng_}", "box": _text_box(x, row["y"], rng_, 14),
                          "expect": f"{lo}-{hi}", "whitelist": DIGITS + "-", "critical": False, "psm": 7})
    if t == "count_vlan":
        panel = q["params"]["panel"]
        for c in scene["cables"]:
            for key in (c["a"], c["b"]):
                if key.startswith("SW-ACC-01:"):
                    other = c["b"] if key == c["a"] else c["a"]
                    if other.startswith(panel + ":"):
                        port(key, True)
    if t == "ot_breach":
        for c in scene["cables"]:
            for key in (c["a"], c["b"]):
                if key.startswith("SW-OT-01:"):
                    port(key, key.split(":")[1] == str(q["answer"]))
        for d in scene["devices"]:
            if d.get("zone") and d["meta"].get("zone_box"):
                items.append({"what": f"zone tag {d['id']}", "box": d["meta"]["zone_box"], "expect": d["zone"],
                              "whitelist": "OTI", "critical": False, "psm": 7, "tag_colour": True})
    if t == "spof":
        for d in scene["devices"]:
            if d["kind"] == "server":
                items.append({"what": f"server label {d['id']}", "box": d["meta"]["name_box"], "expect": d["name"],
                              "whitelist": "abcdefghijklmnopqrstuvwxyz0123456789-", "critical": d["id"] == q["answer"],
                              "psm": 7, "pad": -2})
    return items


def check_legibility(data: dict, rgb: np.ndarray) -> dict:
    full = Image.fromarray(rgb[..., :3])
    small = full.resize((round(full.width * MODEL_SCALE), round(full.height * MODEL_SCALE)), Image.LANCZOS)
    rows, problems = [], []
    arr_small = np.asarray(small).astype(float)
    for it in labels_to_read(data):
        if it.get("tag_colour"):
            x0, y0, x1, y1 = (int(round(v * MODEL_SCALE)) for v in it["box"])
            med = np.median(arr_small[y0 + 2:y1 - 1, x0 + 2:x1 - 1].reshape(-1, 3), axis=0)
            colour = "OT" if med[0] > med[2] + 60 else ("IT" if med[2] > med[0] + 60 else "?")
            ok_c = colour == it["expect"]
            rows.append({"what": it["what"] + " colour", "expect": it["expect"], "read": colour, "ok": ok_c,
                         "critical": True})
            if not ok_c:
                problems.append(f"{it['what']}: tag colour reads as {colour}, expected {it['expect']}")
        readings = _read(small, it["box"], it["whitelist"], it.get("psm", 8), MODEL_SCALE, it.get("pad", 2))
        norms = [re.sub(r"\s+", "", g) for g in readings]
        ok = it["expect"] in norms
        got = readings[norms.index(it["expect"])] if ok else (readings[0] if readings else "")
        rows.append({"what": it["what"], "expect": it["expect"], "read": got, "ok": ok, "critical": it["critical"]})
        if not ok and it["critical"]:
            problems.append(f"{it['what']}: OCR read {got!r}, expected {it['expect']!r}")
    n = len(rows)
    share = sum(r["ok"] for r in rows) / n if n else 1.0
    if share < 0.85:
        problems.append(f"only {share:.0%} of the labels read correctly at model resolution")
    return {"pass": not problems, "problems": problems, "read_share": round(share, 3), "labels": rows,
            "scale": round(MODEL_SCALE, 4)}
