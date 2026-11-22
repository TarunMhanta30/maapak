"""Render a rack scene to PNG from its data JSON alone (the image is a pure function of the data).

Styles (same conventions, different look, as real images of this kind vary):
  field  dark photo-illustration of a network rack, glossy patch cords with boots
  doc    light DCIM drawing in the style of a NetBox rack elevation with cable overlay
Both are drawn with matplotlib's Agg backend, the bundled DejaVu Sans font, no randomness and no
timestamps, then written by Pillow without metadata, so a rebuild gives the same bytes.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from PIL import Image  # noqa: E402

from .layout import BOOT_LEN, EXIT, FACE, H, INNER, LABEL_FONT, NAME_FONT, PORT_H, PORT_W, RACK_TOP, RAIL_L, \
    RAIL_R, U, W  # noqa: E402
from .vocab import PALETTE_DOC, PALETTE_FIELD  # noqa: E402

DPI = 100
CABLE_W = 9.0
matplotlib.rcParams.update({
    "font.family": "DejaVu Sans",
    "path.simplify": False,
    "text.antialiased": True,
    "lines.antialiased": True,
    "patch.antialiased": True,
})

THEMES = {
    "field": dict(bg_top="#1b1f25", bg_bot="#0f1115", rail="#3a3f47", rail_hole="#0c0d10", rail_text="#9aa1aa",
                  face="#25282d", face_hi="#33373d", face_edge="#0d0e10", ear="#2e3238", port="#08090b",
                  port_rim="#4a4f57", label="#e9ecef", sub="#9aa1aa", tape="#f4f1e6", tape_text="#111111",
                  module="#2d3036", led_on="#39d353", led_off="#3a3d42", card="#f7f7f2", card_text="#16181b",
                  mgr="#15171a", ring="#2c3036", palette=PALETTE_FIELD, outline_w=3.0, highlight=True),
    "doc": dict(bg_top="#ffffff", bg_bot="#f3f5f7", rail="#c9ced4", rail_hole="#ffffff", rail_text="#58606a",
                face="#eceef1", face_hi="#f8f9fa", face_edge="#2b3036", ear="#dfe3e7", port="#ffffff",
                port_rim="#2b3036", label="#16191d", sub="#5b636d", tape="#ffffff", tape_text="#101214",
                module="#e1e4e8", led_on="#2f9a47", led_off="#c3c8cd", card="#ffffff", card_text="#16181b",
                mgr="#d9dde2", ring="#aeb5bd", palette=PALETTE_DOC, outline_w=2.0, highlight=False),
}


def fs(px: float) -> float:
    """Font size in points for a text height of ``px`` pixels at our DPI."""
    return px * 72.0 / DPI


def lw(px: float) -> float:
    return px * 72.0 / DPI


def _bezier_path(ctrl) -> MPath:
    verts = [tuple(ctrl[0])]
    codes = [MPath.MOVETO]
    for i in range(1, len(ctrl), 3):
        verts += [tuple(ctrl[i]), tuple(ctrl[i + 1]), tuple(ctrl[i + 2])]
        codes += [MPath.CURVE4] * 3
    return MPath(verts, codes)


# ---- drawing primitives -------------------------------------------------------------------------------------------
class Canvas:
    def __init__(self, theme: dict):
        self.t = theme
        self.fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(H, 0)
        self.ax.axis("off")
        grad = np.linspace(0.0, 1.0, 256)[:, None]
        top = np.array(matplotlib.colors.to_rgb(theme["bg_top"]))
        bot = np.array(matplotlib.colors.to_rgb(theme["bg_bot"]))
        img = top[None, None, :] * (1 - grad[..., None]) + bot[None, None, :] * grad[..., None]
        self.ax.imshow(np.repeat(img, 4, axis=1), extent=(0, W, H, 0), interpolation="bilinear", zorder=0,
                       aspect="auto")

    def rect(self, x0, y0, x1, y1, fc, ec="none", lwpx=0.0, z=1, r=0.0, alpha=1.0):
        if r > 0:
            p = FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                               fc=fc, ec=ec, lw=lw(lwpx), zorder=z, alpha=alpha)
        else:
            p = Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec, lw=lw(lwpx), zorder=z, alpha=alpha)
        self.ax.add_patch(p)

    def text(self, x, y, s, px, color, z=5, ha="center", va="center", weight="normal", family=None):
        kw = {}
        if family:
            kw["family"] = family
        self.ax.text(x, y, s, fontsize=fs(px), color=color, ha=ha, va=va, zorder=z, fontweight=weight, **kw)

    def png_bytes(self) -> bytes:
        buf = io.BytesIO()
        self.fig.canvas.draw()
        rgba = np.asarray(self.fig.canvas.buffer_rgba())
        plt.close(self.fig)
        img = Image.fromarray(rgba[..., :3].copy(), "RGB")
        img.save(buf, format="PNG", optimize=False, compress_level=9)
        return buf.getvalue()


# ---- rack frame -----------------------------------------------------------------------------------------------------
def _rack(cv: Canvas, top_u: int):
    t = cv.t
    y0, y1 = RACK_TOP - 14, RACK_TOP + 10 * U + 14
    for (a, b) in (RAIL_L, RAIL_R):
        cv.rect(a, y0, b, y1, t["rail"], t["face_edge"], 1.0, z=1)
        for u in range(10):
            for k in range(3):
                yy = RACK_TOP + u * U + (k + 0.5) * U / 3
                cv.rect(a + 13, yy - 5, b - 13, yy + 5, t["rail_hole"], "none", z=1.2)
    for u in range(10):
        cv.text((RAIL_L[0] + RAIL_L[1]) / 2 - 36, RACK_TOP + u * U + U / 2, f"U{top_u - u:02d}", 12, t["rail_text"],
                z=1.3)


def _ears(cv: Canvas, d):
    t = cv.t
    for (a, b) in ((FACE[0], FACE[0] + 26), (FACE[1] - 26, FACE[1])):
        cv.rect(a, d["y0"] + 3, b, d["y1"] - 3, t["ear"], t["face_edge"], 1.0, z=2)
        for k in range(d["height_u"]):
            for yy in (d["y0"] + k * U + U * 0.25, d["y0"] + k * U + U * 0.75):
                cv.ax.add_patch(Circle(((a + b) / 2, yy), 4.2, fc=t["rail_hole"], ec=t["face_edge"],
                                       lw=lw(1), zorder=2.1))


def _faceplate(cv: Canvas, d, fc=None):
    t = cv.t
    x0, x1 = (d["x0"], d["x1"]) if d["kind"] in ("appliance", "switch_half") else (FACE[0] + 22, FACE[1] - 22)
    cv.rect(x0, d["y0"] + 3, x1, d["y1"] - 3, fc or t["face"], t["face_edge"], 1.2, z=2, r=3)
    cv.rect(x0 + 2, d["y0"] + 4, x1 - 2, d["y0"] + 7, t["face_hi"], "none", z=2.05)
    if d["kind"] not in ("appliance", "switch_half"):
        _ears(cv, d)


def _tape(cv: Canvas, d):
    t = cv.t
    nb = d["meta"].get("name_box")
    if not nb:
        return
    x0, y0, x1, y1 = nb
    cv.rect(x0, y0, x1, y1, t["tape"], t["face_edge"], 0.8, z=3, r=2)
    px = NAME_FONT if d["kind"] not in ("appliance",) else NAME_FONT - 2
    cv.text((x0 + x1) / 2, (y0 + y1) / 2 + 0.5, d["name"], px, t["tape_text"], z=3.1, weight="bold")


def _port(cv: Canvas, p, occupied: bool):
    t = cv.t
    x, y = p["x"], p["y"]
    cv.rect(x - PORT_W / 2 - 2, y - PORT_H / 2 - 2, x + PORT_W / 2 + 2, y + PORT_H / 2 + 2, t["port_rim"], "none",
            z=2.4, r=1.5)
    cv.rect(x - PORT_W / 2, y - PORT_H / 2, x + PORT_W / 2, y + PORT_H / 2, t["port"], "none", z=2.5)
    # latch notch on the side the cable leaves from
    ex, ey = EXIT[p["exit"]]
    if ey != 0:
        ny = y + ey * (PORT_H / 2 - 2)
        cv.rect(x - 5, min(ny, ny + ey * 4), x + 5, max(ny, ny + ey * 4), t["port_rim"], "none", z=2.55)
    x0, y0, x1, y1 = p["label_box"]
    cv.text((x0 + x1) / 2, (y0 + y1) / 2, p["name"], (y1 - y0) / 1.05, t["label"], z=3, weight="bold")


def _led(cv: Canvas, x, y, on: bool):
    cv.ax.add_patch(Circle((x, y), 2.6, fc=cv.t["led_on"] if on else cv.t["led_off"], ec="none", zorder=2.6))


def _zone_tag(cv: Canvas, d):
    zb = d["meta"].get("zone_box")
    if not zb or not d.get("zone"):
        return
    fc = "#c62828" if d["zone"] == "OT" else "#1e5bc6"
    cv.rect(zb[0], zb[1], zb[2], zb[3], fc, "#000000", 0.8, z=3, r=3)
    cv.text((zb[0] + zb[2]) / 2, (zb[1] + zb[3]) / 2 + 0.5, d["zone"], 13, "#ffffff", z=3.1, weight="bold")


def _device(cv: Canvas, d, occupied: set):
    t = cv.t
    k = d["kind"]
    if k == "manager":
        cv.rect(FACE[0] + 22, d["y0"] + 30, FACE[1] - 22, d["y0"] + 52, t["mgr"], t["face_edge"], 1.0, z=1.6, r=3)
        _ears(cv, {**d, "y0": d["y0"] + 22, "y1": d["y0"] + 60, "height_u": 1})
        for i in range(7):
            cx = INNER[0] + 70 + i * (INNER[1] - INNER[0] - 140) / 6
            cv.ax.add_patch(matplotlib.patches.Arc((cx, d["y0"] + 52), 46, 40, theta1=0, theta2=180,
                                                   ec=t["ring"], lw=lw(5), zorder=1.7))
        return
    _faceplate(cv, d)
    if k == "patch24":
        for m in range(4):
            ps = d["ports"][m * 6:(m + 1) * 6]
            xa, xb = ps[0]["x"] - 22, ps[-1]["x"] + 22
            cv.rect(xa, d["y0"] + 14, xb, d["y1"] - 14, t["module"], t["face_edge"], 0.8, z=2.2, r=2)
    elif k == "switch48":
        for p in d["ports"]:
            _led(cv, p["x"] + PORT_W / 2 + 4, p["y"] + (-6 if p["number"] % 2 else 6), p["key"] in occupied
                 if "key" in p else f"{p['device']}:{p['name']}" in occupied)
        sx = d["meta"].get("sfp_x", 1136)
        for i in range(4):
            cx_, cy_ = sx + (i % 2) * 28, d["y0"] + 24 + (i // 2) * 30
            cv.rect(cx_, cy_, cx_ + 20, cy_ + 16, t["port"], t["port_rim"], 1.0, z=2.5)
        cv.text(sx + 24, d["y0"] + 88, "SFP+", 10, t["sub"], z=3)
    elif k in ("switch24", "switch_half"):
        for p in d["ports"]:
            _led(cv, p["x"], p["y"] + (PORT_H / 2 + 6) * (1 if p["exit"] == "up" else -1) * -1,
                 f"{p['device']}:{p['name']}" in occupied)
        _zone_tag(cv, d)
    elif k == "appliance":
        _zone_tag(cv, d)
    elif k == "server":
        # rear panel: two PSUs with fan grilles on the right, I/O block (VGA, USB, iDRAC) on the left
        for i in range(2):
            px0 = INNER[1] - 170 + i * 84
            cv.rect(px0, d["y0"] + 14, px0 + 76, d["y1"] - 14, t["module"], t["face_edge"], 0.8, z=2.2, r=3)
            cv.ax.add_patch(Circle((px0 + 26, (d["y0"] + d["y1"]) / 2), 16, fc=t["port"], ec=t["port_rim"],
                                   lw=lw(1.2), zorder=2.3))
            _led(cv, px0 + 62, d["y0"] + 24, True)
        nx = d["meta"].get("nic_x", 600)
        cv.rect(nx - 66, d["y0"] + 16, nx + 112, d["y1"] - 16, "none", t["port_rim"], 0.8, z=2.2, r=3)
        cv.text(nx + 23, d["y1"] - 9, "1GbE LOM", 9, t["sub"], z=3)
    elif k == "firewall":
        for i in range(8):
            cv.rect(700 + i * 40, d["y0"] + 40, 726 + i * 40, d["y0"] + 60, t["port"], t["port_rim"], 1.0, z=2.5)
        cv.text(860, d["y0"] + 78, "WAN1 WAN2 DMZ LAN1-5", 10, t["sub"], z=3)
    elif k == "ups":
        cv.rect(700, d["y0"] + 30, 860, d["y0"] + 74, "#0b1a10" if t is THEMES["field"] else "#dfe8e1",
                t["face_edge"], 1.0, z=2.3, r=3)
        cv.text(780, d["y0"] + 52, "ONLINE 41%", 13, "#47d16b" if t is THEMES["field"] else "#1f6b33", z=3,
                family="DejaVu Sans Mono")
    for p in d["ports"]:
        _port(cv, p, f"{p['device']}:{p['name']}" in occupied)
    _tape(cv, d)
    if d.get("subtitle") and k not in ("appliance",):
        nb = d["meta"].get("name_box")
        if nb:
            for i, line in enumerate(d["subtitle"].split("\n")[:2]):
                cv.text(nb[0], nb[3] + 10 + 12 * i, line, 10.5, t["sub"], ha="left", z=3)
    elif d.get("subtitle") and k == "appliance":
        cv.text((d["x0"] + d["x1"]) / 2, d["y1"] - 9, d["subtitle"], 10, t["sub"], z=3)


def _shade(hex_color: str, k: float) -> tuple:
    r, g, b = matplotlib.colors.to_rgb(hex_color)
    return (r * k, g * k, b * k)


def _cable(cv: Canvas, c, ports: dict, dim: bool = False, glow: bool = False):
    t = cv.t
    body, edge, hi = t["palette"][c["color"]]
    path = _bezier_path(c["ctrl"])
    z = 10 + c["z"] * 0.01
    alpha = 0.22 if dim else 1.0
    if glow:
        cv.ax.add_patch(PathPatch(path, fill=False, ec="#ffffff", lw=lw(CABLE_W + 14), alpha=0.55,
                                  capstyle="round", joinstyle="round", zorder=z - 0.004))
        cv.ax.add_patch(PathPatch(path, fill=False, ec="#ff2bd6", lw=lw(CABLE_W + 8), alpha=0.9,
                                  capstyle="round", joinstyle="round", zorder=z - 0.003))
    cv.ax.add_patch(PathPatch(path, fill=False, ec=edge, lw=lw(CABLE_W + t["outline_w"]), capstyle="round",
                              joinstyle="round", zorder=z, alpha=alpha))
    cv.ax.add_patch(PathPatch(path, fill=False, ec=body, lw=lw(CABLE_W), capstyle="round", joinstyle="round",
                              zorder=z + 0.001, alpha=alpha))
    if t["highlight"] and not dim:
        cv.ax.add_patch(PathPatch(path, fill=False, ec=hi, lw=lw(2.2), capstyle="round", joinstyle="round",
                                  zorder=z + 0.002, alpha=0.55))
    for key in (c["a"], c["b"]):
        p = ports[key]
        ex, ey = EXIT[p["exit"]]
        x, y = p["x"], p["y"]
        # plug body (clear plastic) inside the jack, boot along the exit direction
        cv.rect(x - PORT_W / 2 + 3, y - PORT_H / 2 + 2, x + PORT_W / 2 - 3, y + PORT_H / 2 - 2,
                "#d9dde1" if t is THEMES["field"] else "#f2f4f6", edge, 0.8, z=z + 0.003, r=2, alpha=alpha)
        bl = BOOT_LEN - 6
        bw = CABLE_W + 7
        if ey != 0:
            ya, yb = sorted((y + ey * 6, y + ey * bl))
            cv.rect(x - bw / 2, ya, x + bw / 2, yb, _shade(body, 0.82), edge, 1.0, z=z + 0.004, r=3, alpha=alpha)
        else:
            xa, xb = sorted((x + ex * 8, x + ex * bl))
            cv.rect(xa, y - bw / 2, xb, y + bw / 2, _shade(body, 0.82), edge, 1.0, z=z + 0.004, r=3, alpha=alpha)


CARD_BOX = (1272, 1580)


def card_layout(card: dict) -> dict:
    """Positions of everything printed on the info card (shared with the OCR check)."""
    x0, x1 = CARD_BOX
    y0 = RACK_TOP + 6
    lines = card.get("lines", [])
    rows = card.get("vlan_rows", [])
    h = 64 + 24 * len(lines) + 25 * len(rows) + (34 if card.get("footer") else 10)
    out = {"box": (x0, y0, x1, y0 + h), "title": (x0 + 14, y0 + 21), "lines": [], "header": None, "rows": [],
           "footer": None}
    y = y0 + 62
    for ln in lines:
        out["lines"].append((x0 + 14, y, ln))
        y += 24
    if rows:
        out["header"] = y
        y += 24
        for r_ in rows:
            lo, hi = r_["ports"]
            out["rows"].append({"y": y, "ports": (x0 + 14, f"{lo}–{hi}"), "vlan": (x0 + 120, str(r_["vlan"])),
                                "name": (x0 + 190, r_["name"])})
            y += 25
    if card.get("footer"):
        out["footer"] = (x0 + 14, y + 6, card["footer"])
    return out


def _card(cv: Canvas, card: dict):
    t = cv.t
    lay = card_layout(card)
    x0, y0, x1, y1 = lay["box"]
    cv.rect(x0 + 5, y0 + 6, x1 + 5, y1 + 6, "#000000", "none", z=4, r=6, alpha=0.25)
    cv.rect(x0, y0, x1, y1, t["card"], "#2b3036", 1.2, z=4.1, r=6)
    cv.rect(x0, y0, x1, y0 + 40, "#1e5bc6" if "PORT MAP" in card["title"] else "#30363d", "none", z=4.2, r=6)
    cv.text(lay["title"][0], lay["title"][1], card["title"], 15, "#ffffff", z=4.3, ha="left", weight="bold")
    for (x, y, ln) in lay["lines"]:
        cv.text(x, y, ln, 14, t["card_text"], z=4.3, ha="left")
    if lay["header"] is not None:
        y = lay["header"]
        cv.text(x0 + 14, y, "PORTS", 12, "#5b636d", z=4.3, ha="left", weight="bold")
        cv.text(x0 + 120, y, "VLAN", 12, "#5b636d", z=4.3, ha="left", weight="bold")
        cv.text(x0 + 190, y, "NAME", 12, "#5b636d", z=4.3, ha="left", weight="bold")
    for row in lay["rows"]:
        y = row["y"]
        cv.text(row["ports"][0], y, row["ports"][1], 14, t["card_text"], z=4.3, ha="left")
        cv.text(row["vlan"][0], y, row["vlan"][1], 14, t["card_text"], z=4.3, ha="left", weight="bold")
        cv.text(row["name"][0], y, row["name"][1], 13, t["card_text"], z=4.3, ha="left")
    if lay["footer"]:
        cv.text(lay["footer"][0], lay["footer"][1], lay["footer"][2], 11, "#5b636d", z=4.3, ha="left")


def render(scene: dict, style: str, *, highlight: list[str] | None = None) -> bytes:
    """PNG bytes. ``highlight`` (cable ids) draws the solution overlay used by the demo and hand check."""
    theme = THEMES[style]
    cv = Canvas(theme)
    _rack(cv, top_u=int(scene.get("top_u", 42)))
    ports = {}
    for d in scene["devices"]:
        for p in d["ports"]:
            ports[f"{p['device']}:{p['name']}"] = p
    occupied = {c["a"] for c in scene["cables"]} | {c["b"] for c in scene["cables"]}
    for d in scene["devices"]:
        _device(cv, d, occupied)
    for c in sorted(scene["cables"], key=lambda c: c["z"]):
        if highlight is None:
            _cable(cv, c, ports)
        else:
            _cable(cv, c, ports, dim=c["id"] not in highlight, glow=c["id"] in highlight)
    if scene.get("card"):
        _card(cv, scene["card"])
    cv.text(W - 16, H - 14, scene.get("caption", ""), 11, theme["sub"], ha="right", z=6)
    return cv.png_bytes()


def write_png(scene: dict, style: str, path: Path, **kw) -> str:
    data = render(scene, style, **kw)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()
