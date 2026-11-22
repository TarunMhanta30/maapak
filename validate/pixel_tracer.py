"""Re-solve a task from the PNG alone: a classical computer-vision cord follower.

The tracer never reads the cable data. It uses only the image, the printed layout (where each port is
and which way a plugged cord leaves it) and the colours patch cords are sold in. From a start port it:
  1. reads the cord's colour from the pixels just past the plug's boot,
  2. steps along the cord, choosing at each step the direction with the most pixels of that colour ahead,
     preferring to keep its current bend (so at a crossing it goes straight through, never turns off),
  3. coasts straight through short gaps where another cord lies on top,
  4. stops when it reaches the boot of another occupied port, entering it from the cord side.
If the cords in the image were ambiguous (merged, hidden plugs, shallow crossings) this follower would
fail or disagree with the data, and the task is rejected.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from gen.families.rack.layout import BOOT_LEN, EXIT
from gen.families.rack.vocab import PALETTE_DOC, PALETTE_FIELD

STEP = 3.0
LOOK = (4.0, 8.0, 12.0, 16.0, 20.0, 24.0)
KAPPA_MAX = 1.0 / 26.0                            # tightest bend a cord can make (1/px)
KAPPAS = np.linspace(-KAPPA_MAX, KAPPA_MAX, 25)
MAX_GAP = 72.0
MATCH_DIST = 50.0
CLOSE_K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
HALF_W = 4.5


def _rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


class PixelTracer:
    def __init__(self, rgb: np.ndarray, data: dict):
        self.img = rgb[..., :3].astype(np.float32)
        self.H, self.W = self.img.shape[:2]
        pal = PALETTE_FIELD if data["style"] == "field" else PALETTE_DOC
        self.names = list(pal)
        refs, owner = [], []
        for i, (body, _edge, hi) in enumerate(pal.values()):
            for col in (_rgb(body), _rgb(hi), _rgb(body) * 0.82):
                refs.append(col)
                owner.append(i)
        refs = np.stack(refs)
        owner = np.array(owner)
        self.cls = np.full((self.H, self.W), -1, dtype=np.int16)
        for r0 in range(0, self.H, 96):            # chunked to keep memory small
            blk = self.img[r0:r0 + 96]
            d = np.linalg.norm(blk[:, :, None, :] - refs[None, None, :, :], axis=-1)
            best = d.argmin(axis=-1)
            self.cls[r0:r0 + 96] = np.where(d.min(axis=-1) <= MATCH_DIST, owner[best], -1)
        self.ports = {f"{p['device']}:{p['name']}": p for dv in data["scene"]["devices"] for p in dv["ports"]}
        self._masks: dict[int, np.ndarray] = {}
        self.occupied = {k for k, p in self.ports.items() if self._color_at(p, 18.0, r=3) is not None}

    # ---- pixel helpers ---------------------------------------------------------------------------------------------
    def _mask(self, c: int) -> np.ndarray:
        """Distance (px) from each pixel of colour c to the nearest pixel of another colour: highest on
        the centre line of a cord, zero off it."""
        if c not in self._masks:
            m = (self.cls == c).astype(np.uint8)
            # close the 1-3 px gaps that a crossing cord's outline cuts into a cord of the same colour;
            # cords are >= 8 px apart and real occlusion gaps are >= 12 px wide, so neither is bridged
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, CLOSE_K)
            self._masks[c] = cv2.distanceTransform(m, cv2.DIST_L2, 3)
        return self._masks[c]

    def _dt(self, dt, x, y):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < self.W and 0 <= yi < self.H:
            return min(float(dt[yi, xi]), HALF_W) / HALF_W
        return 0.0

    def _color_at(self, p, dist, r=3):
        ex, ey = EXIT[p["exit"]]
        x, y = int(round(p["x"] + ex * dist)), int(round(p["y"] + ey * dist))
        win = self.cls[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].ravel()
        win = win[win >= 0]
        if len(win) < (2 * r + 1) ** 2 * 0.6:
            return None
        vals, counts = np.unique(win, return_counts=True)
        return int(vals[counts.argmax()])

    def _hit(self, mask, x, y):
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < self.W and 0 <= yi < self.H:
            return bool(mask[yi, xi])
        return False

    def _width(self, dt, x, y, th, reach: int = 16) -> int:
        """Width (px) of the run of cord pixels across the direction th through (x, y). One cord is about
        9 px wide; where two cords of the same colour overlap at a crossing the run is wider."""
        nx, ny = -math.sin(th), math.cos(th)
        if self._dt(dt, x, y) <= 0:
            return 0
        n = 1
        for sgn in (-1, 1):
            for o in range(1, reach + 1):
                if self._dt(dt, x + sgn * o * nx, y + sgn * o * ny) > 0:
                    n += 1
                else:
                    break
        return n

    def _min_width(self, dt, x, y, th) -> int:
        """Narrowest cross-section over several directions: about one cord width on a plain cord whatever
        the heading, clearly wider only where two cords of the same colour overlap."""
        return min(self._width(dt, x, y, th + math.radians(a)) for a in (-45, -30, -15, 0, 15, 30, 45))

    def _recentre(self, dt, x, y, th):
        """Slide sideways (at most 2 px) towards the cord's centre line."""
        nx, ny = -math.sin(th), math.cos(th)
        best, best_v = 0.0, self._dt(dt, x, y)
        for o in (-2.0, -1.0, 1.0, 2.0):
            v = self._dt(dt, x + o * nx, y + o * ny)
            if v > best_v + 0.05:
                best, best_v = o, v
        return x + best * nx, y + best * ny

    # ---- tracing ----------------------------------------------------------------------------------------------------
    def trace(self, start_key: str, max_steps: int = 2500):
        """Follow the cord in start_key. Returns (far port key or None, colour name or None, path points)."""
        p = self.ports[start_key]
        c = self._color_at(p, BOOT_LEN + 4.0, r=2)
        if c is None:
            return None, None, []
        dt = self._mask(c)
        ex, ey = EXIT[p["exit"]]
        x, y = p["x"] + ex * (BOOT_LEN + 3), p["y"] + ey * (BOOT_LEN + 3)
        th = math.atan2(ey, ex)
        kprev = 0.0
        gap = 0.0
        path = [(x, y)]
        ends = [(k, q) for k, q in self.ports.items() if k in self.occupied and k != start_key]
        weights = np.array([1.0, 1.0, 1.0, 0.9, 0.8, 0.7])
        look = np.array(LOOK)
        junction = 0
        for _ in range(max_steps):
            # inside a same-colour crossing (cross-section wider than one cord): both cords are straight
            # there by construction, so go straight through and do not re-centre on the merged blob
            w_here = self._min_width(dt, x, y, th)
            ahead = self._min_width(dt, x + 9 * math.cos(th), y + 9 * math.sin(th), th)
            if w_here > 13 or junction:
                junction = junction + 1 if w_here > 12 else 0
                if junction > 14:            # never stuck in a blob
                    junction = 0
                kap = 0.4 * kprev
                kprev = kap
                x += STEP * math.cos(th)
                y += STEP * math.sin(th)
                th += kap * STEP
                path.append((x, y))
                if junction == 0 and w_here <= 12:
                    pass
                continue
            span = KAPPA_MAX / 6 if ahead > 13 else KAPPA_MAX * 2
            best_k, best_on, best_score = 0.0, -1.0, -1e9
            for kap in KAPPAS:
                if abs(kap - kprev) > span:
                    continue
                # points along a circular arc of curvature kap leaving (x, y) in direction th
                if abs(kap) < 1e-9:
                    xs = x + look * math.cos(th)
                    ys = y + look * math.sin(th)
                else:
                    xs = x + (np.sin(th + kap * look) - math.sin(th)) / kap
                    ys = y - (np.cos(th + kap * look) - math.cos(th)) / kap
                vals = np.array([self._dt(dt, xx, yy) for xx, yy in zip(xs, ys)])
                on = float((vals > 0).mean())
                score = float((vals * weights).sum() / weights.sum()) - 0.22 * abs(kap - kprev) / KAPPA_MAX
                if score > best_score:
                    best_k, best_on, best_score = float(kap), on, score
            if best_on >= 0.5:
                kap = best_k
                kprev = 0.5 * kprev + 0.5 * best_k
                gap = 0.0
            else:
                kprev *= 0.6
                kap = kprev
                gap += STEP
                if gap > MAX_GAP:
                    return None, self.names[c], path
            if abs(kap) < 1e-9:
                x += STEP * math.cos(th)
                y += STEP * math.sin(th)
            else:
                x += (math.sin(th + kap * STEP) - math.sin(th)) / kap
                y -= (math.cos(th + kap * STEP) - math.cos(th)) / kap
                th += kap * STEP
            if gap == 0.0:
                x, y = self._recentre(dt, x, y, th)
            path.append((x, y))
            if not (0 <= x < self.W and 0 <= y < self.H):
                return None, self.names[c], path
            hx, hy = math.cos(th), math.sin(th)
            for k, q in ends:
                qx, qy = EXIT[q["exit"]]
                bx, by = q["x"] + qx * BOOT_LEN, q["y"] + qy * BOOT_LEN
                if (x - bx) ** 2 + (y - by) ** 2 < 12.0 ** 2 and (hx * -qx + hy * -qy) > 0.3:
                    return k, self.names[c], path
        return None, self.names[c], path

    def links_from(self, start_keys) -> tuple[list[tuple[str, str]], list[str]]:
        """Trace every start port; returns recovered links and the ports that could not be traced."""
        links, failed = [], []
        for k in start_keys:
            far, _, _ = self.trace(k)
            if far is None:
                failed.append(k)
            else:
                links.append((k, far))
        return links, failed


def start_ports_for(data: dict, tracer: PixelTracer) -> list[str]:
    """Which ports the pixel solver has to trace from, read from the picture (occupied = a plug is visible)."""
    t, q = data["template"], data["question"]
    if t in ("trace_port", "trace_vlan"):
        return [q["start"]]
    if t == "count_vlan":
        panel = q["params"]["panel"]
        return sorted(k for k in tracer.occupied if k.startswith(panel + ":"))
    if t == "ot_breach":
        return sorted(k for k in tracer.occupied if k.startswith("SW-OT-01:"))
    if t == "spof":
        servers = {d["id"] for d in data["scene"]["devices"] if d["kind"] == "server"}
        return sorted(k for k in tracer.occupied if k.split(":", 1)[0] in servers)
    raise KeyError(t)
