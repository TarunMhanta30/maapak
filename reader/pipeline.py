"""MAAPAK reader: photo (+ question) -> reading, answer, safety verdict.

The reader sees only the pixels and the question, exactly like the models it is compared with. It never
guesses: when the scale or pointer cannot be read well enough to meet the question's tolerance, it says
CHECK MANUALLY (abstains) instead of giving a number.
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np
import pytesseract
from PIL import Image

from .dial_finder import find_faces
from .needle import find_pointer, ink_maps
from .rectify import R0, S, face_level, rectify, to_pixels, warp
from .scale_reader import major_band, ransac, read_words, snap_to_ticks, t_of

SECONDARY_UNITS = ("psi", "°F")
MIN_ANGLE_ERR = 0.15  # degrees: floor on pointer-angle uncertainty


def read_dial(rgb: np.ndarray, face: dict) -> dict:
    out = {"face": {k: face[k] for k in ("center", "axes", "angle")}, "ok": False}
    rec = rectify(rgb, face)
    if rec is None:
        out["reason"] = "could not find the hub or the gap in the tick marks"
        return out
    H = rec["H"]
    canon = warp(rgb, H)
    gray = cv2.cvtColor(canon, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lvl = face_level(gray)
    dark, red = ink_maps(canon, lvl)
    main = find_pointer(dark)
    peak = find_pointer(red)
    pointers = {k: p for k, p in (("main", main), ("peak", peak)) if p is not None}
    angs = [p["angle"] for p in pointers.values()]
    rings = []
    for color, weight, is_red in (("dark", dark, False), ("red", red, True)):
        words = read_words(canon, weight, angs, is_red)
        fit = ransac(words) if len(words) >= 3 else None
        if fit is None:
            if len(words) >= 2:
                rings.append({"color": color, "ok": False, "words": len(words)})
            continue
        band = major_band(words, weight, fit)
        snap_to_ticks(weight, fit, band)
        vals = sorted(w["value"] for w in fit["inliers"])
        steps = np.diff(vals)
        rings.append({"color": color, "ok": True, "m": fit["m"], "c": fit["c"], "resid_deg": fit["resid_deg"],
                      "n": len(fit["inliers"]), "snapped": fit["snapped"], "step": float(np.min(steps)),
                      "r": float(np.median([w["r"] for w in fit["inliers"]])),
                      "numbers": [{"value": w["value"], "theta": w.get("tick_theta") or w["theta"]}
                                  for w in fit["inliers"]],
                      "outliers": [w["value"] for w in fit["outliers"]]})
    out.update({"ok": True, "H": H, "hub": rec["hub"], "canon": canon, "pointers": pointers, "rings": rings,
                "face_level": lvl})
    return out


def value_on(ring: dict, pointer: dict) -> tuple[float, float]:
    """Reading of a pointer on a ring, and its one-sigma uncertainty in the ring's unit."""
    v = ring["m"] * t_of(pointer["angle"]) + ring["c"]
    sd = math.sqrt(ring["resid_deg"] ** 2 + pointer["spread_deg"] ** 2 + MIN_ANGLE_ERR ** 2)
    return v, ring["m"] * sd


def parse_question(q: str) -> dict:
    tol = unit = None
    m = re.search(r"±\s*(-?[\d.]+)\s*([^\s]+?)[\s.,]", q + " ")
    if m:
        tol, unit = float(m.group(1)), m.group(2)
    return {"tolerance": tol, "unit": unit, "panel": bool(re.search(r"which boiler", q, re.I)),
            "pointer": "peak" if re.search(r"what is the highest pressure", q, re.I) else "main"}


def pick_ring(dial: dict, unit: str | None) -> tuple[dict | None, str]:
    good = [r for r in dial["rings"] if r.get("ok")]
    if not good:
        return None, "no scale could be read"
    if len(good) == 1:
        unread = [r for r in dial["rings"] if not r.get("ok")]
        if unit in SECONDARY_UNITS and unread:
            return None, f"the {unit} scale could not be read"
        return good[0], ""
    good.sort(key=lambda r: r["m"])
    return (good[-1] if unit in SECONDARY_UNITS else good[0]), ""


def read_plate(rgb: np.ndarray, H: np.ndarray) -> dict:
    """The tag plate under a dial: same plane, so the dial's homography straightens it."""
    px = 130.0
    win = (-1.45, -2.7, 1.45, -1.2)  # dial units: x0, y0, x1, y1
    w, h = int((win[2] - win[0]) * px), int((win[3] - win[1]) * px)
    T = np.array([[px, 0, -win[0] * px], [0, -px, win[3] * px], [0, 0, 1.0]])
    crop = cv2.warpPerspective(rgb, T @ H, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    g = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    text, tag, mx = "", None, None
    for img in (g, cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]):
        text = pytesseract.image_to_string(Image.fromarray(img), config="--psm 6")
        tag = tag or re.search(r"\bB\s*[-—–]\s*(\d+)\b", text)
        mx = mx or re.search(r"MAX\s*([\d]+(?:[.,]\d+)?)", text, re.I)
        if tag and mx:
            break
    if mx and not tag:  # read the tag line on its own: the plate's bright box, top half
        _, b = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        cnts, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if cnts:
            x, y, w, h = cv2.boundingRect(max(cnts, key=cv2.contourArea))
            top = g[y:y + h // 2, x:x + w]
            for psm in (7, 8):
                t = pytesseract.image_to_string(Image.fromarray(top),
                                                config=f"--psm {psm} -c tessedit_char_whitelist=B-0123456789")
                tag = re.search(r"B\s*-?\s*(\d+)", t)
                if tag:
                    text = t.strip() + "\n" + text
                    break
    if tag and mx:
        return {"tag": f"B-{tag.group(1)}", "max": float(mx.group(1).replace(",", ".")), "text": text.strip(),
                "crop": crop}
    return {"tag": None, "max": None, "text": text.strip(), "crop": crop}


def answer(rgb: np.ndarray, question: str) -> dict:
    """Answer a task question from the image alone. status: ANSWERED or CHECK MANUALLY."""
    q = parse_question(question)
    faces = find_faces(rgb)
    if not faces:
        return {"status": "CHECK MANUALLY", "reason": "no dial found", "dials": []}
    if q["panel"]:
        faces.sort(key=lambda f: f["center"][0])
        dials, verdicts = [], []
        for f in faces:
            d = read_dial(rgb, f)
            dials.append(d)
            if not d["ok"] or "main" not in d["pointers"]:
                verdicts.append({"tag": None, "state": "unread", "reason": d.get("reason", "no needle")})
                continue
            ring, why = pick_ring(d, None)
            plate = read_plate(rgb, d["H"])
            d["plate"] = {k: plate[k] for k in ("tag", "max", "text")}
            if ring is None or plate["tag"] is None:
                verdicts.append({"tag": plate["tag"], "state": "unread", "reason": why or "plate unreadable"})
                continue
            v, sd = value_on(ring, d["pointers"]["main"])
            e = 2.5 * sd
            state = "over" if v - e > plate["max"] else ("under" if v + e < plate["max"] else "uncertain")
            verdicts.append({"tag": plate["tag"], "value": v, "err": e, "max": plate["max"], "state": state})
        over = [x for x in verdicts if x["state"] == "over"]
        unsure = [x for x in verdicts if x["state"] in ("uncertain", "unread")]
        res = {"dials": dials, "verdicts": verdicts}
        if len(over) == 1 and not unsure:
            res.update({"status": "ANSWERED", "answer": over[0]["tag"]})
        else:
            res.update({"status": "CHECK MANUALLY",
                        "reason": f"{len(over)} gauges clearly over, {len(unsure)} not certain"})
        return res
    faces = faces[:1]
    d = read_dial(rgb, faces[0])
    res = {"dials": [d]}
    if not d["ok"]:
        res.update({"status": "CHECK MANUALLY", "reason": d.get("reason", "dial not readable")})
        return res
    p = d["pointers"].get(q["pointer"])
    if p is None:
        res.update({"status": "CHECK MANUALLY", "reason": f"the {q['pointer']} pointer was not found"})
        return res
    ring, why = pick_ring(d, q["unit"])
    if ring is None:
        res.update({"status": "CHECK MANUALLY", "reason": why})
        return res
    v, sd = value_on(ring, p)
    res.update({"value": v, "sd": sd, "ring": ring["color"]})
    if q["tolerance"] is not None and 2.5 * sd > q["tolerance"]:
        res.update({"status": "CHECK MANUALLY",
                    "reason": f"reading {v:.3f} ± {2.5 * sd:.3f} is not precise enough for ±{q['tolerance']:g}"})
        return res
    res.update({"status": "ANSWERED", "answer": v})
    return res
