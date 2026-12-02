"""Turn a found dial into a face-on, upright view.

  1. a first affine guess maps the face ellipse to a circle
  2. in that view the hub is the thickest dark blob near the middle (distance transform)
  3. the hub and the rim give the exact perspective correction (geometry.rectifying_homography)
  4. the tick marks run round the scale except for one gap at the bottom; rotating that gap to the bottom
     makes the printed numbers upright

Dial units: hub at (0, 0), rim radius 1, y up. Canonical images are S x S pixels with the hub in the
middle and the rim at radius r0 pixels.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .geometry import affine_to_circle, apply, rectifying_homography, rotation

S, R0 = 640, 270.0
FLIP = np.diag([1.0, -1.0, 1.0])  # image y runs down; dial units run up


def to_pixels(r0: float = R0, size: int = S) -> np.ndarray:
    """Dial units (y up) -> canonical pixels (y down)."""
    return np.array([[r0, 0, size / 2], [0, -r0, size / 2], [0, 0, 1.0]])


def warp(rgb: np.ndarray, H_dial: np.ndarray, r0: float = R0, size: int = S) -> np.ndarray:
    M = to_pixels(r0, size) @ H_dial
    return cv2.warpPerspective(rgb, M, (size, size), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def face_level(gray: np.ndarray) -> float:
    """Typical brightness of the dial face in a canonical view (a ring just inside the rim)."""
    yy, xx = np.mgrid[0:gray.shape[0], 0:gray.shape[1]]
    r = np.hypot(xx - gray.shape[1] / 2, yy - gray.shape[0] / 2) / R0
    ring = gray[(r > 0.965) & (r < 0.985)]
    return float(np.percentile(ring, 75)) if ring.size else float(np.percentile(gray, 90))


def _hub_candidate(gray: np.ndarray, thr: float, close: bool):
    dark = (gray < thr).astype(np.uint8)
    yy, xx = np.mgrid[0:S, 0:S]
    dark &= (np.hypot(xx - S / 2, yy - S / 2) < 0.3 * R0).astype(np.uint8)
    if close:
        k = max(3, int(0.02 * R0) | 1)
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    cnts, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(dark)
    cv2.drawContours(filled, cnts, -1, 1, -1)
    if filled.sum() == 0:
        return None
    dt = cv2.distanceTransform(filled, cv2.DIST_L2, 5)
    v = float(dt.max())
    w, u = np.unravel_index(int(np.argmax(dt)), dt.shape)
    sel = dt >= 0.7 * v  # centre of the widest part
    _, lab = cv2.connectedComponents(sel.astype(np.uint8))
    ys, xs = np.nonzero(lab == lab[w, u])
    return v, float(xs.mean()), float(ys.mean())


def find_hub(rgb: np.ndarray, H_dial: np.ndarray) -> tuple[float, float] | None:
    """The hub is the widest dark blob near the middle (its inscribed circle, by distance transform).
    Glare can turn it from black to grey, so a strict and a loose darkness threshold are both tried; the
    one whose widest blob is closest to a hub's size (about 0.078 radii) wins."""
    c = warp(rgb, H_dial)
    gray = cv2.cvtColor(c, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lvl = face_level(gray)
    cands = []
    for thr, close in ((0.62 * lvl, False), (0.62 * lvl, True), (0.84 * lvl, True)):
        cand = _hub_candidate(gray, thr, close)
        if cand is not None and cand[0] >= 0.03 * R0:
            cands.append(cand)
    if not cands:
        return None
    v, pu, pv = min(cands, key=lambda c: abs(c[0] - 0.075 * R0))
    inv = np.linalg.inv(to_pixels() @ H_dial)
    p = apply(inv, [[pu, pv]])[0]
    return float(p[0]), float(p[1])


def tick_gap(rgb: np.ndarray, H_dial: np.ndarray, band=(0.8, 0.965)) -> tuple[float, float, np.ndarray]:
    """Centre and width (degrees, dial angles, y up) of the gap in the tick marks."""
    c = warp(rgb, H_dial)
    gray = cv2.cvtColor(c, cv2.COLOR_RGB2GRAY).astype(np.float32)
    lvl = face_level(gray)
    angs = np.arange(0.0, 360.0, 0.5)
    rs = np.linspace(band[0], band[1], 24)
    th = np.radians(angs)[:, None]
    mx = (S / 2 + R0 * rs[None, :] * np.cos(th)).astype(np.float32)
    my = (S / 2 - R0 * rs[None, :] * np.sin(th)).astype(np.float32)
    vals = cv2.remap(gray, mx, my, cv2.INTER_LINEAR)
    dark = np.clip((lvl - vals) / max(lvl, 1.0), 0, 1)
    pres = dark.max(axis=1)
    k = 12  # +-6 degrees: closes the spaces between ticks, never a 90-degree gap
    padded = np.r_[pres[-k:], pres, pres[:k]]
    filled = np.array([padded[i:i + 2 * k + 1].max() for i in range(len(pres))])
    low = filled < 0.22
    if low.all() or not low.any():
        return float("nan"), 0.0, filled
    start = int(np.argmin(low))  # a position inside a tick run
    best, cur, best_end = 0, 0, 0
    for i in range(1, len(low) + 1):
        j = (start + i) % len(low)
        if low[j]:
            cur += 1
            if cur > best:
                best, best_end = cur, j
        else:
            cur = 0
    width = best * 0.5
    centre = (best_end * 0.5 - (best - 1) * 0.25) % 360
    return centre, width, filled


def rectify(rgb: np.ndarray, face: dict) -> dict | None:
    """Exact face-on upright view of one dial. Returns H (image -> dial units) and diagnostics."""
    cx, cy = face["center"]
    a, b = face["axes"]
    H0 = FLIP @ affine_to_circle(cx, cy, a, b, face["angle"])
    hub = find_hub(rgb, H0)
    if hub is None:
        return None
    H1 = FLIP @ rectifying_homography(face["conic"], hub)
    hub2 = find_hub(rgb, H1)  # once more in the better view
    if hub2 is not None:
        H1 = FLIP @ rectifying_homography(face["conic"], hub2)
        hub = hub2
    gap_c, gap_w, _ = tick_gap(rgb, H1)
    if not math.isfinite(gap_c) or gap_w < 40:
        return None
    H = rotation(-90.0 - gap_c) @ H1
    return {"H": H / H[2, 2], "hub": hub, "gap_width": gap_w}
