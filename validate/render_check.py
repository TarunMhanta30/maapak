"""Does the PNG show what the data says? Checked with a second, independent rasteriser (OpenCV).

From the data alone we draw an ID map (each cord a solid line of its own id, in drawing order, no
anti-aliasing). Then, against the real PNG:
  colour_match     on the centre line of each cord, where the ID map says that cord is on top, the PNG
                   pixel has that cord's colour (it is the right cord, in the right place, uncovered)
  visible_share    most of every cord is visible (only crossings hide it)
  plugs_visible    both plugs and boots of every cord are on top of everything else
  max_hidden_run   no cord is hidden for longer than a crossing can explain
"""
from __future__ import annotations

import cv2
import numpy as np

from gen.families.rack.layout import BOOT_LEN, EXIT, H, W
from gen.families.rack.vocab import PALETTE_DOC, PALETTE_FIELD
from gen.geometry import sample_path

CABLE_W = 9
OCCLUDE_W = 12        # body + outline: what a cord on top actually hides


def _rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


def id_map(data: dict) -> np.ndarray:
    img = np.zeros((H, W), dtype=np.uint16)
    for idx, c in enumerate(sorted(data["scene"]["cables"], key=lambda c: c["z"]), 1):
        pts = np.round(sample_path(c["ctrl"], 1.5) * 16).astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(img, [pts], False, int(idx), thickness=OCCLUDE_W, lineType=cv2.LINE_8, shift=4)
    return img


def check_render(data: dict, rgb: np.ndarray) -> dict:
    pal = PALETTE_FIELD if data["style"] == "field" else PALETTE_DOC
    names = list(pal)
    bodies = np.stack([_rgb(v[0]) for v in pal.values()])
    k7 = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    ids = id_map(data)
    order = sorted(data["scene"]["cables"], key=lambda c: c["z"])
    ports = {f"{p['device']}:{p['name']}": p for d in data["scene"]["devices"] for p in d["ports"]}
    img = rgb[..., :3].astype(np.float32)
    per = {}
    problems = []
    for idx, c in enumerate(order, 1):
        pts = sample_path(c["ctrl"], 2.0)
        xi = np.clip(np.round(pts[:, 0]).astype(int), 0, W - 1)
        yi = np.clip(np.round(pts[:, 1]).astype(int), 0, H - 1)
        on_top = ids[yi, xi] == idx
        # colour of the PNG on the visible centre line, away from any other cord (interior points only):
        # the 3x3 median there must be closest to this cord's body colour
        interior = cv2.erode((ids == idx).astype(np.uint8), k7)
        s_ = np.arange(len(pts)) * 2.0
        away = (s_ > BOOT_LEN + 4) & (s_ < s_[-1] - BOOT_LEN - 4)          # plugs and boots are drawn over
        vis = np.where((interior[yi, xi] > 0) & away)[0]
        if len(vis):
            med = np.stack([np.median(img[max(0, y - 1):y + 2, max(0, x - 1):x + 2].reshape(-1, 3), axis=0)
                            for x, y in zip(xi[vis], yi[vis])])
            d = np.linalg.norm(med[:, None, :] - bodies[None], axis=-1)
            colour_match = float((d.argmin(axis=1) == names.index(c["color"])).mean())
        else:
            colour_match = 0.0
        # longest hidden stretch along the centre line (outside the boots)
        s = np.arange(len(pts)) * 2.0
        inner = (s > BOOT_LEN) & (s < s[-1] - BOOT_LEN)
        hidden = (~on_top) & inner
        run = best = 0
        for h in hidden:
            run = run + 1 if h else 0
            best = max(best, run)
        # plugs: the boot region of each end belongs to this cord in the ID map
        plug_ok = True
        for key in (c["a"], c["b"]):
            p = ports[key]
            ex, ey = EXIT[p["exit"]]
            for t in np.linspace(8, BOOT_LEN, 6):
                x, y = int(round(p["x"] + ex * t)), int(round(p["y"] + ey * t))
                if ids[y, x] != idx:
                    plug_ok = False
        per[c["id"]] = {"colour_match": round(colour_match, 3), "visible_share": round(float(on_top.mean()), 3),
                        "max_hidden_run_px": int(best * 2), "plugs_visible": plug_ok}
        if colour_match < 0.98:
            problems.append(f"{c['id']}: only {colour_match:.0%} of its visible centre line has its colour")
        if on_top.mean() < 0.6:
            problems.append(f"{c['id']}: only {on_top.mean():.0%} visible")
        if best * 2 > 60:          # one crossing at 30 deg hides ~24 px; two in a row at most ~55
            problems.append(f"{c['id']}: hidden for {best * 2} px in one stretch")
        if not plug_ok:
            problems.append(f"{c['id']}: a plug or boot is covered")
    worst = min((v["colour_match"] for v in per.values()), default=0.0)
    return {"pass": not problems, "problems": problems, "worst_colour_match": worst,
            "max_hidden_run_px": max((v["max_hidden_run_px"] for v in per.values()), default=0), "per_cord": per}
