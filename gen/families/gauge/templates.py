"""The five question types. Each builds a gauge scene with known needle positions, then asks a question
whose answer follows from the scene data alone. The answer is fixed before any pixel is drawn.

  read_value     one dial, one scale: read the needle, interpolating between printed numbers
  dual_scale     two scales (bar/psi, kg/cm2/psi, C/F): read the one the question asks for
  peak_hold      a black needle and a red drag pointer: read the one the question asks for
  offset_scale   the scale does not start at 0 (compound vacuum/pressure, offset thermometers)
  safety_panel   3-4 boiler gauges with different ranges; tag plates give each maximum: which is over?

Every task records traps: the answers that common misreadings give (reading the other ring or pointer,
counting from zero, the nearest printed number, comparing needle angles instead of values). A task is
kept only when no trap lands inside the answer's tolerance, so a wrong method cannot score by luck.
"""
from __future__ import annotations

import math

from gen.rng import StableRNG, derive_seed

from . import dial as D
from .scale import CONVERSIONS, clean, fmt
from .styles import (BRANDS, EQUIPMENT_C, EQUIPMENT_P, EQUIPMENT_T, HELD_OUT, STYLES, TUNING)

GENERATOR_VERSION = "maapak-gauge-1.1.0"
TEMPLATES = ("read_value", "dual_scale", "peak_hold", "offset_scale", "safety_panel")
TEMPLATE_INFO = {
    "read_value": "read one needle on one scale",
    "dual_scale": "read the scale in the unit asked (two scales printed)",
    "peak_hold": "read the pointer asked for (current needle or red peak pointer)",
    "offset_scale": "read a scale that does not start at 0 (vacuum or offset temperature)",
    "safety_panel": "find the one boiler above the maximum on its plate (gauges with different ranges)",
}
SINGLE_CANVAS = (1024, 1024)
PANEL_CANVAS = (1800, 900)

RANGES = {
    "bar": [(0, 1.6), (0, 2.5), (0, 4), (0, 6), (0, 10), (0, 16), (0, 25), (0, 40)],
    "kg/cm²": [(0, 4), (0, 7), (0, 10), (0, 14), (0, 20)],
    "psi": [(0, 30), (0, 60), (0, 100), (0, 160), (0, 200), (0, 300)],
    "kPa": [(0, 100), (0, 160), (0, 250), (0, 400), (0, 600)],
    "MPa": [(0, 0.6), (0, 1), (0, 1.6), (0, 2.5), (0, 4)],
}
COMPOUND = [(-1, 0.6), (-1, 1.5), (-1, 3), (-1, 5), (-1, 9)]
THERMO = [(-20, 120), (-30, 50), (50, 250), (40, 160)]
REFERENCES = {
    "pressure": ["EN 837-1: Bourdon tube pressure gauges (dimensions, metrology, requirements, testing)",
                 "ASME B40.100: Pressure gauges and gauge attachments",
                 "Reitsma et al. 2024, Under pressure: learning-based analog gauge reading in the wild, "
                 "arXiv:2404.08785"],
    "temperature": ["EN 13190: Dial thermometers",
                    "Reitsma et al. 2024, Under pressure: learning-based analog gauge reading in the wild, "
                    "arXiv:2404.08785"],
}


class TaskRejected(Exception):
    """The seed could not give a fair task; it is dropped and never scored."""


# ---- helpers ------------------------------------------------------------------------------------------------------
def _weighted(rng: StableRNG, items):
    r = rng.random() * sum(w for _, w in items)
    for it, w in items:
        r -= w
        if r <= 0:
            return it
    return items[-1][0]


def _grid_pick(rng: StableRNG, ring: dict, pmin, pmax, lo, hi, avoid_labels=True, ok=None):
    """A value on the ring's quarter-minor grid with lo <= fraction of scale <= hi, at least one tolerance
    away from every printed number (so the needle sits between numbers). Returns (ring value, primary)."""
    grid = ring["minor"] / 4
    tol = ring["minor"] / 2
    j0 = math.ceil(ring["rmin"] / grid - 1e-9)
    j1 = math.floor(ring["rmax"] / grid + 1e-9)
    labs = [l["value"] for l in ring["labels"]]
    cands = []
    for j in range(j0, j1 + 1):
        s = clean(j * grid)
        p = (s - ring["b"]) / ring["a"]
        f = (p - pmin) / (pmax - pmin)
        if not lo <= f <= hi:
            continue
        if avoid_labels and labs and min(abs(s - v) for v in labs) <= tol + 1e-9:
            continue
        if ok is not None and not ok(s, p):
            continue
        cands.append((s, p))
    if not cands:
        raise TaskRejected("no needle position meets the constraints")
    return rng.choice(cands)


def _style(rng: StableRNG, style: str | None) -> tuple[str, dict]:
    pick = rng.choice(TUNING)  # always drawn, so naming the style explicitly does not change the task
    name = style or pick
    if name not in STYLES:
        raise ValueError(f"unknown style {name}; choose from {', '.join(TUNING + HELD_OUT)}")
    return name, dict(STYLES[name])


def _single_texts(rng, c, R, st, unit, sweep, level, ring_ix=0, unit_color=None):
    up = sweep["sweep_deg"] < 200
    texts = [D.text_item(unit, st["font"], D.fit_h(unit, st["font"], 0.115 * R, 0.6 * R), (c[0], c[1] - 0.36 * R),
                         unit_color or st["ink"], "unit", ring_ix)]
    by = -0.56 if up else 0.36
    texts.append(D.text_item(rng.choice(BRANDS), st["font_small"], 0.058 * R, (c[0], c[1] + by * R), st["ink"],
                             "brand"))
    if level >= 2:
        cy = -0.68 if up else -0.52
        texts.append(D.text_item(rng.choice(("Cl. 1.6", "Cl. 1.0", "Cl. 2.5")), st["font_small"], 0.05 * R,
                                 (c[0], c[1] + cy * R), st["ink"], "clutter"))
    if level >= 3 and not up:
        texts.append(D.text_item(rng.choice(("EN 837-1", "GLYCERINE FILLED", "IP65")), st["font_small"],
                                 0.042 * R, (c[0], c[1] + 0.25 * R), st["ink"], "clutter"))
    return texts


def _tag(rng, prefix):
    return f"{prefix}-{rng.randint(101, 499)}"


def _check_layout(gauges):
    for g in gauges:
        probs = D.layout_problems(g)
        if probs:
            raise TaskRejected("layout: " + "; ".join(probs[:3]))


def _finish(template, seed, level, style_name, canvas, gauges, plates, question, traps, asked, rng,
            references, pipe, bg_kind, extra_stats=None, tilt_scale=1.0) -> dict:
    _check_layout(gauges)
    scene = {"canvas": list(canvas), "gauges": gauges, "plates": plates}
    content = D.content_points(scene)
    scene["background"] = D.background(bg_kind, content, rng, gauges, pipe)
    cam = D.camera_for(rng, level, content, canvas, tilt_scale)
    scene["camera"] = {k: cam[k] for k in ("pitch", "yaw", "roll", "dist", "fill", "cx", "cy", "tilt")}
    scene["H"] = cam["H"]
    protected = D.protected_points(scene, asked)
    scene["effects"] = D.effects_for(rng, level, scene, protected,
                                     derive_seed("noise", template, level, seed))
    g0 = gauges[asked[0]["gauge"]]
    ring0 = g0["rings"][asked[0]["ring"]]
    stats = {"tilt_deg": round(cam["tilt"], 3), "roll_deg": round(cam["roll"], 3),
             "glare_max": round(max([gl["alpha"] for gl in scene["effects"]["glare"]] or [0.0]), 3),
             "n_glare": len(scene["effects"]["glare"]), "blur": round(scene["effects"]["blur"], 3),
             "noise": round(scene["effects"]["noise"], 3), "n_gauges": len(gauges),
             "minor_deg": round(g0["sweep"]["sweep_deg"] * ring0["minor"] /
                                abs(ring0["a"] * (g0["pmax"] - g0["pmin"])), 3),
             "sweep_deg": g0["sweep"]["sweep_deg"]}
    stats.update(extra_stats or {})
    return {"family": "gauge", "template": template, "difficulty": level, "seed": seed, "style": style_name,
            "generator_version": GENERATOR_VERSION, "scene": scene, "question": question, "traps": traps,
            "asked": asked, "protected": protected, "references": references, "stats": stats}


def _numeric_question(text, answer, tol, unit):
    return {"text": text, "answer": clean(answer), "answer_type": "number", "tolerance_abs": clean(tol),
            "unit": unit}


def _single_gauge(rng, st, level, unit, pmin, pmax, sweep, fine, ink=None):
    c, R = (0.0, 0.0), 1.0
    ring = D.build_ring(unit, pmin, pmax, sweep, "single", c, R, ink or st["ink"], st["font"], fine=fine)
    return c, R, ring


def _zone_maybe(rng, level, ring, pmin, pmax, sweep, st, role="single"):
    if level >= 2 and rng.chance(0.6):
        f0 = rng.choice((0.75, 0.8, 0.85, 0.9))
        v0 = pmin + f0 * (pmax - pmin)
        return [D.zone(pmin, pmax, sweep, clean(v0), pmax, st["zone_color"], role)]
    return []


def _tag_plate(rng, c, R, st, tag):
    return D.plate((c[0], c[1] + 1.45 * R), [(tag, st["font"], 0.16 * R, st["ink"])], st["plate"])


# ---- templates ----------------------------------------------------------------------------------------------------
def t_read_value(rng, seed, level, style):
    sname, st = _style(rng, style)
    unit = _weighted(rng, [("bar", 0.45), ("kg/cm²", 0.2), ("psi", 0.15), ("kPa", 0.1), ("MPa", 0.1)])
    pmin, pmax = rng.choice(RANGES[unit])
    sweep = D.sweep_for(rng)
    fine = D.LEVELS[level]["fine"] and rng.chance(0.5)
    c, R, ring = _single_gauge(rng, st, level, unit, pmin, pmax, sweep, fine)
    tol = ring["minor"] / 2
    mid = pmin + 0.5 * (pmax - pmin)
    s, p = _grid_pick(rng, ring, pmin, pmax, 0.08, 0.92, ok=lambda s, p: abs(s - mid) > 2 * tol)
    tag = _tag(rng, "PI")
    g = D.gauge("g0", c, R, st, sweep, pmin, pmax, [ring], [D.needle("main", p, pmin, pmax, sweep, "single", st)],
                _zone_maybe(rng, level, ring, pmin, pmax, sweep, st),
                _single_texts(rng, c, R, st, unit, sweep, level), tag)
    near = min((l["value"] for l in ring["labels"]), key=lambda v: abs(v - s))
    traps = [{"kind": "nearest_number", "answer": clean(near)}, {"kind": "scale_midpoint", "answer": clean(mid)}]
    if s - ring["step"] >= pmin:
        traps.append({"kind": "one_number_low", "answer": clean(s - ring["step"])})
    if s + ring["step"] <= pmax:
        traps.append({"kind": "one_number_high", "answer": clean(s + ring["step"])})
    eq = rng.choice(EQUIPMENT_P)
    text = (f"This photo shows pressure gauge {tag} on the {eq}. What pressure does the needle show, in {unit}? "
            f"Answers within ±{fmt(tol)} {unit} of the true reading count as correct.")
    return _finish("read_value", seed, level, sname, SINGLE_CANVAS, [g], [_tag_plate(rng, c, R, st, tag)],
                   _numeric_question(text, s, tol, unit), traps, [{"gauge": 0, "ring": 0, "needle": "main"}],
                   rng, REFERENCES["pressure"], True, rng.choice(("steel", "paint", "dark")),
                   {"label_step": ring["step"], "minor": ring["minor"]})


def t_dual_scale(rng, seed, level, style):
    sname, st = _style(rng, style)
    u1, u2 = _weighted(rng, [(("bar", "psi"), 0.5), (("kg/cm²", "psi"), 0.25), (("°C", "°F"), 0.25)])
    if u1 == "°C":
        pmin, pmax = rng.choice([(0, 120), (0, 160), (-20, 120)])
    else:
        pmin, pmax = rng.choice({"bar": [(0, 4), (0, 6), (0, 10), (0, 16), (0, 25)],
                                 "kg/cm²": [(0, 4), (0, 7), (0, 10), (0, 14), (0, 20)]}[u1])
    a, b = CONVERSIONS[(u1, u2)]
    sweep = {"start_deg": 225.0, "sweep_deg": 270.0}
    c, R = (0.0, 0.0), 1.0
    r1 = D.build_ring(u1, pmin, pmax, sweep, "outer", c, R, st["ink"], st["font"])
    r2 = D.build_ring(u2, pmin, pmax, sweep, "inner", c, R, st["ink2"], st["font"], a=a, b=b, exact=False)
    ask = rng.choice((0, 1))
    ring = (r1, r2)[ask]
    other = (r1, r2)[1 - ask]
    tol = ring["minor"] / 2

    def ok(s, p):
        o = other["a"] * p + other["b"]
        return abs(o - s) > 3 * tol

    s, p = _grid_pick(rng, ring, pmin, pmax, 0.2, 0.92, ok=ok)
    temp = u1 == "°C"
    tag = _tag(rng, "TI" if temp else "PI")
    texts = [D.text_item(u1, st["font"], D.fit_h(u1, st["font"], 0.085 * R, 0.32 * R), (0.0, 0.19 * R), st["ink"],
                         "unit", 0),
             D.text_item(u2, st["font"], D.fit_h(u2, st["font"], 0.075 * R, 0.28 * R), (0.0, -0.27 * R), st["ink2"],
                         "unit", 1)]
    if level >= 2:
        brand = rng.choice(BRANDS)
        texts.append(D.text_item(brand, st["font_small"], D.fit_h(brand, st["font_small"], 0.045 * R, 0.34 * R),
                                 (0.0, -0.41 * R), st["ink"], "brand"))
    g = D.gauge("g0", c, R, st, sweep, pmin, pmax, [r1, r2],
                [D.needle("main", p, pmin, pmax, sweep, "outer", st)], (), texts, tag)
    o_val = other["a"] * p + other["b"]
    near = min((l["value"] for l in ring["labels"]), key=lambda v: abs(v - s))
    traps = [{"kind": "other_scale", "answer": clean(round(o_val, 3))},
             {"kind": "nearest_number", "answer": clean(near)}]
    asked_unit = ring["unit"]
    what = "thermometer" if temp else "gauge"
    eq = rng.choice(EQUIPMENT_T if temp else EQUIPMENT_P)
    text = (f"This dual-scale {what} ({tag}) on the {eq} is marked in {u1} and {u2}. What does the needle read "
            f"in {asked_unit}? Answers within ±{fmt(tol)} {asked_unit} of the true reading count as correct.")
    return _finish("dual_scale", seed, level, sname, SINGLE_CANVAS, [g], [_tag_plate(rng, c, R, st, tag)],
                   _numeric_question(text, s, tol, asked_unit), traps,
                   [{"gauge": 0, "ring": ask, "needle": "main"}], rng,
                   REFERENCES["temperature" if temp else "pressure"], True, rng.choice(("steel", "paint", "dark")),
                   {"label_step": ring["step"], "minor": ring["minor"], "asked_ring": ["outer", "inner"][ask]})


def t_peak_hold(rng, seed, level, style):
    sname, st = _style(rng, style)
    unit = _weighted(rng, [("bar", 0.55), ("kg/cm²", 0.25), ("psi", 0.2)])
    pmin, pmax = rng.choice([r for r in RANGES[unit] if r[1] >= 4])
    sweep = D.sweep_for(rng)
    if sweep["sweep_deg"] < 200:
        sweep = {"start_deg": 225.0, "sweep_deg": 270.0}
    c, R, ring = _single_gauge(rng, st, level, unit, pmin, pmax, sweep, D.LEVELS[level]["fine"] and rng.chance(0.4))
    tol = ring["minor"] / 2
    span = pmax - pmin
    min_gap = max(4 * ring["minor"], span * 12.0 / sweep["sweep_deg"])
    ask_peak = rng.chance(0.6)
    if ask_peak:
        cur, _ = _grid_pick(rng, ring, pmin, pmax, 0.1, 0.7, avoid_labels=False)
        s, p = _grid_pick(rng, ring, pmin, pmax, 0.2, 0.94, ok=lambda s, p: s - cur >= min_gap)
        peak, current = s, cur
    else:
        s, p = _grid_pick(rng, ring, pmin, pmax, 0.08, 0.72)
        pk, _ = _grid_pick(rng, ring, pmin, pmax, 0.2, 0.95, avoid_labels=False, ok=lambda x, y: x - s >= min_gap)
        peak, current = pk, s
    tag = _tag(rng, "PI")
    g = D.gauge("g0", c, R, st, sweep, pmin, pmax, [ring],
                [D.needle("main", current, pmin, pmax, sweep, "single", st),
                 D.needle("peak", peak, pmin, pmax, sweep, "single", st)],
                _zone_maybe(rng, level, ring, pmin, pmax, sweep, st) if level >= 3 else [],
                _single_texts(rng, c, R, st, unit, sweep, level), tag)
    near = min((l["value"] for l in ring["labels"]), key=lambda v: abs(v - s))
    traps = [{"kind": "other_pointer", "answer": clean(current if ask_peak else peak)},
             {"kind": "nearest_number", "answer": clean(near)}]
    eq = rng.choice(EQUIPMENT_P)
    lead = (f"Gauge {tag} on the {eq} has a black needle showing the current pressure and a red drag pointer "
            f"that stays at the highest pressure reached since the last reset.")
    if ask_peak:
        qtext = f"{lead} What is the highest pressure reached since the last reset, in {unit}?"
    else:
        qtext = f"{lead} What is the current pressure, in {unit}?"
    qtext += f" Answers within ±{fmt(tol)} {unit} of the true reading count as correct."
    return _finish("peak_hold", seed, level, sname, SINGLE_CANVAS, [g], [_tag_plate(rng, c, R, st, tag)],
                   _numeric_question(qtext, s, tol, unit), traps,
                   [{"gauge": 0, "ring": 0, "needle": "peak" if ask_peak else "main"}], rng,
                   REFERENCES["pressure"], True, rng.choice(("steel", "paint", "dark")),
                   {"label_step": ring["step"], "minor": ring["minor"], "asked_pointer": "peak" if ask_peak
                    else "current"})


def t_offset_scale(rng, seed, level, style):
    sname, st = _style(rng, style)
    compound = rng.chance(0.6)
    if compound:
        unit = "bar"
        pmin, pmax = rng.choice(COMPOUND)
    else:
        unit = "°C"
        pmin, pmax = rng.choice(THERMO)
    sweep = {"start_deg": 225.0, "sweep_deg": 270.0} if compound else D.sweep_for(rng)
    c, R, ring = _single_gauge(rng, st, level, unit, pmin, pmax, sweep, D.LEVELS[level]["fine"] and rng.chance(0.4))
    tol = ring["minor"] / 2
    want_neg = compound and rng.chance(0.45)

    def ok(s, p):
        if compound and (s == 0 or want_neg != (s < 0)):
            return False
        return s >= 0 or abs(s) > tol  # a dropped minus sign must give a different answer

    s, p = _grid_pick(rng, ring, pmin, pmax, 0.06, 0.94, ok=ok)
    tag = _tag(rng, "PI" if compound else "TI")
    zones = []
    if compound:
        zones = [D.zone(pmin, pmax, sweep, pmin, 0.0, st["zone_color"], "single")] if rng.chance(0.5) else []
    g = D.gauge("g0", c, R, st, sweep, pmin, pmax, [ring], [D.needle("main", p, pmin, pmax, sweep, "single", st)],
                zones, _single_texts(rng, c, R, st, unit, sweep, level), tag)
    near = min((l["value"] for l in ring["labels"]), key=lambda v: abs(v - s))
    traps = [{"kind": "counted_from_zero", "answer": clean(s - pmin)}, {"kind": "nearest_number", "answer": clean(near)}]
    if s < 0:
        traps.append({"kind": "dropped_minus_sign", "answer": clean(-s)})
    if compound:
        eq = rng.choice(EQUIPMENT_C)
        text = (f"Gauge {tag} is a compound gauge on the {eq}: it reads vacuum below 0 and pressure above 0. "
                f"What does it read, in {unit}? Give a negative number for vacuum. Answers within ±{fmt(tol)} "
                f"{unit} of the true reading count as correct.")
    else:
        eq = rng.choice(EQUIPMENT_T)
        text = (f"Thermometer {tag} is fitted on the {eq}. What temperature does it show, in {unit}? "
                f"Answers within ±{fmt(tol)} {unit} of the true reading count as correct.")
    return _finish("offset_scale", seed, level, sname, SINGLE_CANVAS, [g], [_tag_plate(rng, c, R, st, tag)],
                   _numeric_question(text, s, tol, unit), traps, [{"gauge": 0, "ring": 0, "needle": "main"}], rng,
                   REFERENCES["pressure" if compound else "temperature"], True,
                   rng.choice(("steel", "paint", "dark")),
                   {"label_step": ring["step"], "minor": ring["minor"], "kind": "compound" if compound else
                    "thermometer", "negative": s < 0})


def t_safety_panel(rng, seed, level, style):
    sname, st = _style(rng, style)
    n = 3 if level == 1 else 4
    unit = _weighted(rng, [("bar", 0.7), ("kg/cm²", 0.3)])
    pool = {"bar": [(0, 4), (0, 6), (0, 10), (0, 16), (0, 25), (0, 40)],
            "kg/cm²": [(0, 4), (0, 7), (0, 10), (0, 14), (0, 20)]}[unit]
    ranges = rng.sample(pool, n)
    sweep = {"start_deg": 225.0, "sweep_deg": 270.0}
    start = rng.randint(1, 6)
    tags = [f"B-{start + i}" for i in range(n)]
    u = rng.randint(0, n - 1)
    decoy = rng.choice([i for i in range(n) if i != u])
    # 1.1.0, after the pilot: one safe boiler is a close call, just under its maximum, and the boiler that is over
    # its maximum is over by 1-3 small divisions (it was 2-6, which the pilot model saw without reading the scale)
    close = rng.choice([i for i in range(n) if i not in (u, decoy)])
    gauges, plates, fracs, limits, values = [], [], [], [], []
    spacing = 2.75
    for i, (pmin, pmax) in enumerate(ranges):
        c = ((i - (n - 1) / 2) * spacing, 0.45)
        R = 1.0
        ring = D.build_ring(unit, pmin, pmax, sweep, "panel", c, R, st["ink"], st["font"])
        span = pmax - pmin
        labs = [l["value"] for l in ring["labels"]]
        if i == u:
            lim_c = [v for v in labs if 0.4 <= (v - pmin) / span <= 0.62]
        elif i == decoy:
            lim_c = [v for v in labs if 0.74 <= (v - pmin) / span <= 0.9]
        else:
            lim_c = [v for v in labs if 0.45 <= (v - pmin) / span <= 0.85]
        if not lim_c:
            raise TaskRejected(f"no tidy limit on a 0-{fmt(pmax)} {unit} gauge")
        L = rng.choice(lim_c)
        m = ring["minor"]
        if i == u:
            s, p = _grid_pick(rng, ring, pmin, pmax, 0.0, 0.96, avoid_labels=False,
                              ok=lambda s, p, L=L, m=m: L + 1 * m <= s <= L + 3 * m)
        elif i == close:
            s, p = _grid_pick(rng, ring, pmin, pmax, 0.08, 0.96, avoid_labels=False,
                              ok=lambda s, p, L=L, m=m: L - 2 * m <= s <= L - 1 * m)
        else:
            s, p = _grid_pick(rng, ring, pmin, pmax, 0.08, 0.96, avoid_labels=False,
                              ok=lambda s, p, L=L, m=m: s <= L - 2 * m)
        zones = []
        if level >= 2 and rng.chance(0.5):
            zones = [D.zone(pmin, pmax, sweep, clean(pmin + 0.9 * span), pmax, st["zone_color"], "panel")]
        texts = [D.text_item(unit, st["font"], D.fit_h(unit, st["font"], 0.13 * R, 0.46 * R), (c[0], c[1] - 0.4 * R),
                             st["ink"], "unit", 0)]
        gauges.append(D.gauge(f"g{i}", c, R, st, sweep, pmin, pmax, [ring],
                              [D.needle("main", p, pmin, pmax, sweep, "panel", st)], zones, texts, tags[i]))
        pl = D.plate((c[0], -1.5), [(tags[i], st["font"], 0.25, st["ink"]),
                                    (f"MAX {fmt(L)} {unit}", st["font"], 0.15, st["ink"])], st["plate"], min_w=1.7)
        pl["protect"] = True
        plates.append(pl)
        fracs.append((s - pmin) / span)
        limits.append(L)
        values.append(s)
    # the decoy must look more alarming by needle angle than the boiler that is really over its maximum
    if fracs[decoy] <= fracs[u] + 0.06:
        i = decoy
        pmin, pmax = ranges[i]
        ring = gauges[i]["rings"][0]
        m = ring["minor"]
        L = limits[i]
        s, p = _grid_pick(rng, ring, pmin, pmax, fracs[u] + 0.07, 0.96, avoid_labels=False,
                          ok=lambda s, p: s <= L - 2 * m)
        gauges[i]["needles"] = [D.needle("main", p, pmin, pmax, sweep, "panel", st)]
        fracs[i] = (s - pmin) / (pmax - pmin)
        values[i] = s
    deflected = max(range(n), key=lambda i: fracs[i])
    margins = [(limits[i] - values[i]) / (ranges[i][1] - ranges[i][0]) for i in range(n)]
    closest_safe = min((i for i in range(n) if i != u), key=lambda i: margins[i])
    traps = [{"kind": "most_deflected_needle", "answer": tags[deflected]},
             {"kind": "closest_safe_boiler", "answer": tags[closest_safe]}]
    text = (f"This control panel shows {n} boiler pressure gauges. The plate under each gauge gives the boiler's "
            "tag and its maximum allowed pressure. Exactly one boiler is above its maximum right now. Which boiler "
            "is it? Answer with the tag exactly as printed on its plate.")
    q = {"text": text, "answer": tags[u], "answer_type": "label", "unit": unit}
    asked = [{"gauge": i, "ring": 0, "needle": "main"} for i in range(n)]
    return _finish("safety_panel", seed, level, sname, PANEL_CANVAS, gauges, plates, q, traps, asked, rng,
                   REFERENCES["pressure"], False, "panel",
                   {"limits": limits, "values": values, "unsafe_index": u}, tilt_scale=0.85)


BUILDERS = {"read_value": t_read_value, "dual_scale": t_dual_scale, "peak_hold": t_peak_hold,
            "offset_scale": t_offset_scale, "safety_panel": t_safety_panel}


def make_task_data(template: str, seed: int, difficulty: int, style: str | None = None,
                   knob_overrides: dict | None = None) -> dict:
    if template not in BUILDERS:
        raise ValueError(f"unknown template {template}; choose from {', '.join(TEMPLATES)}")
    if difficulty not in D.LEVELS:
        raise ValueError("difficulty must be 1, 2 or 3")
    rng = StableRNG(derive_seed("maapak-gauge", template, difficulty, seed))
    try:
        data = BUILDERS[template](rng, int(seed), int(difficulty), style)
    except D.LayoutError as e:
        raise TaskRejected(str(e)) from e
    if knob_overrides:
        data["knob_overrides"] = knob_overrides
    return data


def ring_value_at(g: dict, ring_ix: int, needle_kind: str) -> float:
    """Generator-side value of a needle on a ring (the independent solver does not use this)."""
    ring = g["rings"][ring_ix]
    nd = next(n for n in g["needles"] if n["kind"] == needle_kind)
    return ring["a"] * nd["value"] + ring["b"]


def model_scale(canvas) -> float:
    """Factor from the stored image to a conservative model input size (768 px on the short side)."""
    return min(1.0, 768.0 / min(canvas))


__all__ = ["GENERATOR_VERSION", "TEMPLATES", "TEMPLATE_INFO", "TaskRejected", "make_task_data", "model_scale"]
