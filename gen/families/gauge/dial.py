"""Assemble scene parts: a dial with its rings, labels, needles and printed text; tag plates; the wall,
pipes and fittings behind; the camera; the camera effects. Everything here is plain data that goes into
the task's data JSON; render.py draws it.
"""
from __future__ import annotations

import math

import numpy as np

from gen.rng import StableRNG

from . import camera as C
from .render import glare_alpha, text_box, text_size
from .scale import angle_of, make_ring
from .styles import BACKGROUNDS, CASES

# tick and label layout per ring role, in dial radii
LAYOUT = {
    "single": {"r_out": 0.93, "len": {"major": 0.13, "half": 0.1, "minor": 0.066},
               "w": {"major": 0.021, "half": 0.014, "minor": 0.009}, "label_h": 0.115, "gap": 0.05},
    "outer": {"r_out": 0.95, "len": {"major": 0.11, "half": 0.085, "minor": 0.06},
              "w": {"major": 0.019, "half": 0.013, "minor": 0.009}, "label_h": 0.092, "gap": 0.045},
    "inner": {"r_out": 0.585, "len": {"major": 0.085, "half": 0.065, "minor": 0.045},
              "w": {"major": 0.016, "half": 0.011, "minor": 0.008}, "label_h": 0.074, "gap": 0.04,
              "arc_w": 0.008},
    "panel": {"r_out": 0.93, "len": {"major": 0.14, "half": 0.1, "minor": 0.07},
              "w": {"major": 0.024, "half": 0.016, "minor": 0.011}, "label_h": 0.16, "gap": 0.05},
}
NEEDLE = {"single": (0.9, 0.2), "outer": (0.93, 0.2), "panel": (0.9, 0.2)}


class LayoutError(Exception):
    pass


def sweep_for(rng: StableRNG) -> dict:
    r = rng.random()
    if r < 0.7:
        return {"start_deg": 225.0, "sweep_deg": 270.0}
    if r < 0.9:
        return {"start_deg": 210.0, "sweep_deg": 240.0}
    return {"start_deg": 180.0, "sweep_deg": 180.0}


def place_labels(ring: dict, role: str, c, R: float, font: str) -> None:
    """Centre each label inside its ticks, keeping a fixed gap whatever the label's width."""
    lay = LAYOUT[role]
    h = lay["label_h"] * R
    r_edge = (lay["r_out"] - lay["len"]["major"] - lay["gap"]) * R
    for lab in ring["labels"]:
        w, hh = text_size(lab["text"], font, h)
        a = math.radians(lab["angle"])
        r = r_edge - (abs(math.cos(a)) * w / 2 + abs(math.sin(a)) * hh / 2)
        lab.update({"center": [c[0] + r * math.cos(a), c[1] + r * math.sin(a)], "h": h, "font": font})


def build_ring(unit, pmin, pmax, sweep, role, c, R, color, font, a=1.0, b=0.0, exact=True, fine=False) -> dict:
    ring = make_ring(unit, pmin, pmax, sweep, a=a, b=b, exact=exact, fine=fine)
    lay = LAYOUT[role]
    ring.update({"role": role, "color": color,
                 "tick_geom": {"r_out": lay["r_out"], "len": lay["len"], "w": lay["w"],
                               "arc_w": lay.get("arc_w", 0.0)}})
    place_labels(ring, role, c, R, font)
    return ring


def needle(kind, value, pmin, pmax, sweep, role, style, shape=None) -> dict:
    tip, tail = NEEDLE[role]
    ang = angle_of(sweep, pmin, pmax, value)
    if kind == "main":
        return {"kind": "main", "value": value, "angle": ang, "shape": shape or style["needle_shape"],
                "color": style["needle_color"], "tip": tip, "tail": tail}
    return {"kind": "peak", "value": value, "angle": ang, "shape": "peak", "color": style["ink2"],
            "tip": tip + 0.025, "tail": 0.1}


def zone(pmin, pmax, sweep, v0, v1, color, role) -> dict:
    r_out = LAYOUT[role]["r_out"]
    return {"from": v0, "to": v1, "a0": angle_of(sweep, pmin, pmax, v0), "a1": angle_of(sweep, pmin, pmax, v1),
            "r_in": r_out + 0.008, "r_out": r_out + 0.045, "color": color}


def fit_h(text: str, font: str, h: float, max_w: float) -> float:
    """Shrink a text's height until its width fits max_w."""
    w, _ = text_size(text, font, h)
    return h if w <= max_w else h * max_w / w


def text_item(text, font, h, center, color, role, ring=None) -> dict:
    t = {"text": text, "font": font, "h": h, "center": [float(center[0]), float(center[1])], "color": color,
         "role": role}
    if ring is not None:
        t["ring"] = ring
    return t


def gauge(gid, center, R, style, sweep, pmin, pmax, rings, needles, zones=(), texts=(), tag=None) -> dict:
    return {"id": gid, "tag": tag, "center": [float(center[0]), float(center[1])], "R": R, "style": style,
            "case": [[r, col] for r, col in CASES[style["case"]]], "sweep": sweep, "pmin": pmin, "pmax": pmax,
            "rings": rings, "needles": needles, "zones": list(zones), "texts": list(texts)}


def plate(center, lines, fill, edge="#4d5157", pad=0.16, min_w=0.0) -> dict:
    """lines: [(text, font, h, color)] stacked top to bottom."""
    widths = [text_size(t, f, h)[0] for t, f, h, _ in lines]
    heights = [text_size(t, f, h)[1] for t, f, h, _ in lines]
    gap = 0.5 * min(h for _, _, h, _ in lines)
    w = max(max(widths) + 2 * pad, min_w)
    h = sum(heights) + gap * (len(lines) - 1) + 2 * pad
    y = center[1] + h / 2 - pad
    out = []
    for (t, f, th, col), hh in zip(lines, heights):
        out.append({"text": t, "font": f, "h": th, "center": [center[0], y - hh / 2], "color": col})
        y -= hh + gap
    return {"center": [float(center[0]), float(center[1])], "w": w, "h": h, "fill": fill, "edge": edge,
            "border": 0.035, "lines": out}


def text_boxes(g: dict) -> list[tuple[str, np.ndarray]]:
    out = []
    for ri, ring in enumerate(g["rings"]):
        for lab in ring["labels"]:
            out.append((f"ring{ri}:{lab['text']}", text_box(lab["text"], lab["font"], lab["h"], lab["center"])))
    for t in g.get("texts", []):
        out.append((f"text:{t['text']}", text_box(t["text"], t["font"], t["h"], t["center"])))
    return out


def layout_problems(g: dict) -> list[str]:
    """Printed texts must not overlap each other, must stay on the dial face and clear of the hub."""
    probs = []
    boxes = text_boxes(g)
    c, R = np.asarray(g["center"]), g["R"]
    for i in range(len(boxes)):
        n1, b1 = boxes[i]
        if np.max(np.linalg.norm(b1 - c, axis=1)) > 0.975 * R:
            probs.append(f"{n1} runs off the dial face")
        lo, hi = b1.min(axis=0), b1.max(axis=0)
        near = np.clip(c, lo, hi)
        if np.linalg.norm(near - c) < 0.1 * R:
            probs.append(f"{n1} is under the hub")
        for j in range(i + 1, len(boxes)):
            n2, b2 = boxes[j]
            lo2, hi2 = b2.min(axis=0), b2.max(axis=0)
            if (lo < hi2).all() and (lo2 < hi).all():
                probs.append(f"{n1} overlaps {n2}")
    return probs


# ---- background ---------------------------------------------------------------------------------------------------
def background(kind: str, content: np.ndarray, rng: StableRNG, gauges: list[dict], pipe: bool) -> dict:
    pal = BACKGROUNDS[kind]
    lo, hi = content.min(axis=0), content.max(axis=0)
    mid, half = (lo + hi) / 2, (hi - lo) / 2
    ext = 2.3 * max(half) + 1.0
    bg = {"kind": kind, "wall": pal["wall"], "rivet": pal["rivet"],
          "extent": [mid[0] - ext, mid[1] - ext, mid[0] + ext, mid[1] + ext], "pipes": [], "nuts": [],
          "rivets": [], "stickers": []}
    if pipe:
        for g in gauges:
            cx, cy, R = g["center"][0], g["center"][1], g["R"]
            bg["pipes"].append({"dir": "h", "a0": cy - 2.3 * R, "a1": cy - 1.75 * R, "b0": mid[0] - ext,
                                "b1": mid[0] + ext, "bands": pal["pipe"]})
            bg["pipes"].append({"dir": "v", "a0": cx - 0.13 * R, "a1": cx + 0.13 * R, "b0": cy - 1.8 * R,
                                "b1": cy - 1.05 * R, "bands": pal["pipe"][1:4]})
            bg["nuts"].append({"x": cx, "y": cy - 1.36 * R, "r": 0.23 * R, "color": pal["pipe"][2]})
    for _ in range(rng.randint(4, 9)):
        for _try in range(20):
            x = rng.uniform(mid[0] - ext * 0.8, mid[0] + ext * 0.8)
            y = rng.uniform(mid[1] - ext * 0.8, mid[1] + ext * 0.8)
            if all(math.hypot(x - g["center"][0], y - g["center"][1]) > 1.45 * g["R"] for g in gauges):
                bg["rivets"].append([x, y, 0.045])
                break
    return bg


# ---- camera and effects -------------------------------------------------------------------------------------------
LEVELS = {
    1: {"tilt": (0.0, 6.0), "roll": (-3.0, 3.0), "fill": (0.84, 0.9), "glare": [], "blur": (0.35, 0.55),
        "noise": (2.0, 3.5), "shade": (0.0, 0.12), "vignette": (0.0, 0.1), "fine": False, "clutter": 0},
    2: {"tilt": (12.0, 24.0), "roll": (-6.0, 6.0), "fill": (0.76, 0.86), "glare": [("spot", 0.35, 0.6)],
        "blur": (0.55, 0.85), "noise": (3.5, 6.0), "shade": (0.1, 0.22), "vignette": (0.1, 0.22), "fine": False,
        "clutter": 1},
    3: {"tilt": (24.0, 36.0), "roll": (-9.0, 9.0), "fill": (0.66, 0.78),
        "glare": [("spot", 0.55, 0.85), ("streak", 0.45, 0.7)], "blur": (0.8, 1.15), "noise": (5.0, 8.0),
        "shade": (0.18, 0.32), "vignette": (0.18, 0.3), "fine": True, "clutter": 2},
}
MAX_TILT = 40.0


def camera_for(rng: StableRNG, level: int, content: np.ndarray, canvas, tilt_scale=1.0) -> dict:
    lv = LEVELS[level]
    T = rng.uniform(*lv["tilt"]) * tilt_scale
    phi = rng.uniform(0, 2 * math.pi)
    lo, hi = content.min(axis=0), content.max(axis=0)
    radius = float(np.max(np.linalg.norm(content - (lo + hi) / 2, axis=1)))
    cam = {"pitch": T * math.sin(phi), "yaw": T * math.cos(phi), "roll": rng.uniform(*lv["roll"]),
           "dist": rng.uniform(5.5, 8.0) * radius, "fill": rng.uniform(*lv["fill"]),
           "cx": rng.uniform(0.3, 0.7), "cy": rng.uniform(0.3, 0.7)}
    cam["tilt"] = C.tilt_deg(cam["pitch"], cam["yaw"])
    cam["H"] = C.homography(cam, content, canvas[0], canvas[1])
    return cam


def effects_for(rng: StableRNG, level: int, scene: dict, protected: list[dict], seed: int) -> dict:
    lv = LEVELS[level]
    eff = {"glare": [], "blur": rng.uniform(*lv["blur"]), "noise": rng.uniform(*lv["noise"]),
           "noise_seed": seed % (2 ** 63), "shade": rng.uniform(*lv["shade"]), "shade_deg": rng.uniform(0, 360),
           "vignette": rng.uniform(*lv["vignette"])}
    pts = np.array([p["pt"] for p in protected]) if protected else np.zeros((0, 2))
    for kind, a_lo, a_hi in lv["glare"]:
        for _try in range(60):
            gi = rng.randint(0, len(scene["gauges"]) - 1)
            g = scene["gauges"][gi]
            R = g["R"]
            ang, rad = rng.uniform(0, 2 * math.pi), rng.uniform(0.15, 0.8) * R
            gl = {"gauge": gi, "kind": kind, "x": g["center"][0] + rad * math.cos(ang),
                  "y": g["center"][1] + rad * math.sin(ang), "rot": rng.uniform(0, 180),
                  "alpha": rng.uniform(a_lo, a_hi)}
            if kind == "spot":
                gl.update({"rx": rng.uniform(0.22, 0.4) * R, "ry": rng.uniform(0.1, 0.2) * R})
            else:
                gl.update({"rx": rng.uniform(0.5, 0.9) * R, "ry": rng.uniform(0.05, 0.1) * R})
            trial = {"gauges": scene["gauges"], "effects": {"glare": eff["glare"] + [gl]}}
            if len(pts) == 0 or float(np.max(glare_alpha(trial, pts))) < 0.22:
                eff["glare"].append(gl)
                break
    return eff


# ---- what must stay readable --------------------------------------------------------------------------------------
def bracket_labels(ring: dict, value: float, n_each_side: int = 1) -> list[dict]:
    """The printed labels just below and just above a value on a ring."""
    labs = sorted(ring["labels"], key=lambda l: l["value"])
    below = [l for l in labs if l["value"] <= value][-n_each_side:]
    above = [l for l in labs if l["value"] > value][:n_each_side]
    return below + above


def protected_points(scene: dict, asked: list[dict]) -> list[dict]:
    """Plane points whose visibility the answer depends on.
    asked: [{"gauge": i, "ring": j, "needle": kind}] for every reading the answer needs."""
    out = []
    for q in asked:
        g = scene["gauges"][q["gauge"]]
        c, R = np.asarray(g["center"]), g["R"]
        nd = next(n for n in g["needles"] if n["kind"] == q["needle"])
        a = math.radians(nd["angle"])
        u = np.array([math.cos(a), math.sin(a)])
        out.append({"what": f"g{q['gauge']} {nd['kind']} needle tip", "pt": (c + 0.84 * R * u).tolist()})
        out.append({"what": f"g{q['gauge']} {nd['kind']} needle middle", "pt": (c + 0.55 * R * u).tolist()})
        ring = g["rings"][q["ring"]]
        v = ring["a"] * nd["value"] + ring["b"]
        for lab in bracket_labels(ring, v):
            out.append({"what": f"g{q['gauge']} label {lab['text']}", "pt": lab["center"]})
        for t in g.get("texts", []):
            if t.get("role") == "unit" and t.get("ring") == q["ring"]:
                out.append({"what": f"g{q['gauge']} unit {t['text']}", "pt": t["center"]})
    for p in scene.get("plates", []):
        for ln in p["lines"]:
            if p.get("protect"):
                out.append({"what": f"plate {ln['text']}", "pt": ln["center"]})
    return out


def content_points(scene: dict) -> np.ndarray:
    pts = []
    for g in scene["gauges"]:
        pts.append(np.array([[g["center"][0] + 1.16 * g["R"] * math.cos(t), g["center"][1] + 1.16 * g["R"] *
                              math.sin(t)] for t in np.linspace(0, 2 * math.pi, 72, endpoint=False)]))
    for p in scene.get("plates", []):
        cx, cy, w, h = p["center"][0], p["center"][1], p["w"] / 2 + 0.05, p["h"] / 2 + 0.05
        pts.append(np.array([[cx - w, cy - h], [cx + w, cy - h], [cx + w, cy + h], [cx - w, cy + h]]))
    return np.vstack(pts)

