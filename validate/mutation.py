"""Mutation testing: break valid tasks on purpose and prove the checks catch every break.

Each mutation imitates a real bug in a generator or renderer. Most write a consistent but wrong task
(new image, new hashes), exactly as a buggy pipeline would, so only a check that understands the content
can catch it. A mutation is caught when at least one check fails on the mutant.

  wrong_answer_key          the answer key is off by three tolerances (or names another boiler)
  pointer_drawn_off         a renderer bug draws every pointer 6 degrees off its data
  printed_numbers_shifted   every printed number on the asked scale is one step too high
  glare_over_pointer        strong glare sits on the tip of the pointer the question asks about
  second_main_pointer       a second black needle 25 degrees away
  second_boiler_over        (panels) another boiler is pushed over its maximum
  answer_in_question        the answer is written into the question
  unreadable_numbers        printed numbers shrunk to 30% of their size
  camera_too_steep          the camera tilted to 60 degrees
  data_edited_after_render  the data JSON edited after the image was made
  trap_inside_tolerance     a trap's answer moved inside the answer's tolerance
"""
from __future__ import annotations

import contextlib
import copy
import json
import math
import tempfile
from pathlib import Path

from gen.families.gauge import camera as C
from gen.families.gauge import dial as D
from gen.families.gauge import render as R
from gen.families.gauge.scale import fmt, label_text

from .checks import pixels_sha256, run_checks, sha256, summary

MUTATIONS = ("wrong_answer_key", "pointer_drawn_off", "printed_numbers_shifted", "glare_over_pointer",
             "second_main_pointer", "second_boiler_over", "answer_in_question", "unreadable_numbers",
             "camera_too_steep", "data_edited_after_render", "trap_inside_tolerance")


def _canon(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


@contextlib.contextmanager
def _buggy_renderer(offset_deg: float):
    orig = R.needle_polygon

    def shifted(shape, angle, c, Rr, tip, tail):
        return orig(shape, angle + offset_deg, c, Rr, tip, tail)

    R.needle_polygon = shifted
    try:
        yield
    finally:
        R.needle_polygon = orig


def _asked(data):
    q = data["asked"][0]
    g = data["scene"]["gauges"][q["gauge"]]
    return q, g, g["rings"][q["ring"]], next(n for n in g["needles"] if n["kind"] == q["needle"])


def _mutate(name: str, rec: dict, data: dict):
    """Returns (record, data, render_scene_or_None, buggy_offset) or None when the mutation does not apply."""
    rec, data = copy.deepcopy(rec), copy.deepcopy(data)
    sc = data["scene"]
    numeric = rec["answer_type"] == "number"
    if name == "wrong_answer_key":
        if numeric:
            q, g, ring, nd = _asked(data)
            new = rec["answer"] + 3 * rec["tolerance_abs"]
            if new > max(ring["rmin"], ring["rmax"]):
                new = rec["answer"] - 3 * rec["tolerance_abs"]
            new = float(f"{new:.10g}")
        else:
            new = next(g["tag"] for g in sc["gauges"] if g["tag"] != rec["answer"])
        rec["answer"] = data["question"]["answer"] = new
        return rec, data, None, 0.0
    if name == "pointer_drawn_off":
        return rec, data, sc, 6.0
    if name == "printed_numbers_shifted":
        q, g, ring, nd = _asked(data)
        for lab in ring["labels"]:
            lab["text"] = label_text(lab["value"] + ring["step"])
        return rec, data, sc, 0.0
    if name == "glare_over_pointer":
        q, g, ring, nd = _asked(data)
        a = math.radians(nd["angle"])
        tip = (g["center"][0] + 0.84 * g["R"] * math.cos(a), g["center"][1] + 0.84 * g["R"] * math.sin(a))
        sc["effects"]["glare"].append({"gauge": q["gauge"], "kind": "spot", "x": tip[0], "y": tip[1], "rot": 0.0,
                                       "alpha": 0.9, "rx": 0.3 * g["R"], "ry": 0.2 * g["R"]})
        return rec, data, sc, 0.0
    if name == "second_main_pointer":
        q, g, ring, nd = _asked(data)
        extra = dict(nd)
        extra["kind"] = "main"
        extra["angle"] = nd["angle"] - 25.0 if nd["angle"] - 25.0 > g["sweep"]["start_deg"] - g["sweep"]["sweep_deg"] \
            else nd["angle"] + 25.0
        g["needles"].append(extra)
        return rec, data, sc, 0.0
    if name == "second_boiler_over":
        if data["template"] != "safety_panel":
            return None
        g = next(g for g in sc["gauges"] if g["tag"] != rec["answer"])
        plate = next(p for p in sc["plates"] if p["lines"][0]["text"] == g["tag"])
        limit = float(plate["lines"][1]["text"].split()[1])
        nd = next(n for n in g["needles"] if n["kind"] == "main")
        ring = g["rings"][0]
        v = min(limit + 3 * ring["minor"], g["pmax"])
        nd["value"] = v
        nd["angle"] = g["sweep"]["start_deg"] - g["sweep"]["sweep_deg"] * (v - g["pmin"]) / (g["pmax"] - g["pmin"])
        return rec, data, sc, 0.0
    if name == "answer_in_question":
        text = rec["question"] + f" (Hint: it is {fmt(rec['answer']) if numeric else rec['answer']}.)"
        rec["question"] = data["question"]["text"] = text
        return rec, data, None, 0.0
    if name == "unreadable_numbers":
        for g in sc["gauges"]:
            for ring in g["rings"]:
                for lab in ring["labels"]:
                    lab["h"] *= 0.3
        return rec, data, sc, 0.0
    if name == "camera_too_steep":
        cam = sc["camera"]
        cam["pitch"], cam["yaw"] = 60.0, 0.0
        cam["tilt"] = C.tilt_deg(60.0, 0.0)
        sc["H"] = C.homography(cam, D.content_points(sc), sc["canvas"][0], sc["canvas"][1])
        return rec, data, sc, 0.0
    if name == "data_edited_after_render":
        q, g, ring, nd = _asked(data)
        nd["angle"] += 3.0
        return rec, data, "stale", 0.0
    if name == "trap_inside_tolerance":
        if not data["traps"]:
            return None
        data["traps"][0]["answer"] = rec["answer"]
        rec["traps"] = data["traps"]
        return rec, data, None, 0.0
    raise ValueError(name)


def run_mutation(name: str, rec: dict, task_dir: Path) -> dict | None:
    data_bytes = (task_dir / rec["data"]).read_bytes()
    png = (task_dir / rec["image"]).read_bytes()
    data = json.loads(data_bytes)
    m = _mutate(name, rec, data)
    if m is None:
        return None
    rec2, data2, scene, offset = m
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "data").mkdir()
        (tmp / "images").mkdir()
        if scene == "stale":  # the data changed after generation; the hashes still describe the original
            (tmp / rec2["data"]).write_bytes(_canon(data2))
            (tmp / rec2["image"]).write_bytes(png)
            res = run_checks(rec2, tmp)
        else:
            new_data = _canon(data2)
            (tmp / rec2["data"]).write_bytes(new_data)
            rec2["data_sha256"] = sha256(new_data)
            with _buggy_renderer(offset) if offset else contextlib.nullcontext():
                new_png = R.render(data2["scene"]) if scene is not None else png
                (tmp / rec2["image"]).write_bytes(new_png)
                rec2["image_sha256"] = sha256(new_png)
                rec2["pixels_sha256"] = pixels_sha256(new_png)
                res = run_checks(rec2, tmp)
    s = summary(res)
    failed = [k for k, ok in s.items() if not ok]
    return {"mutation": name, "task_id": rec["task_id"], "caught": bool(failed), "caught_by": failed}
