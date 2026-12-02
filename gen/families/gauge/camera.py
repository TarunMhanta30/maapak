"""The camera: a pinhole camera looking at the flat instrument panel from an angle.

Everything in a scene is drawn on a flat plane (x right, y up, one unit = one dial radius). The camera
tilts that plane (pitch about x, yaw about y), rolls the picture a little, and projects it. A plane seen
through a pinhole camera maps to the image by one 3x3 homography H, so every point, tick, letter and
needle of the scene goes through the same exact transform: a circular dial becomes an ellipse, labels
foreshorten, and nothing is resampled or blurred by the tilt itself.
"""
from __future__ import annotations

import math

import numpy as np


def rotation(pitch_deg: float, yaw_deg: float, roll_deg: float) -> np.ndarray:
    p, y, r = (math.radians(v) for v in (pitch_deg, yaw_deg, roll_deg))
    rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return rz @ rx @ ry


def tilt_deg(pitch_deg: float, yaw_deg: float) -> float:
    """Angle between the panel's normal and the camera's viewing axis."""
    n = rotation(pitch_deg, yaw_deg, 0.0) @ np.array([0.0, 0.0, 1.0])
    return math.degrees(math.acos(min(1.0, abs(n[2]))))


def project(H, pts) -> np.ndarray:
    """Plane points (N, 2) -> image pixels (N, 2)."""
    H = np.asarray(H, dtype=float).reshape(3, 3)
    p = np.asarray(pts, dtype=float).reshape(-1, 2)
    q = np.c_[p, np.ones(len(p))] @ H.T
    return q[:, :2] / q[:, 2:3]


def unproject(H, pix) -> np.ndarray:
    """Image pixels (N, 2) -> plane points (N, 2)."""
    return project(np.linalg.inv(np.asarray(H, dtype=float).reshape(3, 3)), pix)


def homography(cam: dict, content: np.ndarray, canvas_w: int, canvas_h: int) -> list[float]:
    """H for a camera {pitch, yaw, roll, dist, fill, cx, cy}. The content points (plane coordinates of
    everything that must be in the picture) are fitted to `fill` of the canvas, centred at (cx, cy),
    given as fractions of the free margin (0.5 = centred)."""
    R = rotation(cam["pitch"], cam["yaw"], cam["roll"])
    t = np.array([0.0, 0.0, cam["dist"]])
    M = np.array([[1.0, 0, 0], [0, -1.0, 0], [0, 0, 1.0]]) @ np.c_[R[:, 0], R[:, 1], t]
    q = project(M, content)
    lo, hi = q.min(axis=0), q.max(axis=0)
    bw, bh = hi - lo
    s = cam["fill"] * min(canvas_w / bw, canvas_h / bh)
    free_x, free_y = canvas_w - s * bw, canvas_h - s * bh
    tx = free_x * cam["cx"] - s * lo[0]
    ty = free_y * cam["cy"] - s * lo[1]
    H = np.array([[s, 0, tx], [0, s, ty], [0, 0, 1.0]]) @ M
    H = H / H[2, 2]
    return [float(v) for v in H.ravel()]


def local_scale(H, pt, du: float = 1e-3) -> float:
    """Pixels per plane unit around a point (geometric mean of the two directions)."""
    p = np.asarray(pt, dtype=float)
    a = project(H, [p, p + [du, 0], p + [0, du]])
    sx = np.linalg.norm(a[1] - a[0]) / du
    sy = np.linalg.norm(a[2] - a[0]) / du
    return math.sqrt(sx * sy)
