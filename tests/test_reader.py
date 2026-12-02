"""The MAAPAK reader: exact perspective correction, question parsing, and real answers from rendered tasks."""
import math

import numpy as np
import pytest

from gen.families.gauge import camera as C
from gen.families.gauge.render import render_array
from gen.families.gauge.templates import TaskRejected, make_task_data
from reader.geometry import apply, conic_to_ellipse, ellipse_to_conic, rectifying_homography
from reader.pipeline import answer, parse_question


def test_conic_round_trip():
    e = conic_to_ellipse(ellipse_to_conic(310.0, 220.0, 150.0, 110.0, 25.0))
    assert abs(e[0] - 310) < 1e-9 and abs(e[1] - 220) < 1e-9
    assert sorted([round(e[2], 6), round(e[3], 6)]) == [110.0, 150.0]


def test_perspective_is_removed_exactly():
    """A circle seen through a 35-degree tilt comes back as a circle around its true centre, angles intact."""
    import cv2
    cam = {"pitch": 25.0, "yaw": -25.0, "roll": 7.0, "dist": 7.0, "fill": 0.8, "cx": 0.5, "cy": 0.5}
    content = np.array([[math.cos(t), math.sin(t)] for t in np.linspace(0, 2 * math.pi, 64, endpoint=False)])
    H = np.array(C.homography(cam, content, 1000, 1000)).reshape(3, 3)
    rim = C.project(H, content * 1.0)
    (cx, cy), (MA, ma), ang = cv2.fitEllipse(rim.astype(np.float32))
    conic = ellipse_to_conic(cx, cy, MA / 2, ma / 2, ang)
    hub = C.project(H, [[0.0, 0.0]])[0]
    R = rectifying_homography(conic, hub) @ H
    assert np.linalg.norm(apply(R, [[0.0, 0.0]])[0]) < 1e-3
    pts = apply(R, content)
    assert np.allclose(np.linalg.norm(pts, axis=1), 1.0, atol=2e-3)
    a = np.degrees(np.arctan2(pts[:, 1], pts[:, 0]))
    b = np.degrees(np.arctan2(content[:, 1], content[:, 0]))
    d = (a - b + 180) % 360 - 180  # a reflection (image y down) and a rotation are allowed
    d2 = (a + b + 180) % 360 - 180
    assert min(np.ptp(np.unwrap(np.radians(d))), np.ptp(np.unwrap(np.radians(d2)))) < math.radians(0.2)


def test_question_parsing():
    q = parse_question("What is the highest pressure reached since the last reset, in bar? Answers within "
                       "±0.25 bar of the true reading count as correct.")
    assert q == {"tolerance": 0.25, "unit": "bar", "panel": False, "pointer": "peak"}
    q = parse_question("What does the needle read in °F? Answers within ±2.5 °F of the true reading count.")
    assert q["unit"] == "°F" and q["tolerance"] == 2.5 and q["pointer"] == "main"
    assert parse_question("Which boiler is it? Answer with the tag.")["panel"]


def _first(template, level, start):
    for seed in range(start, start + 30):
        try:
            return make_task_data(template, seed, level)
        except TaskRejected:
            continue


@pytest.mark.parametrize("template,level", [("read_value", 2), ("dual_scale", 1), ("peak_hold", 2),
                                            ("offset_scale", 3), ("safety_panel", 1)])
def test_reader_answers_from_pixels(template, level):
    d = _first(template, level, 700)
    q = d["question"]
    res = answer(render_array(d["scene"]), q["text"])
    assert res["status"] in ("ANSWERED", "CHECK MANUALLY")
    if res["status"] == "ANSWERED":  # it may abstain, but it must never be confidently wrong
        if q["answer_type"] == "number":
            assert abs(res["answer"] - q["answer"]) <= q["tolerance_abs"] + 1e-9
        else:
            assert res["answer"] == q["answer"]
