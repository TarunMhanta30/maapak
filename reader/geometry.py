"""Conics and the exact perspective correction of a round dial.

A round dial photographed at an angle is an ellipse in the image, but the ellipse's centre is not the
dial's centre (perspective shifts it). Fitting a circle to the ellipse with an affine map leaves a few
degrees of angular error near the rim, which is more than a tick on a fine scale. MAAPAK removes it
exactly with projective geometry:

  1. the image of the dial's centre c (the needle hub) and the image of its rim (conic C) give the
     vanishing line of the dial's plane: the polar of c with respect to C, l = C c
  2. a homography that sends l to infinity makes the view affine (parallel lines stay parallel)
  3. in that view the rim is an ellipse centred on the hub, and one affine map turns it into a circle

The result is the dial as seen face-on, up to a rotation, which the gap in the tick marks fixes later.
"""
from __future__ import annotations

import math

import numpy as np


def ellipse_to_conic(cx, cy, a, b, theta_deg) -> np.ndarray:
    """Conic matrix of an ellipse with semi-axes a, b, rotated by theta (x^T C x = 0 on the ellipse)."""
    t = math.radians(theta_deg)
    c, s = math.cos(t), math.sin(t)
    R = np.array([[c, -s], [s, c]])
    D = np.diag([1 / a ** 2, 1 / b ** 2])
    A = R @ D @ R.T
    ctr = np.array([cx, cy])
    C = np.zeros((3, 3))
    C[:2, :2] = A
    C[:2, 2] = C[2, :2] = -A @ ctr
    C[2, 2] = ctr @ A @ ctr - 1
    return C


def conic_to_ellipse(C: np.ndarray):
    """(cx, cy, a, b, theta_deg) of an ellipse conic."""
    C = C / -C[2, 2] if abs(C[2, 2]) > 1e-12 else C
    A = C[:2, :2]
    bvec = C[:2, 2]
    ctr = -np.linalg.solve(A, bvec)
    k = ctr @ A @ ctr - C[2, 2]
    w, V = np.linalg.eigh(A / k)
    if (w <= 0).any():
        raise ValueError("conic is not an ellipse")
    axes = 1 / np.sqrt(w)
    theta = math.degrees(math.atan2(V[1, 0], V[0, 0]))
    return float(ctr[0]), float(ctr[1]), float(axes[0]), float(axes[1]), theta


def affine_to_circle(cx, cy, a, b, theta_deg) -> np.ndarray:
    """3x3 affine map taking the ellipse to the unit circle at the origin (no reflection)."""
    t = math.radians(theta_deg)
    c, s = math.cos(t), math.sin(t)
    Rt = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])  # rotate ellipse axes onto x, y
    S = np.diag([1 / a, 1 / b, 1.0])
    T = np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1.0]])
    return S @ Rt @ T


def rectifying_homography(C: np.ndarray, hub) -> np.ndarray:
    """Homography from image pixels to the face-on dial: the hub goes to (0, 0), the rim to the unit circle."""
    cx, cy, a, b, th = conic_to_ellipse(C)
    N = np.array([[1 / a, 0, -cx / a], [0, 1 / a, -cy / a], [0, 0, 1.0]])  # normalise for conditioning
    Ninv = np.linalg.inv(N)
    Cn = Ninv.T @ C @ Ninv
    h = N @ np.array([hub[0], hub[1], 1.0])
    line = Cn @ h
    if abs(line[2]) < 1e-12:
        raise ValueError("vanishing line through the origin")
    line = line / line[2]
    Hp = np.array([[1, 0, 0], [0, 1, 0], [line[0], line[1], line[2]]])
    Hpi = np.linalg.inv(Hp)
    C1 = Hpi.T @ Cn @ Hpi
    e = conic_to_ellipse(C1)
    A = affine_to_circle(*e)
    H = A @ Hp @ N
    return H / H[2, 2]


def apply(H, pts) -> np.ndarray:
    p = np.asarray(pts, dtype=float).reshape(-1, 2)
    q = np.c_[p, np.ones(len(p))] @ np.asarray(H, dtype=float).T
    return q[:, :2] / q[:, 2:3]


def rotation(deg: float) -> np.ndarray:
    t = math.radians(deg)
    return np.array([[math.cos(t), -math.sin(t), 0], [math.sin(t), math.cos(t), 0], [0, 0, 1.0]])
