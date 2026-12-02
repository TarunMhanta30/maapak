"""Every automatic check a task must pass before it can be used. An invalid task is dropped and its reasons
are logged; it is never counted as a model failure.

  schema                 required fields and types in the task record and the data JSON; a number answer
                         has tolerance_abs and the question states it
  data_first             the data JSON is unchanged since generation, and re-rendering it gives the stored
                         PNG pixel for pixel (the image is a pure function of the data)
  independent_answer     a separately written solver re-reads the dial from the data (printed numbers and
                         pointer angles) and must get the same answer
  unique_answer          exactly one pointer and one scale match the question; on a panel exactly one
                         boiler is over its maximum, every gauge at least one small tick (twice the numeric tolerance) from its limit
  reader_agrees          MAAPAK's reader, given only the PNG and the question, either gives the same answer
                         (within tolerance) or abstains; a confident different answer fails the task
  render_matches_data    each pointer is found in the clean render within 1 degree of the data
  fair_geometry          tilt, framing, glare, covered numbers, tick spacing at model size, pointer gaps
  legible_at_model_size  Tesseract reads every text the answer depends on at 768 px short side
  answer_not_in_question the answer is not written in the question
  shortcut_resistant     no trap (other scale, other pointer, counting from zero, nearest printed number,
                         scale midpoint, most-deflected needle) lands inside the answer's tolerance
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from gen.families.gauge import render as R

from . import fairness, ocr, render_check, solver

TASK_FIELDS = {"task_id": str, "image": str, "question": str, "answer_type": str, "seed": int,
               "generator_version": str, "data": str, "data_sha256": str, "image_sha256": str,
               "question_type": str}
ANSWER_TYPES = ("number", "integer", "label", "multiple_choice", "sequence")
CHECK_ORDER = ("schema", "data_first", "independent_answer", "unique_answer", "reader_agrees",
               "render_matches_data", "fair_geometry", "legible_at_model_size", "answer_not_in_question",
               "shortcut_resistant")
PENDING = ()


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pixels_sha256(png: bytes) -> str:
    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    return sha256(arr.tobytes())


def _schema(rec: dict, data: dict) -> dict:
    probs = []
    for k, typ in TASK_FIELDS.items():
        if not isinstance(rec.get(k), typ):
            probs.append(f"task field {k} missing or not {typ.__name__}")
    at, a = rec.get("answer_type"), rec.get("answer")
    if at not in ANSWER_TYPES:
        probs.append("answer_type not allowed")
    if at == "number":
        if not isinstance(a, (int, float)) or isinstance(a, bool):
            probs.append("number answer is not a number")
        tol = rec.get("tolerance_abs")
        if not isinstance(tol, (int, float)) or tol <= 0:
            probs.append("number answer without a positive tolerance_abs")
        elif f"±{tol:g}" not in rec.get("question", "") and f"±{R_fmt(tol)}" not in rec.get("question", ""):
            probs.append("the question does not state the tolerance")
    if at == "label" and not isinstance(a, str):
        probs.append("label answer is not a string")
    for k in ("family", "template", "difficulty", "seed", "style", "generator_version", "scene", "question",
              "traps", "references", "asked"):
        if k not in data:
            probs.append(f"data JSON has no {k}")
    dq = data.get("question", {})
    if dq.get("answer") != a:
        probs.append("answer differs between the task record and the data JSON")
    if dq.get("text") != rec.get("question"):
        probs.append("question differs between the task record and the data JSON")
    if dq.get("tolerance_abs") != rec.get("tolerance_abs"):
        probs.append("tolerance differs between the task record and the data JSON")
    if not data.get("references"):
        probs.append("no real-world reference cited")
    return {"pass": not probs, "problems": probs}


def R_fmt(v: float) -> str:
    from gen.families.gauge.scale import fmt
    return fmt(v)


def _data_first(rec: dict, data_bytes: bytes, png: bytes) -> dict:
    probs = []
    if sha256(data_bytes) != rec["data_sha256"]:
        probs.append("data JSON changed since generation")
    data = json.loads(data_bytes)
    again = R.render(data["scene"])
    same_bytes = again == png
    same_pixels = same_bytes or pixels_sha256(again) == pixels_sha256(png)
    if not same_pixels:
        probs.append("re-rendering the data JSON does not reproduce the image")
    if sha256(png) != rec["image_sha256"]:
        probs.append("image changed since generation")
    return {"pass": not probs, "problems": probs, "same_bytes": same_bytes, "same_pixels": same_pixels}


def _independent(rec: dict, data: dict) -> dict:
    try:
        got = solver.solve(data)
    except solver.Unsolvable as e:
        return {"pass": False, "problems": [f"solver: {e}"]}
    ok = solver.same(got, rec["answer"])
    return {"pass": ok, "solver_answer": got if isinstance(got, str) else round(float(got), 6),
            "problems": [] if ok else [f"solver reads {got!r}, the answer key says {rec['answer']!r}"]}


def _unique(data: dict) -> dict:
    sc, q = data["scene"], data["question"]
    probs = []
    if data["template"] == "safety_panel":
        over, close = [], []
        for g in sc["gauges"]:
            ring = g["rings"][0]
            m = ring["minor"]
            plate = next((p for p in sc["plates"] if p["lines"][0]["text"] == g["tag"]), None)
            if plate is None:
                probs.append(f"no plate for {g['tag']}")
                continue
            limit = float(re.match(r"MAX\s+(-?[\d.]+)", plate["lines"][1]["text"]).group(1))
            mains = [n for n in g["needles"] if n["kind"] == "main"]
            if not mains:
                continue
            v = solver.ring_reading(ring, mains[0]["angle"])
            if v > limit:
                over.append(g["tag"])
            if abs(v - limit) < 1 * m - 1e-9:   # one small tick = 2x the numeric tolerance (1.1.0; was 2)
                close.append(g["tag"])
        if len(over) != 1:
            probs.append(f"{len(over)} boilers are over their maximum (need exactly 1)")
        if close:
            probs.append("within one small tick of the limit: " + ", ".join(close))
        tags = [g["tag"] for g in sc["gauges"]]
        if len(set(tags)) != len(tags):
            probs.append("two gauges share a tag")
        for g in sc["gauges"]:
            kinds = [n["kind"] for n in g["needles"]]
            if kinds.count("main") != 1:
                probs.append(f"{g['tag']} has {kinds.count('main')} main pointers")
    else:
        g = sc["gauges"][0]
        rings = [r for r in g["rings"] if r["unit"] == q["unit"]]
        if len(rings) != 1:
            probs.append(f"{len(rings)} scales are in {q['unit']}")
        kinds = [n["kind"] for n in g["needles"]]
        for k in set(kinds):
            if kinds.count(k) != 1:
                probs.append(f"{kinds.count(k)} {k} pointers on one dial")
        if len(g["needles"]) > 1:
            a = [n["angle"] for n in g["needles"]]
            if abs((a[0] - a[1] + 180) % 360 - 180) < fairness.MIN_POINTER_GAP:
                probs.append("the two pointers are too close to tell apart")
    return {"pass": not probs, "problems": probs}


def _not_in_question(rec: dict) -> dict:
    a = rec["answer"]
    q = rec["question"]
    if isinstance(a, str):
        hit = a.lower() in re.findall(r"[a-z0-9\-]+", q.lower())
    else:
        nums = [float(x) for x in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?", q.replace("±", " "))]
        tol = rec.get("tolerance_abs") or 0
        hit = any(abs(n - a) <= max(tol / 10, 1e-9) for n in nums)
    return {"pass": not hit, "problems": [f"the answer {a!r} is written in the question"] if hit else []}


def _shortcuts(rec: dict, data: dict) -> dict:
    a = rec["answer"]
    hits = []
    for t in data.get("traps", []):
        if isinstance(a, str):
            if str(t["answer"]).lower() == a.lower():
                hits.append(t["kind"])
        elif abs(float(t["answer"]) - a) <= rec["tolerance_abs"] + 1e-9:
            hits.append(t["kind"])
    return {"pass": not hits, "traps": {t["kind"]: t["answer"] for t in data.get("traps", [])},
            "problems": [f"the trap {k} lands inside the answer's tolerance" for k in hits]}


def maapak_reader(rec: dict, data: dict, rgb: np.ndarray) -> dict:
    """The 10th check: an independent solver that works from the pixels, as a model would."""
    from reader.pipeline import answer
    r = answer(rgb, rec["question"])
    if r["status"] != "ANSWERED":
        return {"pass": True, "abstained": True, "reason": r.get("reason", ""), "problems": []}
    a = r["answer"]
    if rec["answer_type"] == "number":
        ok = abs(float(a) - float(rec["answer"])) <= float(rec["tolerance_abs"]) + 1e-9
        shown = round(float(a), 4)
    else:
        ok = str(a) == str(rec["answer"])
        shown = a
    return {"pass": ok, "abstained": False, "reader_answer": shown,
            "problems": [] if ok else [f"the reader reads {shown!r} from the image, the answer key says {rec['answer']!r}"]}


def run_checks(rec: dict, task_dir: Path, reader=maapak_reader) -> dict:
    """Run every check; returns {name: result}. Each result has pass and problems."""
    data_bytes = (task_dir / rec["data"]).read_bytes()
    png = (task_dir / rec["image"]).read_bytes()
    data = json.loads(data_bytes)
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    res = {}
    res["schema"] = _schema(rec, data)
    res["data_first"] = _data_first(rec, data_bytes, png)
    res["independent_answer"] = _independent(rec, data)
    res["unique_answer"] = _unique(data)
    if reader is None:
        res["reader_agrees"] = {"pass": None, "problems": [], "note": "not run"}
    else:
        res["reader_agrees"] = reader(rec, data, rgb)
    res["render_matches_data"] = render_check.check_render(data, R.render_array(data["scene"], effects=False))
    res["fair_geometry"] = fairness.check_geometry(data)
    res["legible_at_model_size"] = ocr.check_legibility(data, rgb)
    res["answer_not_in_question"] = _not_in_question(rec)
    res["shortcut_resistant"] = _shortcuts(rec, data)
    return {k: res[k] for k in CHECK_ORDER}


def summary(results: dict) -> dict:
    """{check: True/False}, leaving out checks that were not run."""
    return {k: bool(v["pass"]) for k, v in results.items() if v.get("pass") is not None}
