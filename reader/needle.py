"""Find the pointers in a face-on dial view.

Every pointer is a straight line out of the hub. The scan sends rays from the hub every quarter degree and
measures how much of each ray (0.3 to 0.82 radii, clear of the hub and the tick marks) is pointer-coloured:
dark for the main needle, red for the drag (peak) pointer. The best ray is then refined to a tenth of a
degree: at 19 distances from the hub the darkness across the pointer is measured, its centre found, and
the median offset taken (a printed number next to the pointer cannot pull a median).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .rectify import R0, S


def _rays(img: np.ndarray, angs: np.ndarray, rs: np.ndarray) -> np.ndarray:
    th = np.radians(angs)[:, None]
    mx = (S / 2 + R0 * rs[None, :] * np.cos(th)).astype(np.float32)
    my = (S / 2 - R0 * rs[None, :] * np.sin(th)).astype(np.float32)
    return cv2.remap(img, mx, my, cv2.INTER_LINEAR)


def ink_maps(canon_rgb: np.ndarray, lvl: float) -> tuple[np.ndarray, np.ndarray]:
    """(dark weight, red weight) per pixel, 0..1."""
    f = canon_rgb.astype(np.float32)
    gray = cv2.cvtColor(canon_rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    dark = np.clip((0.6 * lvl - gray) / (0.35 * lvl), 0, 1)
    red = np.clip(np.minimum(f[..., 0] - f[..., 1] - 45, f[..., 0] - f[..., 2] - 35) / 50.0, 0, 1)
    red *= (f[..., 0] > 110)
    dark *= (1 - red)
    return dark, red


def scan(weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    angs = np.arange(0.0, 360.0, 0.25)
    rs = np.linspace(0.3, 0.82, 53)
    v = _rays(weight, angs, rs)
    return angs, (v > 0.5).mean(axis=1)


def refine(weight: np.ndarray, angle: float) -> tuple[float, float]:
    """Sub-degree angle of a pointer near `angle`, and the spread of the estimates (degrees)."""
    a = math.radians(angle)
    u = np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)])
    offs = []
    s = np.linspace(-0.045, 0.045, 37)
    for r in np.linspace(0.35, 0.8, 19):
        pts = r * u[None, :] + s[:, None] * n[None, :]
        mx = (S / 2 + R0 * pts[:, 0]).astype(np.float32)[None, :]
        my = (S / 2 - R0 * pts[:, 1]).astype(np.float32)[None, :]
        w = cv2.remap(weight, mx, my, cv2.INTER_LINEAR)[0]
        if w.sum() < 1.0:
            continue
        offs.append(math.degrees(math.atan2(float((w * s).sum() / w.sum()), r)))
    if len(offs) < 5:
        return angle, 9.0
    offs = np.array(offs)
    med = float(np.median(offs))
    return (angle + med) % 360, float(np.median(np.abs(offs - med)) * 1.4826)


def find_pointer(weight: np.ndarray, min_cover: float = 0.55) -> dict | None:
    angs, cov = scan(weight)
    i = int(np.argmax(cov))
    if cov[i] < min_cover:
        return None
    best = float(cov[i])
    near = np.abs((angs - angs[i] + 180) % 360 - 180) <= 3
    plateau = near & (cov >= best - 0.05)
    a0 = float(np.degrees(np.arctan2(np.sin(np.radians(angs[plateau])).mean(),
                                     np.cos(np.radians(angs[plateau])).mean())) % 360)
    ang, spread = refine(weight, a0)
    # a second pointer of the same colour elsewhere would make the reading ambiguous
    far = np.abs((angs - ang + 180) % 360 - 180) > 8
    rival = float(cov[far].max()) if far.any() else 0.0
    return {"angle": ang, "cover": best, "spread_deg": spread, "rival_cover": rival}
