"""Find the dial faces in a photo.

A dial face is a bright, round region with a dark rim around it (the inner edge of the case). Local
thresholding (each pixel against its neighbourhood) removes uneven light; every bright region is filled
and compared with the ellipse that fits its outline. Round regions that match their ellipse closely and
are not too elongated (a dial tilted by up to about 45 degrees) are kept as faces.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .geometry import ellipse_to_conic


def _robust_fit(cnt: np.ndarray):
    pts = cnt.reshape(-1, 2).astype(np.float64)
    if len(pts) < 20:
        return None
    e = cv2.fitEllipse(pts.astype(np.float32))
    for _ in range(2):  # drop outline points pulled inward by notches, refit
        (cx, cy), (MA, ma), ang = e
        a, b = MA / 2, ma / 2
        t = math.radians(ang)
        d = pts - [cx, cy]
        u = d[:, 0] * math.cos(t) + d[:, 1] * math.sin(t)
        v = -d[:, 0] * math.sin(t) + d[:, 1] * math.cos(t)
        r = np.sqrt((u / a) ** 2 + (v / b) ** 2)
        keep = r > 0.985
        if keep.sum() < 20 or keep.all():
            break
        e = cv2.fitEllipse(pts[keep].astype(np.float32))
    return e


def find_faces(rgb: np.ndarray, max_faces: int = 6) -> list[dict]:
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(gray, (0, 0), 1.5)
    bs = int(0.05 * min(h, w)) | 1
    bright = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, bs, 4)
    bright = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=4)
    min_r = 0.06 * min(h, w)
    bright_level = float(np.percentile(g, 97))
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if min(bw, bh) < 2 * min_r or x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
            continue
        comp = (lab[y:y + bh, x:x + bw] == i).astype(np.uint8)
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        e = _robust_fit(cnt)
        if e is None:
            continue
        (cx, cy), (MA, ma), ang = e
        a, b = max(MA, ma) / 2, min(MA, ma) / 2
        if b < min_r or a / b > 1.45:
            continue
        solid = np.zeros_like(comp)
        cv2.drawContours(solid, [cnt], -1, 1, -1)
        ell = np.zeros_like(comp)
        cv2.ellipse(ell, ((cx, cy), (MA, ma), ang), 1, -1)
        inter = float((solid & ell).sum())
        union = float((solid | ell).sum())
        iou = inter / union if union else 0.0
        if iou < 0.93:
            continue
        if float(np.mean(g[y:y + bh, x:x + bw][comp > 0])) < 0.72 * bright_level:
            continue  # a dark case band that is only brighter than its neighbours
        gx, gy = cx + x, cy + y
        out.append({"center": (gx, gy), "axes": (MA / 2, ma / 2), "angle": ang, "iou": iou,
                    "conic": ellipse_to_conic(gx, gy, MA / 2, ma / 2, ang), "size": math.sqrt(a * b)})
    # a bright band of the metal case is a round region around the face: keep the innermost of
    # concentric candidates, then drop anything else inside a kept face
    out.sort(key=lambda f: f["size"])
    kept = []
    for f in out:
        inner = [k for k in kept if math.hypot(f["center"][0] - k["center"][0],
                                                f["center"][1] - k["center"][1]) < f["size"]]
        if inner:
            continue
        kept.append(f)
    kept.sort(key=lambda f: -f["size"])
    return kept[:max_faces]
