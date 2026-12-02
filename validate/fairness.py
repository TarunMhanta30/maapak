"""Fair geometry: the picture must give a careful person what they need to answer.

  - the camera tilt is at most 40 degrees, and the stored homography matches the stored camera
  - every dial and plate is fully inside the picture
  - no printed texts overlap; none run off the dial or sit under the hub
  - glare leaves the pointer that is asked about, the printed numbers around it, the unit and the plates clear
  - on each side of the pointer, a printed number within two steps is not covered by any pointer
  - the small ticks next to the pointer are at least 4.5 px apart at model size (768 px short side)
  - two pointers on one dial are at least 10 degrees apart, and no pointer rests on an end stop
"""
from __future__ import annotations

import math

import numpy as np

from gen.families.gauge import camera as C
from gen.families.gauge import dial as D
from gen.families.gauge.render import glare_alpha, text_size
from gen.families.gauge.templates import model_scale

GLARE_MAX = 0.3
MIN_TICK_PX = 4.5
MIN_POINTER_GAP = 10.0


def _needle_halfwidth_deg(r: float) -> float:
    return math.degrees(math.atan(0.05 / max(r, 0.1)))


def covered(lab: dict, g: dict) -> bool:
    """Is a printed number hidden under one of the dial's pointers?"""
    c = np.asarray(g["center"])
    v = np.asarray(lab["center"]) - c
    r = float(np.hypot(*v)) / g["R"]
    w, h = text_size(lab["text"], lab["font"], lab["h"])
    half = math.degrees(math.atan2(max(w, h) / 2 / g["R"], r))
    a_lab = math.degrees(math.atan2(v[1], v[0]))
    for nd in g["needles"]:
        if r > nd["tip"]:
            continue
        d = (a_lab - nd["angle"] + 180) % 360 - 180
        if abs(d) < half + _needle_halfwidth_deg(r):
            return True
    return False


def readable_numbers(g: dict, ring: dict, value: float) -> tuple[list[dict], list[dict]]:
    """Visible printed numbers within two steps below and above a value."""
    labs = [l for l in ring["labels"] if not covered(l, g)]
    below = [l for l in labs if value - 2 * ring["step"] - 1e-9 <= l["value"] <= value]
    above = [l for l in labs if value < l["value"] <= value + 2 * ring["step"] + 1e-9]
    return below, above


def check_geometry(data: dict) -> dict:
    sc = data["scene"]
    cam = sc["camera"]
    W, Hh = sc["canvas"]
    probs = []
    tilt = C.tilt_deg(cam["pitch"], cam["yaw"])
    if tilt > D.MAX_TILT + 1e-6:
        probs.append(f"camera tilt {tilt:.1f} deg is over {D.MAX_TILT:.0f}")
    content = D.content_points(sc)
    H2 = C.homography(cam, content, W, Hh)
    if np.max(np.abs(np.array(H2) - np.array(sc["H"]))) > 1e-6 * max(1.0, np.max(np.abs(sc["H"]))):
        probs.append("stored homography does not match the stored camera")
    px = C.project(sc["H"], content)
    m = 0.01 * min(W, Hh)
    if px[:, 0].min() < m or px[:, 1].min() < m or px[:, 0].max() > W - m or px[:, 1].max() > Hh - m:
        probs.append("a dial or plate is cut off by the picture edge")
    for g in sc["gauges"]:
        probs += [f"{g['id']}: {p}" for p in D.layout_problems(g)]
    prot = D.protected_points(sc, data["asked"])
    if prot:
        a = glare_alpha(sc, [p["pt"] for p in prot])
        for p, al in zip(prot, a):
            if al >= GLARE_MAX:
                probs.append(f"glare {al:.2f} over {p['what']}")
    ms = model_scale(sc["canvas"])
    for q in data["asked"]:
        g = sc["gauges"][q["gauge"]]
        ring = g["rings"][q["ring"]]
        nd = next(n for n in g["needles"] if n["kind"] == q["needle"])
        val = ring["a"] * nd["value"] + ring["b"]
        below, above = readable_numbers(g, ring, val)
        if not below or not above:
            probs.append(f"{g['id']}: no visible printed number on {'both sides' if not below and not above else ('the low side' if not below else 'the high side')} of the {nd['kind']} pointer")
        frac = (nd["value"] - g["pmin"]) / (g["pmax"] - g["pmin"])
        if not 0.02 <= frac <= 0.98:
            probs.append(f"{g['id']}: {nd['kind']} pointer rests at an end of the scale")
        c, R = np.asarray(g["center"]), g["R"]
        r_t = ring["tick_geom"]["r_out"] - ring["tick_geom"]["len"]["minor"] / 2
        step_deg = g["sweep"]["sweep_deg"] * ring["minor"] / abs(ring["a"] * (g["pmax"] - g["pmin"]))
        a0, a1 = math.radians(nd["angle"]), math.radians(nd["angle"] - step_deg)
        pts = [c + r_t * R * np.array([math.cos(a0), math.sin(a0)]),
               c + r_t * R * np.array([math.cos(a1), math.sin(a1)])]
        q2 = C.project(sc["H"], pts)
        d = float(np.linalg.norm(q2[1] - q2[0])) * ms
        if d < MIN_TICK_PX:
            probs.append(f"{g['id']}: ticks next to the pointer are {d:.1f} px apart at model size")
    for g in sc["gauges"]:
        if len(g["needles"]) > 1:
            angs = [n["angle"] for n in g["needles"]]
            gap = abs((angs[0] - angs[1] + 180) % 360 - 180)
            if gap < MIN_POINTER_GAP:
                probs.append(f"{g['id']}: pointers only {gap:.1f} deg apart")
    return {"pass": not probs, "problems": probs, "tilt_deg": round(tilt, 3)}
