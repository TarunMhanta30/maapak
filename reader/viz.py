"""Pictures of each reader stage, for the demo and the README: where the dial was found, the face-on
view, the scale it fitted, and the pointer it measured."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .rectify import R0, S
from .scale_reader import theta_of

YELLOW, GREEN, RED, BLUE, GREY = (250, 255, 105), (34, 197, 94), (239, 68, 68), (59, 130, 246), (150, 150, 150)


def _xy(theta: float, r: float):
    a = math.radians(theta)
    return int(round(S / 2 + R0 * r * math.cos(a))), int(round(S / 2 - R0 * r * math.sin(a)))


def found(rgb: np.ndarray, result: dict) -> np.ndarray:
    img = rgb.copy()
    t = max(2, int(min(img.shape[:2]) / 300))
    for i, d in enumerate(result.get("dials", [])):
        f = d["face"]
        (cx, cy), (a, b), ang = f["center"], f["axes"], f["angle"]
        cv2.ellipse(img, ((cx, cy), (2 * a, 2 * b), ang), YELLOW, t, cv2.LINE_AA)
        if d.get("hub"):
            cv2.circle(img, (int(d["hub"][0]), int(d["hub"][1])), 3 * t, RED, -1, cv2.LINE_AA)
        cv2.putText(img, f"dial {i + 1}", (int(cx - a), int(cy - b - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * t,
                    YELLOW, t, cv2.LINE_AA)
    return img


def scale(d: dict) -> np.ndarray:
    img = d["canon"].copy()
    for ring in d["rings"]:
        if not ring.get("ok"):
            continue
        col = GREEN if ring["color"] == "dark" else BLUE
        for n in ring["numbers"]:
            x, y = _xy(n["theta"], 0.98)
            x2, y2 = _xy(n["theta"], ring["r"] - 0.12 if ring["r"] > 0.5 else ring["r"] + 0.12)
            cv2.line(img, (x, y), (x2, y2), col, 2, cv2.LINE_AA)
            lx, ly = _xy(n["theta"], ring["r"])
            cv2.putText(img, f"{n['value']:g}", (lx - 12, ly + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1, cv2.LINE_AA)
    return img


def pointer(d: dict, readings: dict | None = None) -> np.ndarray:
    img = d["canon"].copy()
    for kind, p in d.get("pointers", {}).items():
        col = YELLOW if kind == "main" else RED
        cv2.line(img, (S // 2, S // 2), _xy(p["angle"], 0.95), col, 3, cv2.LINE_AA)
    if readings:
        y = 10
        for k, v in readings.items():
            txt = f"{k}: {v}"
            (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)
            cv2.rectangle(img, (6, y), (18 + tw, y + th + 12), (10, 10, 10), -1)
            cv2.putText(img, txt, (12, y + th + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, YELLOW, 1, cv2.LINE_AA)
            y += th + 16
    return img


def stages(rgb: np.ndarray, result: dict) -> dict[str, np.ndarray]:
    out = {"1_found": found(rgb, result)}
    for i, d in enumerate(result.get("dials", [])):
        if not d.get("ok"):
            continue
        out[f"2_face_on_dial{i + 1}"] = d["canon"]
        out[f"3_scale_dial{i + 1}"] = scale(d)
        readings = {}
        for kind, p in d["pointers"].items():
            for ring in d["rings"]:
                if ring.get("ok"):
                    from .pipeline import value_on
                    v, sd = value_on(ring, p)
                    readings[f"{kind} on {ring['color']} scale"] = f"{v:.3f} +- {2.5 * sd:.3f}"
        out[f"4_pointer_dial{i + 1}"] = pointer(d, readings)
    return out


def theta_for_value(ring: dict, v: float) -> float:
    return theta_of((v - ring["c"]) / ring["m"])
