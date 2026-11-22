"""Geometric fairness, re-checked from the data JSON with code independent of the router.

A task is fair to a careful human when every cord can be followed by eye:
  min_crossing_angle   wherever two cords come within CLOSE px, their directions differ by >= MIN_ANGLE
  straight_crossings   both cords are nearly straight (radius >= STRAIGHT_R) within WINDOW px of a crossing
  plugs_clear          no cord passes within PLUG_CLEAR px of another cord's plug or boot
  labels_clear         no cord covers a printed port number, device label, zone tag or the info card
  no_loops / min_bend  no cord crosses itself and none bends tighter than MIN_RADIUS (a real cord cannot kink)
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from gen.families.rack.layout import BOOT_LEN, EXIT
from gen.geometry import angle_between, find_crossings, sample_path, tangents

SPACING = 2.0
CLOSE = 17.0
MIN_ANGLE = 30.0
STRAIGHT_R = 80.0
WINDOW = 20.0
PLUG_CLEAR = 19.0
MIN_RADIUS = 30.0
CABLE_W = 9.0


def _curvature(tan):
    ang = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0]))
    k = np.abs(np.diff(ang)) / SPACING
    return np.concatenate([k, k[-1:]]) if len(k) else np.zeros(len(tan))


def check_geometry(data: dict) -> dict:
    scene = data["scene"]
    ports = {f"{p['device']}:{p['name']}": p for d in scene["devices"] for p in d["ports"]}
    cables = scene["cables"]
    polys = {c["id"]: sample_path(c["ctrl"], SPACING) for c in cables}
    tans = {k: tangents(v) for k, v in polys.items()}
    curv = {k: _curvature(t) for k, t in tans.items()}
    core = {}
    for c in cables:
        n = len(polys[c["id"]])
        s = np.arange(n) * SPACING
        core[c["id"]] = (s > BOOT_LEN + 6) & (s < s[-1] - BOOT_LEN - 6)
    out = {"min_close_angle": 90.0, "crossings": 0, "max_bend_at_crossing": 0.0, "min_radius": 1e9,
           "plug_clearance": 1e9, "label_hits": 0, "self_loops": 0, "problems": []}

    # bends and loops
    for cid, p in polys.items():
        k = curv[cid]
        r = 1.0 / max(float(k.max()), 1e-9)
        out["min_radius"] = min(out["min_radius"], r)
        tree = cKDTree(p)
        sep = int(6 * CABLE_W / SPACING)
        if any(abs(i - j) > sep for i, j in tree.query_pairs(CLOSE)):
            out["self_loops"] += 1
            out["problems"].append(f"{cid} loops over itself")
    if out["min_radius"] < MIN_RADIUS:
        out["problems"].append(f"a cord bends with radius {out['min_radius']:.0f} px (< {MIN_RADIUS:.0f})")

    # pairs: close approaches, crossings, straightness at crossings
    ids = list(polys)
    for i, a in enumerate(ids):
        ta = cKDTree(polys[a])
        for b in ids[i + 1:]:
            pb, tb = polys[b], tans[b]
            near = ta.query_ball_point(pb, r=CLOSE)
            for j, hits in enumerate(near):
                if not hits:
                    continue
                ang = float(angle_between(tb[j][None], tans[a][hits]).min())
                out["min_close_angle"] = min(out["min_close_angle"], ang)
            for cr in find_crossings(polys[a], pb):
                out["crossings"] += 1
                w = int(WINDOW / SPACING)
                ka = float(curv[a][max(0, cr.i - w): cr.i + w + 1].max())
                kb = float(curv[b][max(0, cr.j - w): cr.j + w + 1].max())
                out["max_bend_at_crossing"] = max(out["max_bend_at_crossing"], ka, kb)
    if out["min_close_angle"] < MIN_ANGLE:
        out["problems"].append(f"two cords meet at {out['min_close_angle']:.1f} deg (< {MIN_ANGLE:.0f})")
    if out["max_bend_at_crossing"] > 1.0 / STRAIGHT_R:
        out["problems"].append("a cord bends at a crossing (radius "
                               f"{1 / out['max_bend_at_crossing']:.0f} px < {STRAIGHT_R:.0f})")

    # plugs and boots of every cord stay clear of all other cords
    for c in cables:
        for key in (c["a"], c["b"]):
            p = ports[key]
            pa = np.array([p["x"], p["y"]])
            pb_ = pa + np.array(EXIT[p["exit"]]) * BOOT_LEN
            ab = pb_ - pa
            for o in cables:
                if o["id"] == c["id"]:
                    continue
                q = polys[o["id"]][core[o["id"]]]
                if not len(q):
                    continue
                t = np.clip(((q - pa) @ ab) / float(ab @ ab), 0.0, 1.0)
                d = float(np.linalg.norm(q - (pa + t[:, None] * ab), axis=1).min())
                out["plug_clearance"] = min(out["plug_clearance"], d)
    if out["plug_clearance"] < PLUG_CLEAR:
        out["problems"].append(f"a cord passes {out['plug_clearance']:.1f} px from another plug")

    # printed text and cards
    boxes = [tuple(p["label_box"]) for d in scene["devices"] for p in d["ports"]]
    for d in scene["devices"]:
        for k in ("name_box", "zone_box"):
            if d["meta"].get(k):
                boxes.append(tuple(d["meta"][k]))
    boxes.append((1268.0, 70.0, 1584.0, 1070.0))
    for cid, p in polys.items():
        q = p[core[cid]]
        for (x0, y0, x1, y1) in boxes:
            pad = CABLE_W / 2
            if ((q[:, 0] > x0 - pad) & (q[:, 0] < x1 + pad) & (q[:, 1] > y0 - pad) & (q[:, 1] < y1 + pad)).any():
                out["label_hits"] += 1
    if out["label_hits"]:
        out["problems"].append(f"{out['label_hits']} printed label(s) covered by a cord")

    out["min_close_angle"] = round(out["min_close_angle"], 1)
    out["min_radius"] = round(out["min_radius"], 1)
    out["plug_clearance"] = round(out["plug_clearance"], 1)
    out["max_bend_at_crossing"] = round(out["max_bend_at_crossing"], 4)
    out["pass"] = not out["problems"]
    return out
