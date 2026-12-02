"""Render matches data: on the clean render (no glare, blur or noise), find each pointer in the pixels and
compare it with the data. For every pointer the check scans angles 15 degrees either side of where the
data puts it, and measures how much of the ray from 0.45 to 0.78 radii is pointer-coloured. The best angle
must be within 1 degree of the data, and at least 90% of that ray must be pointer-coloured.
"""
from __future__ import annotations

import math

import numpy as np

from gen.families.gauge import camera as C


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], dtype=float)


def _sample(img: np.ndarray, pix: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x = np.clip(np.rint(pix[:, 0] - 0.5).astype(int), 0, w - 1)
    y = np.clip(np.rint(pix[:, 1] - 0.5).astype(int), 0, h - 1)
    return img[y, x].astype(float)


def _match(cols: np.ndarray, target: np.ndarray, kind: str) -> np.ndarray:
    if kind == "peak":
        return (cols[:, 0] > 120) & (cols[:, 0] - cols[:, 1] > 60) & (cols[:, 0] - cols[:, 2] > 50)
    return np.linalg.norm(cols - target, axis=1) < 70


def check_render(data: dict, clean: np.ndarray) -> dict:
    sc = data["scene"]
    probs, found = [], []
    radii = np.linspace(0.45, 0.78, 40)
    for g in sc["gauges"]:
        c, R = np.asarray(g["center"], dtype=float), g["R"]
        for nd in g["needles"]:
            target = _hex(nd["color"])
            offs = np.arange(-15.0, 15.001, 0.25)
            cov = []
            for da in offs:
                a = math.radians(nd["angle"] + da)
                pts = c + np.outer(radii * R, [math.cos(a), math.sin(a)])
                cov.append(float(np.mean(_match(_sample(clean, C.project(sc["H"], pts)), target, nd["kind"]))))
            cov = np.array(cov)
            best_f = float(cov.max())
            best_a = float(np.mean(offs[cov >= best_f - 0.025]))  # centre of the pointer's plateau
            found.append({"gauge": g["id"], "pointer": nd["kind"], "offset_deg": best_a, "coverage": round(best_f, 3)})
            if best_f < 0.9:
                probs.append(f"{g['id']} {nd['kind']} pointer not found where the data puts it "
                             f"(best coverage {best_f:.2f})")
            elif abs(best_a) > 1.0:
                probs.append(f"{g['id']} {nd['kind']} pointer drawn {best_a:+.2f} deg away from the data")
    return {"pass": not probs, "problems": probs, "pointers": found}
