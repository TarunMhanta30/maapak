"""Draw a gauge scene from its data JSON.

Every shape is built on the flat panel plane and sent through the scene's homography H, then filled by
Agg: dials, ticks, needles, plates and even the letters (glyph outlines from the bundled DejaVu/STIX
fonts). So a tilted dial is drawn exactly, not warped from a flat picture. Camera effects (glare on the
glass, uneven light, vignette, blur, sensor noise) are applied afterwards with fixed parameters and a
fixed noise seed stored in the scene. The image is a pure function of the scene.
"""
from __future__ import annotations

import io
import math
import os
from functools import lru_cache

import matplotlib

matplotlib.use("Agg")
import numpy as np  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.font_manager import FontProperties  # noqa: E402
from matplotlib.patches import PathPatch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from matplotlib.textpath import TextPath  # noqa: E402
from PIL import Image  # noqa: E402
from scipy.ndimage import gaussian_filter  # noqa: E402

from .camera import project, unproject  # noqa: E402

FONT_DIR = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf")
GLARE_RGB = 252.0


# ---- text ---------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=None)
def _fp(fontfile: str) -> FontProperties:
    return FontProperties(fname=os.path.join(FONT_DIR, fontfile))


@lru_cache(maxsize=None)
def _digit_h(fontfile: str) -> float:
    return TextPath((0, 0), "0", size=1.0, prop=_fp(fontfile)).get_extents().height


@lru_cache(maxsize=8192)
def _glyphs(text: str, fontfile: str):
    tp = TextPath((0, 0), text, size=1.0, prop=_fp(fontfile))
    ext = tp.get_extents()
    return tp.vertices.copy(), tp.codes.copy(), (ext.x0, ext.y0, ext.x1, ext.y1)


def text_size(text: str, fontfile: str, h: float) -> tuple[float, float]:
    """(width, height) on the plane of a text whose digits are h tall."""
    _, _, (x0, y0, x1, y1) = _glyphs(text, fontfile)
    s = h / _digit_h(fontfile)
    return (x1 - x0) * s, (y1 - y0) * s


def text_outline(text: str, fontfile: str, h: float, center) -> tuple[np.ndarray, np.ndarray]:
    """Glyph outline vertices on the plane, centred on `center`."""
    v, c, (x0, y0, x1, y1) = _glyphs(text, fontfile)
    s = h / _digit_h(fontfile)
    out = (v - [(x0 + x1) / 2, (y0 + y1) / 2]) * s + np.asarray(center, dtype=float)
    return out, c


def text_box(text: str, fontfile: str, h: float, center, pad: float = 0.0) -> np.ndarray:
    """The 4 plane corners of a text's box (counter-clockwise from bottom-left)."""
    w, hh = text_size(text, fontfile, h)
    cx, cy = center
    w2, h2 = w / 2 + pad * h, hh / 2 + pad * h
    return np.array([[cx - w2, cy - h2], [cx + w2, cy - h2], [cx + w2, cy + h2], [cx - w2, cy + h2]])


# ---- plane shapes -------------------------------------------------------------------------------------------------
def circle_pts(c, r, n=256, a0=0.0, a1=360.0) -> np.ndarray:
    t = np.radians(np.linspace(a0, a1, n))
    return np.c_[c[0] + r * np.cos(t), c[1] + r * np.sin(t)]


def needle_polygon(shape: str, angle: float, c, R: float, tip: float, tail: float) -> np.ndarray:
    """Outline of a pointer on the plane. Profiles are (distance along the pointer, half-width) in radii."""
    if shape == "lance":
        prof = [(-tail, 0.03), (-0.06, 0.05), (0.0, 0.05), (0.3 * tip, 0.03), (tip - 0.03, 0.007)]
    elif shape == "arrow":
        prof = [(-tail, 0.028), (-0.05, 0.028), (tip - 0.17, 0.017), (tip - 0.17, 0.05)]
    elif shape == "spade":
        prof = [(-tail, 0.026), (-0.04, 0.036), (0.0, 0.036), (tip - 0.24, 0.012), (tip - 0.15, 0.042),
                (tip - 0.08, 0.012)]
    elif shape == "bar":
        prof = [(-tail, 0.022), (tip - 0.07, 0.019)]
    elif shape == "peak":
        prof = [(-tail, 0.011), (tip - 0.05, 0.009)]
    else:
        raise ValueError(shape)
    a = math.radians(angle)
    u = np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)])
    upper = [s * u + w * n for s, w in prof]
    lower = [s * u - w * n for s, w in reversed(prof)]
    pts = np.array(upper + [tip * u] + lower)
    return np.asarray(c, dtype=float) + R * pts


def tick_quad(c, R, angle, r_out, length, width) -> np.ndarray:
    a = math.radians(angle)
    u = np.array([math.cos(a), math.sin(a)])
    n = np.array([-math.sin(a), math.cos(a)])
    p0, p1 = (r_out - length) * u, r_out * u
    w = width / 2 * n
    return np.asarray(c, dtype=float) + R * np.array([p0 - w, p1 - w, p1 + w, p0 + w])


# ---- drawing helpers ----------------------------------------------------------------------------------------------
class _Canvas:
    def __init__(self, scene: dict):
        self.W, self.H = scene["canvas"]
        self.Hm = scene["H"]
        self.fig = Figure(figsize=(self.W, self.H), dpi=1)
        self.agg = FigureCanvasAgg(self.fig)
        self.ax = self.fig.add_axes((0, 0, 1, 1))
        self.ax.set_xlim(0, self.W)
        self.ax.set_ylim(self.H, 0)
        self.ax.set_axis_off()
        self.fig.patch.set_facecolor(scene["background"]["wall"])

    def path(self, verts, codes, color, z):
        self.ax.add_patch(PathPatch(MPath(project(self.Hm, verts), codes), facecolor=color, edgecolor="none",
                                    lw=0, antialiased=True, zorder=z))

    def poly(self, pts, color, z):
        pts = np.asarray(pts, dtype=float)
        codes = [MPath.MOVETO] + [MPath.LINETO] * (len(pts) - 1) + [MPath.CLOSEPOLY]
        self.path(np.vstack([pts, pts[:1]]), codes, color, z)

    def ring(self, c, r_in, r_out, color, z, a0=0.0, a1=360.0, n=256):
        outer = circle_pts(c, r_out, n, a0, a1)
        if r_in <= 0:
            self.poly(outer, color, z)
            return
        inner = circle_pts(c, r_in, n, a0, a1)[::-1]
        if a1 - a0 >= 360:
            verts = np.vstack([outer, outer[:1], inner, inner[:1]])
            codes = ([MPath.MOVETO] + [MPath.LINETO] * (n - 1) + [MPath.CLOSEPOLY]) * 2
            self.path(verts, codes, color, z)
        else:
            self.poly(np.vstack([outer, inner]), color, z)

    def text(self, text, font, h, center, color, z):
        v, c = text_outline(text, font, h, center)
        self.path(v, c, color, z)

    def pixels(self) -> np.ndarray:
        self.agg.draw()
        arr = np.asarray(self.agg.buffer_rgba())
        if arr.shape[0] != self.H or arr.shape[1] != self.W:
            raise RuntimeError(f"canvas is {arr.shape[1]}x{arr.shape[0]}, expected {self.W}x{self.H}")
        return arr[..., :3].astype(np.float64)


def _draw_background(cv: _Canvas, bg: dict):
    x0, y0, x1, y1 = bg["extent"]
    cv.poly([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], bg["wall"], 0)
    for p in bg.get("pipes", []):
        n = len(p["bands"])
        for i, col in enumerate(p["bands"]):
            if p["dir"] == "h":
                ya = p["a0"] + (p["a1"] - p["a0"]) * i / n
                yb = p["a0"] + (p["a1"] - p["a0"]) * (i + 1) / n
                cv.poly([[p["b0"], ya], [p["b1"], ya], [p["b1"], yb], [p["b0"], yb]], col, 1)
            else:
                xa = p["a0"] + (p["a1"] - p["a0"]) * i / n
                xb = p["a0"] + (p["a1"] - p["a0"]) * (i + 1) / n
                cv.poly([[xa, p["b0"]], [xb, p["b0"]], [xb, p["b1"]], [xa, p["b1"]]], col, 1)
    for x, y, r in bg.get("rivets", []):
        cv.ring((x, y), 0, r, bg["rivet"], 1, n=48)
    for nut in bg.get("nuts", []):
        t = np.radians(np.arange(6) * 60.0)
        cv.poly(np.c_[nut["x"] + nut["r"] * np.cos(t), nut["y"] + nut["r"] * np.sin(t)], nut["color"], 2)
    for s in bg.get("stickers", []):
        cx, cy, w, h = s["x"], s["y"], s["w"], s["h"]
        cv.poly([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2],
                 [cx - w / 2, cy + h / 2]], s["fill"], 2)
        cv.text(s["text"], s["font"], s["th"], (cx, cy), s["ink"], 2.5)


def _draw_plate(cv: _Canvas, p: dict):
    cx, cy = p["center"]
    w, h = p["w"], p["h"]
    b = p.get("border", 0.04)
    cv.poly([[cx - w / 2 - b, cy - h / 2 - b], [cx + w / 2 + b, cy - h / 2 - b], [cx + w / 2 + b, cy + h / 2 + b],
             [cx - w / 2 - b, cy + h / 2 + b]], p["edge"], 2)
    cv.poly([[cx - w / 2, cy - h / 2], [cx + w / 2, cy - h / 2], [cx + w / 2, cy + h / 2],
             [cx - w / 2, cy + h / 2]], p["fill"], 2.2)
    for ln in p["lines"]:
        cv.text(ln["text"], ln["font"], ln["h"], ln["center"], ln["color"], 2.5)


def _draw_gauge(cv: _Canvas, g: dict):
    c, R, st = g["center"], g["R"], g["style"]
    for r, col in g["case"]:
        cv.ring(c, 0, r * R, col, 3)
    cv.ring(c, 0, R, st["face"], 4)
    for zn in g.get("zones", []):
        cv.ring(c, zn["r_in"] * R, zn["r_out"] * R, zn["color"], 5, zn["a1"], zn["a0"], n=96)
    for ring in g["rings"]:
        tg = ring["tick_geom"]
        for t in ring["ticks"]:
            cv.poly(tick_quad(c, R, t["angle"], tg["r_out"], tg["len"][t["kind"]], tg["w"][t["kind"]]),
                    ring["color"], 6)
        if tg.get("arc_w"):
            cv.ring(c, (tg["r_out"] - tg["arc_w"]) * R, tg["r_out"] * R, ring["color"], 6,
                    ring["ticks"][-1]["angle"], ring["ticks"][0]["angle"], n=180)
        for lab in ring["labels"]:
            cv.text(lab["text"], lab["font"], lab["h"], lab["center"], ring["color"], 7)
    for t in g.get("texts", []):
        cv.text(t["text"], t["font"], t["h"], t["center"], t["color"], 7)
    for nd in sorted(g["needles"], key=lambda n: n["kind"] == "main"):
        z = 9 if nd["kind"] == "main" else 8
        cv.poly(needle_polygon(nd["shape"], nd["angle"], c, R, nd["tip"], nd["tail"]), nd["color"], z)
        if nd["kind"] != "main":
            cv.ring(c, 0, 0.05 * R, nd["color"], 8.5, n=64)
    cv.ring(c, 0, 0.078 * R, st["hub"], 10, n=96)
    cv.ring(c, 0, 0.03 * R, "#8a8f96", 10.5, n=48)


def draw(scene: dict) -> np.ndarray:
    """The clean render (no camera effects), float RGB."""
    cv = _Canvas(scene)
    _draw_background(cv, scene["background"])
    for p in scene.get("plates", []):
        _draw_plate(cv, p)
    for g in scene["gauges"]:
        _draw_gauge(cv, g)
    return cv.pixels()


# ---- camera effects -----------------------------------------------------------------------------------------------
def glare_alpha(scene: dict, pts) -> np.ndarray:
    """Glare opacity at plane points (N, 2): 0 = no glare, 1 = washed out."""
    pts = np.asarray(pts, dtype=float).reshape(-1, 2)
    keep = np.ones(len(pts))
    for gl in scene.get("effects", {}).get("glare", []):
        g = scene["gauges"][gl["gauge"]]
        c, R = np.asarray(g["center"], dtype=float), g["R"]
        d = pts - [gl["x"], gl["y"]]
        rot = math.radians(gl["rot"])
        u = d[:, 0] * math.cos(rot) + d[:, 1] * math.sin(rot)
        v = -d[:, 0] * math.sin(rot) + d[:, 1] * math.cos(rot)
        if gl["kind"] == "spot":
            a = gl["alpha"] * np.exp(-2.0 * ((u / gl["rx"]) ** 2 + (v / gl["ry"]) ** 2))
        else:  # streak: a soft band across the glass
            over = np.maximum(np.abs(u) - gl["rx"], 0.0)
            a = gl["alpha"] * np.exp(-2.0 * (v / gl["ry"]) ** 2) * np.exp(-((over / 0.12) ** 2))
        inside = np.clip((R * 1.0 - np.linalg.norm(pts - c, axis=1)) / (0.03 * R), 0.0, 1.0)
        keep *= 1.0 - a * inside
    return 1.0 - keep


def _noise(shape, seed: int, amp: float) -> np.ndarray:
    """Triangular sensor noise from PCG64 raw bits (a stable bit stream), 16 bits per uniform."""
    n = int(np.prod(shape)) * 2
    raw = np.random.PCG64(seed).random_raw((n + 3) // 4)
    u16 = np.stack([(raw >> np.uint64(16 * k)) & np.uint64(0xFFFF) for k in range(4)], axis=1).ravel()[:n]
    u = (u16.astype(np.float64) + 0.5) / 65536.0
    u = u.reshape(2, *shape)
    return (u[0] + u[1] - 1.0) * amp


def apply_effects(img: np.ndarray, scene: dict) -> np.ndarray:
    e = scene.get("effects") or {}
    h, w = img.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float64)
    if e.get("glare"):
        plane = unproject(scene["H"], np.c_[xs.ravel() + 0.5, ys.ravel() + 0.5])
        a = glare_alpha(scene, plane).reshape(h, w)[..., None]
        img = img * (1.0 - a) + GLARE_RGB * a
    if e.get("shade"):
        t = math.radians(e["shade_deg"])
        s = np.clip((xs / w - 0.5) * math.cos(t) + (ys / h - 0.5) * math.sin(t) + 0.5, 0.0, 1.0)
        img = img * (1.0 - e["shade"] * s)[..., None]
    if e.get("vignette"):
        r2 = ((xs / w - 0.5) ** 2 + (ys / h - 0.5) ** 2) / 0.5
        img = img * (1.0 - e["vignette"] * r2)[..., None]
    if e.get("blur"):
        img = np.stack([gaussian_filter(img[..., k], e["blur"], mode="nearest") for k in range(3)], axis=-1)
    if e.get("noise"):
        img = img + _noise(img.shape, int(e["noise_seed"]), e["noise"])
    return img


def to_uint8(img: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(img), 0, 255).astype(np.uint8)


def render_array(scene: dict, effects: bool = True) -> np.ndarray:
    img = draw(scene)
    if effects:
        img = apply_effects(img, scene)
    return to_uint8(img)


def png_bytes(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr, "RGB").save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def render(scene: dict, effects: bool = True) -> bytes:
    return png_bytes(render_array(scene, effects))
