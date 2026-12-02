"""Read the printed numbers of a face-on dial and fit its scale.

  1. ink is split into dark and red (a second scale is usually printed in red)
  2. pointers, the hub and the comb of tick marks are removed; the rest is grouped into words
  3. Tesseract reads each word as a number (digits, point and minus only)
  4. RANSAC fits value = m * t + c, where t is the clockwise angle from the bottom gap; numbers that
     disagree with the line (misreads, "Cl. 1.6", "EN 837-1") are outliers
  5. each number that fits is snapped to the major tick it is printed against, measured to a tenth of a
     degree, and the line is fitted again: the scale is then as exact as the tick marks themselves
"""
from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import pytesseract
from PIL import Image

from .needle import refine
from .rectify import R0, S

NUM = re.compile(r"^-?\d+(\.\d+)?$")


def t_of(theta: float) -> float:
    """Clockwise angle from the bottom of the dial (the gap), 0..360."""
    return (270.0 - theta) % 360.0


def theta_of(t: float) -> float:
    return (270.0 - t) % 360.0


def _dial_xy(u, v):
    return (u - S / 2) / R0, (S / 2 - v) / R0


def _words(mask: np.ndarray) -> list[dict]:
    n, lab, st, cen = cv2.connectedComponentsWithStats(mask, connectivity=8)
    glyphs = []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        if a < 6 or h > 0.24 * R0 or w > 0.3 * R0:
            continue
        glyphs.append([x, y, x + w, y + h])
    glyphs.sort(key=lambda b: b[0])
    words = []
    for g in glyphs:
        gh = g[3] - g[1]
        for wd in words:
            wh = wd[3] - wd[1]
            ov = min(g[3], wd[3]) - max(g[1], wd[1])
            gap = g[0] - wd[2]
            small = gh < 0.45 * wh  # a minus sign or a point
            if gap < 0.55 * max(gh, wh) and gap > -0.5 * wh and (ov > 0.45 * min(gh, wh) or small and
                                                                 g[1] >= wd[1] - 0.2 * wh and g[3] <= wd[3] + 0.2 * wh):
                wd[0], wd[1] = min(wd[0], g[0]), min(wd[1], g[1])
                wd[2], wd[3] = max(wd[2], g[2]), max(wd[3], g[3])
                break
        else:
            words.append(list(g))
    out = []
    for x0, y0, x1, y1 in words:
        h = y1 - y0
        if h < 0.035 * R0 or h > 0.2 * R0:
            continue
        out.append({"box": (x0, y0, x1, y1)})
    return out


def _ocr_number(gray: np.ndarray, box) -> float | None:
    x0, y0, x1, y1 = box
    h = y1 - y0
    p = int(0.35 * h) + 2
    crop = gray[max(0, y0 - p):y1 + p, max(0, x0 - p):x1 + p]
    if crop.size == 0:
        return None
    k = 56.0 / max(h, 1)
    crop = cv2.resize(crop, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 14, 14, 14, 14, cv2.BORDER_REPLICATE)
    _, binv = cv2.threshold(crop, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for img in (binv, crop):
        for psm in (7, 8):
            t = pytesseract.image_to_string(Image.fromarray(img),
                                            config=f"--psm {psm} -c tessedit_char_whitelist=0123456789.-").strip()
            t = t.replace(" ", "")
            if NUM.match(t):
                return float(t)
    return None


def read_words(canon_rgb: np.ndarray, ink: np.ndarray, pointers: list[float], red: bool) -> list[dict]:
    """Numbers printed in one ink colour: value, dial angle, radius."""
    m = (ink > 0.45).astype(np.uint8)
    yy, xx = np.mgrid[0:S, 0:S]
    r = np.hypot(xx - S / 2, yy - S / 2) / R0
    m[(r < 0.12) | (r > 0.9)] = 0
    for ang in pointers:  # remove pointers
        a = math.radians(ang)
        p0 = (int(S / 2 - 0.28 * R0 * math.cos(a)), int(S / 2 + 0.28 * R0 * math.sin(a)))
        p1 = (int(S / 2 + 0.97 * R0 * math.cos(a)), int(S / 2 - 0.97 * R0 * math.sin(a)))
        cv2.line(m, p0, p1, 0, int(0.075 * R0))
    gray = cv2.cvtColor(canon_rgb, cv2.COLOR_RGB2GRAY)
    if red:  # read red ink as dark on white
        gray = (255 - (ink * 255)).astype(np.uint8)
    out = []
    words = _words(m)
    with ThreadPoolExecutor(max_workers=6) as ex:  # each Tesseract call is its own process
        values = list(ex.map(lambda w: _ocr_number(gray, w["box"]), words))
    for w, v in zip(words, values):
        x0, y0, x1, y1 = w["box"]
        if v is None:
            continue
        cx, cy = _dial_xy((x0 + x1) / 2, (y0 + y1) / 2)
        out.append({"value": v, "theta": math.degrees(math.atan2(cy, cx)) % 360, "r": math.hypot(cx, cy),
                    "h": (y1 - y0) / R0, "box": w["box"]})
    return out


def _fit(ts, vs):
    A = np.c_[ts, np.ones(len(ts))]
    (m, c), *_ = np.linalg.lstsq(A, vs, rcond=None)
    return float(m), float(c)


def ransac(words: list[dict], tol_deg: float = 2.5) -> dict | None:
    """Best straight line through (angle, value). Each printed value counts once (a stray mark read as a
    digit can repeat a number); the copy nearest the line is kept, and words off the ring are dropped."""
    ts = np.array([t_of(w["theta"]) for w in words])
    vs = np.array([w["value"] for w in words])
    rs = np.array([w["r"] for w in words])
    best = None
    for i in range(len(words)):
        for j in range(len(words)):
            if abs(ts[j] - ts[i]) < 8 or ts[j] <= ts[i] or vs[j] <= vs[i]:
                continue
            m = (vs[j] - vs[i]) / (ts[j] - ts[i])
            c = vs[i] - m * ts[i]
            res = np.abs(ts - (vs - c) / m)
            inl = res < tol_deg
            uniq = len(set(vs[inl]))
            score = (uniq, -float(res[inl].sum()))
            if best is None or score > best[0]:
                best = (score, inl, res)
    if best is None or best[0][0] < 3:
        return None
    _, inl, res = best
    keep = {}
    for k in np.nonzero(inl)[0]:  # one word per value: the one closest to the line
        v = vs[k]
        if v not in keep or res[k] < res[keep[v]]:
            keep[v] = k
    idx = np.array(sorted(keep.values()))
    r_med = float(np.median(rs[idx]))
    idx = idx[np.abs(rs[idx] - r_med) <= 0.1]
    if len(idx) < 3:
        return None
    m, c = _fit(ts[idx], vs[idx])
    if m <= 0:
        return None
    sel = set(idx.tolist())
    return {"m": m, "c": c, "inliers": [words[k] for k in idx],
            "outliers": [w for k, w in enumerate(words) if k not in sel]}


def snap_to_ticks(weight: np.ndarray, fit: dict, band: tuple[float, float]) -> dict:
    """Move each fitted number onto the angle of the major tick it labels; refit."""
    pts = []
    for w in fit["inliers"]:
        th = theta_of((w["value"] - fit["c"]) / fit["m"])
        ang, spread = refine_tick(weight, th, band)
        w["tick_theta"] = ang
        if ang is not None and abs((ang - th + 180) % 360 - 180) < 2.5:
            pts.append((t_of(ang), w["value"]))
    if len(pts) >= 3:
        ts, vs = np.array(pts).T
        m, c = _fit(ts, vs)
        res = ts - (vs - c) / m
        fit.update({"m": m, "c": c, "snapped": len(pts), "resid_deg": float(np.sqrt(np.mean(res ** 2)))})
    else:
        ts = np.array([t_of(w["theta"]) for w in fit["inliers"]])
        vs = np.array([w["value"] for w in fit["inliers"]])
        res = ts - (vs - fit["c"]) / fit["m"]
        fit.update({"snapped": 0, "resid_deg": float(np.sqrt(np.mean(res ** 2)))})
    return fit


def refine_tick(weight: np.ndarray, theta: float, band: tuple[float, float]):
    """Angle of the strongest radial stroke within 3 degrees of theta, inside a radius band."""
    angs = np.arange(theta - 3.0, theta + 3.001, 0.1)
    rs = np.linspace(band[0], band[1], 16)
    th = np.radians(angs)[:, None]
    mx = (S / 2 + R0 * rs[None, :] * np.cos(th)).astype(np.float32)
    my = (S / 2 - R0 * rs[None, :] * np.sin(th)).astype(np.float32)
    cov = (cv2.remap(weight, mx, my, cv2.INTER_LINEAR) > 0.5).mean(axis=1)
    if cov.max() < 0.5:
        return None, 9.0
    sel = cov >= cov.max() - 0.03
    a0 = float(np.mean(angs[sel]))
    # centroid across the tick at a few radii
    a = math.radians(a0)
    u = np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)])
    s = np.linspace(-0.02, 0.02, 41)
    offs = []
    for r in np.linspace(band[0], band[1], 9):
        p = r * u[None, :] + s[:, None] * n[None, :]
        mxx = (S / 2 + R0 * p[:, 0]).astype(np.float32)[None, :]
        myy = (S / 2 - R0 * p[:, 1]).astype(np.float32)[None, :]
        wv = cv2.remap(weight, mxx, myy, cv2.INTER_LINEAR)[0]
        if wv.sum() > 0.5:
            offs.append(math.degrees(math.atan2(float((wv * s).sum() / wv.sum()), r)))
    if len(offs) < 3:
        return a0, 9.0
    return (a0 + float(np.median(offs))) % 360, float(np.std(offs))


def major_band(words: list[dict], weight: np.ndarray, fit: dict) -> tuple[float, float]:
    """The radial band where only major ticks are drawn, found from the ring the numbers sit on."""
    r_lab = float(np.median([w["r"] for w in fit["inliers"]]))
    # sample radial darkness along the label angles, outward (dark scale) or inward (inner red scale)
    prof_r = np.linspace(0.3, 0.99, 139)
    hits = []
    for w in fit["inliers"]:
        th = math.radians(theta_of((w["value"] - fit["c"]) / fit["m"]))
        mx = (S / 2 + R0 * prof_r * math.cos(th)).astype(np.float32)[None, :]
        my = (S / 2 - R0 * prof_r * math.sin(th)).astype(np.float32)[None, :]
        hits.append(cv2.remap(weight, mx, my, cv2.INTER_LINEAR)[0] > 0.5)
    on = np.mean(hits, axis=0) > 0.6
    # the tick is the longest run of ink beyond the label ring (outside for outer scales, inside for inner)
    outer = [(i, r) for i, r in enumerate(prof_r) if r > r_lab + 0.06 and on[i]]
    inner = [(i, r) for i, r in enumerate(prof_r) if r < r_lab - 0.06 and on[i]]
    seg = outer if len(outer) >= len(inner) else inner
    if len(seg) < 3:
        return (0.82, 0.92)
    rs = [r for _, r in seg]
    lo, hi = min(rs), max(rs)
    if seg is outer:  # majors start further in than the other ticks: use their inner half
        return (lo, lo + 0.45 * (hi - lo))
    return (hi - 0.45 * (hi - lo), hi)
