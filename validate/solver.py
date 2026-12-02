"""The independent answer: recompute every answer from the data JSON with code written separately from
the generator. It never calls the generator. It reads what is printed on the dial (each label's value and
angle) and where each pointer points, and interpolates between the two printed numbers around the pointer,
the way a person reads a gauge. Which scale and which pointer to read come from the question's own words
(its unit, "highest ... since the last reset"), not from the generator's bookkeeping.
"""
from __future__ import annotations

import re


class Unsolvable(Exception):
    pass


def ring_reading(ring: dict, angle: float) -> float:
    labs = sorted(ring["labels"], key=lambda l: -l["angle"])  # clockwise order
    if len(labs) < 2:
        raise Unsolvable("a ring has fewer than two printed numbers")
    pair = None
    for l1, l2 in zip(labs, labs[1:]):
        if l1["angle"] >= angle >= l2["angle"]:
            pair = (l1, l2)
            break
    if pair is None:
        pair = (labs[0], labs[1]) if angle > labs[0]["angle"] else (labs[-2], labs[-1])
    l1, l2 = pair
    return l1["value"] + (l2["value"] - l1["value"]) * (l1["angle"] - angle) / (l1["angle"] - l2["angle"])


def _pointer(g: dict, question: str) -> dict:
    kind = "peak" if re.search(r"what is the highest pressure", question, re.I) else "main"
    found = [n for n in g["needles"] if n["kind"] == kind]
    if len(found) != 1:
        raise Unsolvable(f"expected one {kind} pointer, found {len(found)}")
    return found[0]


def _plate_max(plate: dict) -> tuple[str, float]:
    tag = plate["lines"][0]["text"]
    m = re.match(r"MAX\s+(-?[\d.]+)\s", plate["lines"][1]["text"] + " ")
    if not m:
        raise Unsolvable(f"plate {tag} has no maximum")
    return tag, float(m.group(1))


def solve(data: dict):
    scene, q = data["scene"], data["question"]
    if data["template"] == "safety_panel":
        limits = dict(_plate_max(p) for p in scene["plates"])
        over = []
        for g in scene["gauges"]:
            if g["tag"] not in limits:
                raise Unsolvable(f"no plate for {g['tag']}")
            v = ring_reading(g["rings"][0], _pointer(g, q["text"])["angle"])
            if v > limits[g["tag"]]:
                over.append(g["tag"])
        if len(over) != 1:
            raise Unsolvable(f"{len(over)} boilers over their maximum")
        return over[0]
    if len(scene["gauges"]) != 1:
        raise Unsolvable("a reading question needs exactly one gauge")
    g = scene["gauges"][0]
    rings = [r for r in g["rings"] if r["unit"] == q["unit"]]
    if len(rings) != 1:
        raise Unsolvable(f"{len(rings)} scales in {q['unit']}")
    return ring_reading(rings[0], _pointer(g, q["text"])["angle"])


def same(a, b) -> bool:
    if isinstance(b, str) or isinstance(a, str):
        return str(a) == str(b)
    return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
