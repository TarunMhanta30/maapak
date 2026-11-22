"""Cable geometry: piecewise cubic Bezier paths, dense sampling, crossings and proximity.

A cable is stored as a flat list of Bezier control points ``[p0, c1, c2, p1, c3, c4, p2, ...]``
(3n + 1 points, n cubic segments). The renderer draws exactly this path, and every check samples it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

Point = tuple[float, float]


def r2(x: float) -> float:
    """Round to 0.01 px so the stored data is platform-independent."""
    return float(round(x, 2))


def rpt(p) -> list[float]:
    return [r2(p[0]), r2(p[1])]


def hermite_to_bezier(p0, m0, p1, m1):
    """Control points of the cubic with end points p0, p1 and end tangents m0, m1."""
    p0, m0, p1, m1 = (np.asarray(v, float) for v in (p0, m0, p1, m1))
    return [p0, p0 + m0 / 3.0, p1 - m1 / 3.0, p1]


def straight_bezier(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return [a, a + (b - a) / 3.0, a + 2 * (b - a) / 3.0, b]


def join_segments(segments: list[list[np.ndarray]]) -> list[list[float]]:
    """Concatenate cubic segments (each 4 points) into one flat control list, rounded."""
    out = [rpt(segments[0][0])]
    for seg in segments:
        out.extend(rpt(p) for p in seg[1:])
    return out


def segments_of(ctrl) -> list[np.ndarray]:
    c = np.asarray(ctrl, float)
    n = (len(c) - 1) // 3
    return [c[3 * i: 3 * i + 4] for i in range(n)]


def _eval_cubic(seg: np.ndarray, t: np.ndarray) -> np.ndarray:
    t = t[:, None]
    mt = 1 - t
    return (mt ** 3) * seg[0] + 3 * (mt ** 2) * t * seg[1] + 3 * mt * (t ** 2) * seg[2] + (t ** 3) * seg[3]


def sample_path(ctrl, spacing: float = 2.0) -> np.ndarray:
    """Points along the path at (almost) uniform arc-length spacing."""
    pts = []
    for seg in segments_of(ctrl):
        approx = np.sum(np.linalg.norm(np.diff(seg, axis=0), axis=1))
        n = max(8, int(approx / 0.5))
        t = np.linspace(0.0, 1.0, n)
        p = _eval_cubic(seg, t)
        if pts:
            p = p[1:]
        pts.append(p)
    dense = np.vstack(pts)
    d = np.linalg.norm(np.diff(dense, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    total = s[-1]
    if total <= 0:
        return dense[:1]
    m = max(2, int(math.ceil(total / spacing)) + 1)
    targets = np.linspace(0.0, total, m)
    x = np.interp(targets, s, dense[:, 0])
    y = np.interp(targets, s, dense[:, 1])
    return np.stack([x, y], axis=1)


def tangents(poly: np.ndarray) -> np.ndarray:
    g = np.gradient(poly, axis=0)
    n = np.linalg.norm(g, axis=1, keepdims=True)
    n[n == 0] = 1
    return g / n


def path_length(poly: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(poly, axis=0), axis=1)))


def angle_between(t1: np.ndarray, t2: np.ndarray) -> np.ndarray:
    """Unsigned angle in degrees between line directions (0..90, direction sign ignored)."""
    c = np.abs(np.sum(t1 * t2, axis=-1))
    return np.degrees(np.arccos(np.clip(c, 0.0, 1.0)))


@dataclass
class Crossing:
    i: int          # index into poly A where the crossing happens
    j: int          # index into poly B
    point: tuple[float, float]
    angle: float    # degrees, 0..90


def find_crossings(a: np.ndarray, b: np.ndarray, tree_b: cKDTree | None = None, spacing: float = 2.0) -> list[Crossing]:
    """Proper intersections of polyline a with polyline b (segment-level test)."""
    if tree_b is None:
        tree_b = cKDTree(b)
    ta, tb = tangents(a), tangents(b)
    near = tree_b.query_ball_point(a[:-1], r=spacing * 1.6)
    hits: list[Crossing] = []
    for i, js in enumerate(near):
        if not js:
            continue
        p, q = a[i], a[i + 1]
        for j in js:
            if j >= len(b) - 1:
                continue
            r_, s_ = b[j], b[j + 1]
            pt = _seg_intersect(p, q, r_, s_)
            if pt is not None:
                hits.append(Crossing(i, j, (float(pt[0]), float(pt[1])), float(angle_between(ta[i], tb[j]))))
    # merge duplicates (one physical crossing can hit two neighbouring segments)
    merged: list[Crossing] = []
    for h in sorted(hits, key=lambda c: c.i):
        if merged and abs(h.i - merged[-1].i) <= 3 and math.dist(h.point, merged[-1].point) < 4:
            continue
        merged.append(h)
    return merged


def _seg_intersect(p, q, r, s):
    d1 = q - p
    d2 = s - r
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-12:
        return None
    w = r - p
    t = (w[0] * d2[1] - w[1] * d2[0]) / den
    u = (w[0] * d1[1] - w[1] * d1[0]) / den
    if 0.0 <= t < 1.0 and 0.0 <= u < 1.0:
        return p + t * d1
    return None


def point_segment_distance(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    ab = b - a
    t = float(np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-12), 0.0, 1.0))
    return float(np.linalg.norm(p - (a + t * ab)))
