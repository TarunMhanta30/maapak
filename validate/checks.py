"""Every automatic check a task must pass before it can be used. An invalid task is dropped and its
reasons are logged; it is never counted as a model failure.

  schema                 required fields and types in the task record and the data JSON
  data_first             the data JSON is unchanged since generation, and re-rendering it gives the
                         stored PNG byte for byte (the image is a pure function of the data)
  independent_answer     a separately written solver recomputes the answer from the data JSON
  unique_answer          the question has exactly one correct answer
  pixel_solver           a computer-vision tracer recovers the answer from the PNG alone
  render_matches_data    an independent rasteriser confirms every cord is drawn where the data says,
                         in its colour, with both plugs visible
  fair_geometry          clean crossings (>= 30 deg, cords straight there), no merges, no hidden plugs or
                         labels, no kinks or loops
  legible_at_model_size  OCR reads every label the answer depends on at the size a model sees
  answer_not_in_question the answer is not written in the question
  shortcut_resistant     no non-tracing shortcut (straight across, the panel's own number, counting every
                         cord) gives the answer
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from gen.families.rack import render as R

from . import fairness, ocr, render_check, solvers
from .pixel_tracer import PixelTracer, start_ports_for

TASK_FIELDS = {"task_id": str, "image": str, "question": str, "answer_type": str, "seed": int,
               "generator_version": str, "data": str, "data_sha256": str, "image_sha256": str,
               "question_type": str}
ANSWER_TYPES = ("number", "integer", "label", "multiple_choice", "sequence")
CHECK_ORDER = ("schema", "data_first", "independent_answer", "unique_answer", "pixel_solver",
               "render_matches_data", "fair_geometry", "legible_at_model_size", "answer_not_in_question",
               "shortcut_resistant")


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def pixels_sha256(png: bytes) -> str:
    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    return sha256(arr.tobytes())


def _schema(rec, data):
    probs = []
    for k, typ in TASK_FIELDS.items():
        if not isinstance(rec.get(k), typ):
            probs.append(f"task field {k} missing or not {typ.__name__}")
    if rec.get("answer_type") not in ANSWER_TYPES:
        probs.append("answer_type not allowed")
    a = rec.get("answer")
    if rec.get("answer_type") == "integer" and not (isinstance(a, int) and not isinstance(a, bool)):
        probs.append("integer answer is not an integer")
    if rec.get("answer_type") == "label" and not isinstance(a, str):
        probs.append("label answer is not a string")
    for k in ("family", "template", "difficulty", "seed", "style", "generator_version", "scene", "question",
              "traps", "references"):
        if k not in data:
            probs.append(f"data JSON has no {k}")
    if data.get("question", {}).get("answer") != a:
        probs.append("answer differs between the task record and the data JSON")
    if data.get("question", {}).get("text") != rec.get("question"):
        probs.append("question differs between the task record and the data JSON")
    if len(data.get("references", [])) < 1:
        probs.append("no real-world reference cited")
    return {"pass": not probs, "problems": probs}


def _data_first(rec, data_bytes, png_bytes):
    probs = []
    if sha256(data_bytes) != rec["data_sha256"]:
        probs.append("data JSON changed since generation")
    data = json.loads(data_bytes)
    again = R.render(data["scene"], data["style"])
    same_bytes = again == png_bytes
    same_pixels = same_bytes or pixels_sha256(again) == pixels_sha256(png_bytes)
    if not same_pixels:
        probs.append("re-rendering the data JSON does not reproduce the image")
    if sha256(png_bytes) != rec["image_sha256"]:
        probs.append("image changed since generation")
    return {"pass": not probs, "problems": probs, "same_bytes": same_bytes, "same_pixels": same_pixels}


def _independent(rec, data):
    try:
        got = solvers.answer_from_links(data, solvers.links_from_data(data))
    except solvers.Unsolvable as e:
        return {"pass": False, "problems": [f"solver: {e}"]}
    ok = got == rec["answer"]
    return {"pass": ok, "solver_answer": got, "problems": [] if ok else [f"solver says {got!r}"]}


def _pixel(rec, data, rgb):
    tr = PixelTracer(rgb, data)
    starts = start_ports_for(data, tr)
    links, failed = tr.links_from(starts)
    out = {"traced": len(links), "abstained": failed, "occupied_from_pixels": len(tr.occupied)}
    truth_occ = {k for c in data["scene"]["cables"] for k in (c["a"], c["b"])}
    relevant = {k for k in truth_occ if k.split(":")[0] in {s.split(":")[0] for s in starts}}
    seen_rel = {k for k in tr.occupied if k.split(":")[0] in {s.split(":")[0] for s in starts}}
    if relevant != seen_rel:
        out["problems"] = ["plugs seen in the picture differ from the data: "
                           + ", ".join(sorted(relevant ^ seen_rel)[:5])]
        out["pass"] = False
        return out
    if failed:
        out["problems"] = [f"tracer could not follow {len(failed)} cord(s) (task rejected, conservative)"]
        out["pass"] = False
        return out
    try:
        got = solvers.answer_from_links(data, links)
    except solvers.Unsolvable as e:
        out.update({"pass": False, "problems": [f"pixel links unsolvable: {e}"]})
        return out
    out["pixel_answer"] = got
    out["pass"] = got == rec["answer"]
    out["problems"] = [] if out["pass"] else [f"pixel solver says {got!r}"]
    return out


def _not_in_question(rec):
    a = rec["answer"]
    toks = re.findall(r"[A-Za-z0-9\-]+", rec["question"])
    hit = str(a) in toks
    return {"pass": not hit, "problems": [f"answer {a!r} appears in the question"] if hit else []}


def _shortcuts(rec, data):
    preds = solvers.shortcut_predictions(data)
    hits = {k: v for k, v in preds.items() if v == rec["answer"]}
    return {"pass": not hits, "predictions": preds,
            "problems": [f"shortcut {k} gives the answer" for k in hits]}


def run_checks(rec: dict, task_dir: Path) -> dict:
    """Run every check; returns {name: result}. Each result has pass and problems."""
    data_path = task_dir / rec["data"]
    img_path = task_dir / rec["image"]
    data_bytes = data_path.read_bytes()
    png = img_path.read_bytes()
    data = json.loads(data_bytes)
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    res = {}
    res["schema"] = _schema(rec, data)
    res["data_first"] = _data_first(rec, data_bytes, png)
    res["independent_answer"] = _independent(rec, data)
    u_ok, u_why = solvers.uniqueness(data)
    res["unique_answer"] = {"pass": u_ok, "detail": u_why, "problems": [] if u_ok else [u_why]}
    res["pixel_solver"] = _pixel(rec, data, rgb)
    res["render_matches_data"] = render_check.check_render(data, rgb)
    res["fair_geometry"] = fairness.check_geometry(data)
    res["legible_at_model_size"] = ocr.check_legibility(data, rgb)
    res["answer_not_in_question"] = _not_in_question(rec)
    res["shortcut_resistant"] = _shortcuts(rec, data)
    return {k: res[k] for k in CHECK_ORDER}


def summary(results: dict) -> dict:
    return {k: bool(v["pass"]) for k, v in results.items()}
