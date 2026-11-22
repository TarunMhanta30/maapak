"""Cable router: places one cable at a time and accepts it only if it keeps the picture fair to a human.

Rules a placed cable must keep (they are what makes a careful person able to follow every cable):
  * crossings: wherever two cables come closer than ``close``, their directions differ by >= min_angle,
    so every crossing is a clear X and no two cables run side by side or merge;
  * plugs: no cable passes within ``plug_clear`` of another cable's plug or boot, so each cable's start
    and end are visible and no cable seems to end in a port it only passes over;
  * labels: no cable covers a printed port number, a device label or an info card;
  * shape: no self-crossing loop, no kink tighter than ``min_radius``, nothing leaves the rack.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

from ...geometry import (angle_between, hermite_to_bezier, join_segments, sample_path, straight_bezier,
                         tangents)
from ...rng import StableRNG
from .layout import BOOT_LEN, EXIT, Port

SPACING = 2.0


@dataclass
class RouteRules:
    width: float = 9.0             # cable body width in px
    min_angle: float = 30.0        # degrees, at every close approach between two cables
    close: float = 17.0            # px, centre-to-centre distance that counts as "touching"
    plug_clear: float = 19.0       # px, clearance from other cables' plugs and boots
    label_pad: float = 3.0
    min_radius: float = 30.0       # px, tightest allowed bend (a real Cat6 cord cannot kink)
    straight_radius: float = 80.0  # px, both cords must be this straight near a crossing ...
    straight_window: float = 20.0  # px, ... within this distance of it (a clean X, no bend at the crossing)
    bounds: tuple[float, float, float, float] = (106.0, 76.0, 1230.0, 1066.0)


@dataclass
class Placed:
    cid: str
    a: Port
    b: Port
    ctrl: list
    poly: np.ndarray
    tan: np.ndarray
    boot_mask: np.ndarray          # True on the boot parts of the polyline
    bend: np.ndarray               # max curvature (1/px) within straight_window of each point


def windowed_bend(tan: np.ndarray, window_px: float) -> np.ndarray:
    ang = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0]))
    k = np.abs(np.diff(ang)) / SPACING
    k = np.concatenate([k, k[-1:]]) if len(k) else np.zeros(len(tan))
    w = max(1, int(window_px / SPACING))
    out = np.empty_like(k)
    for i in range(len(k)):
        out[i] = k[max(0, i - w): i + w + 1].max()
    return out


@dataclass
class Router:
    rules: RouteRules
    occupied: list[Port]
    obstacles: list[tuple[float, float, float, float]]
    placed: list[Placed] = field(default_factory=list)
    rejections: dict = field(default_factory=dict)

    def __post_init__(self):
        self._rebuild()

    def _rebuild(self):
        if self.placed:
            self._pts = np.vstack([p.poly for p in self.placed])
            self._tan = np.vstack([p.tan for p in self.placed])
            self._bend = np.concatenate([p.bend for p in self.placed])
            self._boot = np.concatenate([p.boot_mask for p in self.placed])
            self._tree = cKDTree(self._pts)
            boot_pts = self._pts[self._boot]
            self._boot_tree = cKDTree(boot_pts) if len(boot_pts) else None
        else:
            self._pts = np.zeros((0, 2))
            self._tree = None
            self._boot_tree = None

    def _reject(self, why: str):
        self.rejections[why] = self.rejections.get(why, 0) + 1
        return None

    # ---- geometry of one candidate ------------------------------------------------------------------------------
    @staticmethod
    def build_ctrl(a: Port, b: Port, s0: float, s1: float, lat0: float, lat1: float, via=None):
        ea, eb = np.array(EXIT[a.exit]), np.array(EXIT[b.exit])
        pa, pb = np.array([a.x, a.y]), np.array([b.x, b.y])
        ba, bb = pa + ea * BOOT_LEN, pb + eb * BOOT_LEN
        na, nb = np.array([-ea[1], ea[0]]), np.array([-eb[1], eb[0]])
        m0 = ea * s0 + na * lat0
        m1 = -eb * s1 + nb * lat1
        segs = [straight_bezier(pa, ba)]
        if via is None:
            segs.append(hermite_to_bezier(ba, m0, bb, m1))
        else:
            v, mv = np.asarray(via[0], float), np.asarray(via[1], float)
            segs.append(hermite_to_bezier(ba, m0 * 0.75, v, mv))
            segs.append(hermite_to_bezier(v, mv, bb, m1 * 0.75))
        segs.append(straight_bezier(bb, pb))
        return join_segments(segs)

    def candidate(self, a: Port, b: Port, rng: StableRNG, slack: float, wander: float, via_prob: float):
        pa, pb = np.array([a.x, a.y]), np.array([b.x, b.y])
        dist = float(np.linalg.norm(pb - pa))
        s0 = dist * rng.uniform(0.35, 0.35 + slack)
        s1 = dist * rng.uniform(0.35, 0.35 + slack)
        lat0 = rng.uniform(-wander, wander) * dist
        lat1 = rng.uniform(-wander, wander) * dist
        via = None
        if rng.chance(via_prob):
            mid = (pa + pb) / 2
            d = (pb - pa) / max(dist, 1e-9)
            perp = np.array([-d[1], d[0]])
            off = rng.uniform(0.18, 0.42) * dist * (1 if rng.chance(0.5) else -1)
            v = mid + perp * off + d * rng.uniform(-0.12, 0.12) * dist
            mv = d * dist * rng.uniform(0.55, 0.95)
            via = (v, mv)
        return self.build_ctrl(a, b, s0, s1, lat0, lat1, via)

    # ---- acceptance ---------------------------------------------------------------------------------------------
    def check(self, cid: str, a: Port, b: Port, ctrl) -> Placed | None:
        R = self.rules
        poly = sample_path(ctrl, SPACING)
        tan = tangents(poly)
        n = len(poly)
        s = np.arange(n) * SPACING
        total = s[-1]
        boot = (s <= BOOT_LEN + 6) | (s >= total - BOOT_LEN - 6)
        core = ~boot

        x0, y0, x1, y1 = R.bounds
        if poly[:, 0].min() < x0 or poly[:, 0].max() > x1 or poly[:, 1].min() < y0 or poly[:, 1].max() > y1:
            return self._reject("bounds")

        # tightest bend
        ang = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0]))
        k = np.abs(np.diff(ang)) / SPACING
        if len(k) and float(k.max()) > 1.0 / R.min_radius:
            return self._reject("kink")

        # no loop: points far apart along the cable must not come close in the picture
        own = cKDTree(poly)
        min_sep = int(6 * R.width / SPACING)
        for i, j in own.query_pairs(R.close):
            if abs(i - j) > min_sep:
                return self._reject("self_loop")

        # labels, device names, cards
        cp = poly[core]
        for (bx0, by0, bx1, by1) in self.obstacles:
            p = R.label_pad + R.width / 2
            inside = (cp[:, 0] > bx0 - p) & (cp[:, 0] < bx1 + p) & (cp[:, 1] > by0 - p) & (cp[:, 1] < by1 + p)
            if inside.any():
                return self._reject("covers_label")

        # other plugs and their boots (any occupied port except this cable's own two)
        for port in self.occupied:
            if port.key in (a.key, b.key):
                continue
            pa = np.array([port.x, port.y])
            pb = pa + np.array(EXIT[port.exit]) * BOOT_LEN
            ab = pb - pa
            t = np.clip(((cp - pa) @ ab) / float(ab @ ab), 0.0, 1.0)
            d = np.linalg.norm(cp - (pa + t[:, None] * ab), axis=1)
            if d.min() < R.plug_clear + 4:
                return self._reject("over_plug")

        if self._tree is not None:
            # boots of placed cables vs this cable, and this cable's boots vs placed cables
            if self._boot_tree is not None and self._boot_tree.query(cp, k=1)[0].min() < R.plug_clear:
                return self._reject("over_boot")
            if self._tree.query(poly[boot], k=1)[0].min() < R.plug_clear:
                return self._reject("boot_covered")
            # every close approach must be a clean crossing: steep enough, and both cords straight there
            near = self._tree.query_ball_point(cp, r=R.close)
            ct = tan[core]
            bend = windowed_bend(tan, R.straight_window)
            cb = bend[core]
            limit = 1.0 / R.straight_radius
            for i, js in enumerate(near):
                if not js:
                    continue
                a_ = angle_between(ct[i][None, :], self._tan[js])
                if float(a_.min()) < R.min_angle:
                    return self._reject("shallow_or_parallel")
                if cb[i] > limit or float(self._bend[js].max()) > limit:
                    return self._reject("bent_at_crossing")
        else:
            bend = windowed_bend(tan, R.straight_window)
        return Placed(cid, a, b, ctrl, poly, tan, boot, bend)

    def place(self, cid: str, a: Port, b: Port, rng: StableRNG, tries: int, slack: float, wander: float,
              via_prob: float) -> Placed | None:
        for _ in range(tries):
            ctrl = self.candidate(a, b, rng, slack, wander, via_prob)
            got = self.check(cid, a, b, ctrl)
            if got is not None:
                self.placed.append(got)
                self._rebuild()
                return got
        return None

    def remove_last(self):
        self.placed.pop()
        self._rebuild()


def label_obstacles(devices) -> list[tuple]:
    boxes = []
    for d in devices:
        for p in d.ports:
            boxes.append(tuple(p.label_box))
        nb = d.meta.get("name_box")
        if nb:
            boxes.append(tuple(nb))
    return boxes


def crossing_angle_ok(t1, t2, min_angle):  # small helper kept for tests
    return float(angle_between(np.asarray(t1)[None], np.asarray(t2)[None])[0]) >= min_angle


def bend_radius(poly: np.ndarray) -> float:
    tan = tangents(poly)
    ang = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0]))
    k = np.abs(np.diff(ang)) / SPACING
    return math.inf if not len(k) or k.max() == 0 else float(1.0 / k.max())
