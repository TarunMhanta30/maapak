"""What the web app (and the static site) shows, as plain functions returning JSON-ready dicts."""
from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
HEAVY = threading.Lock()   # rendering and reading are CPU-bound and use matplotlib: one at a time

NAMES = {"nvidia/nemotron-3.5-super-vl:free": "Nemotron 3.5 Super VL",
         "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free": "Nemotron 3 Nano Omni",
         "google/gemma-4-26b-a4b-it:free": "Gemma 4 26B", "google/gemma-4-31b-it:free": "Gemma 4 31B"}
STAGE_CAPTIONS = {"1": "Dial found", "2": "Camera tilt removed", "3": "Printed numbers read", "4": "Needle measured"}
TYPE_NAMES = {"read_value": "Read one needle", "dual_scale": "Two scales", "peak_hold": "Needle or peak pointer",
              "offset_scale": "Scale not starting at 0", "safety_panel": "Which boiler is over?"}
TRAP_NAMES = {"nearest_number": "printed number nearest the needle", "scale_midpoint": "middle of the scale",
              "one_number_low": "one printed number too low", "one_number_high": "one printed number too high",
              "other_scale": "read the other scale", "other_pointer": "read the other pointer",
              "counted_from_zero": "counted from zero", "dropped_minus_sign": "dropped the minus sign",
              "most_deflected_needle": "needle turned furthest", "closest_safe_boiler": "boiler closest to its limit",
              "no_answer": "no final answer", "api_error": "no reply", "other": "other misreading"}


def display_name(m: str) -> str:
    if m in NAMES:
        return NAMES[m]
    return m.split("/")[-1].replace(":free", "").replace("-", " ")


def _tasks(folder: Path) -> list[dict]:
    from factory.build import load_tasks
    return load_tasks(folder) if (folder / "tasks.jsonl").exists() else []


def _summary(results: Path) -> dict | None:
    if not (results / "analysis.csv").exists():
        return None
    from eval.report import summarise
    return summarise(results)


def _task_cards(tasks: list[dict], summ: dict | None, folder: str) -> list[dict]:
    out = []
    for t in tasks:
        per = (summ or {}).get("per_task", {}).get(t["task_id"], {})
        answers = {}
        for m, e in per.items():
            mode = (e.get("mode") or "").split("|")[0]
            answers[m] = {"answer": e.get("parsed", ""), "correct": bool(e.get("correct")),
                          "state": e.get("state", "correct" if e.get("correct") else "wrong"),
                          "mode": mode, "mode_name": TRAP_NAMES.get(mode, mode)}
        out.append({"task_id": t["task_id"], "type": t["question_type"], "type_name": TYPE_NAMES.get(
            t["question_type"], t["question_type"]), "level": t["difficulty"], "style": t["style"],
                    "question": t["question"], "answer": t["answer"], "tolerance": t.get("tolerance_abs"),
                    "unit": t.get("unit", ""), "image": f"{folder}/{t['image']}",
                    "traps": [{"kind": x["kind"], "name": TRAP_NAMES.get(x["kind"], x["kind"]), "answer": x["answer"]}
                              for x in t.get("traps", [])],
                    "checks": t.get("checks", {}), "answers": answers})
    return out


def overview(root: Path = ROOT) -> dict:
    from app import review
    from eval.report import READER
    from factory.readme import findings_section
    final, pilot = _summary(root / "results/final"), _summary(root / "results/pilot")
    findings = findings_section(final, pilot) if final else ""
    items = [ln[3:].strip() for ln in findings.splitlines() if ln[:3] in {f"{i}. " for i in range(1, 10)}]
    models = (final or {}).get("models", [])
    return {
        "reader_key": READER,
        "models": [{"id": m, "name": display_name(m)} for m in models],
        "pilot_models": [{"id": m, "name": display_name(m)} for m in (pilot or {}).get("models", [])],
        "final": final, "pilot": pilot, "findings": items,
        "tasks": _task_cards(_tasks(root / "tasks/final"), final, "tasks/final"),
        "pilot_tasks": _task_cards(_tasks(root / "tasks/pilot"), pilot, "tasks/pilot"),
        "hand_check": review.load(root / "tasks/final/hand_check.json"),
        "types": TYPE_NAMES, "has_key": bool(os.environ.get("OPENROUTER_API_KEY", "").strip()),
    }


# ---- reading --------------------------------------------------------------------------------------------------
MAX_PIXELS = 60_000_000   # larger uploads are refused before they are decoded


def load_rgb(raw: bytes) -> np.ndarray:
    img = Image.open(io.BytesIO(raw))
    w, h = img.size
    if w * h > MAX_PIXELS:
        raise ValueError(f"the image is {w}x{h} pixels; {MAX_PIXELS // 1_000_000} megapixels at most")
    if max(w, h) > 1600:   # JPEGs decode straight at a reduced size (less memory on a small server)
        k = 1600 / max(w, h)
        img.draft("RGB", (round(w * k), round(h * k)))
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:  # noqa: BLE001  (a broken EXIF block is not a reason to refuse the photo)
        pass
    img = img.convert("RGB")
    if max(img.size) > 1600:
        k = 1600 / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    return np.asarray(img)


def _jpeg(arr: np.ndarray, quality: int = 84) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(arr).convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def read(raw: bytes, question: str = "", limit: float | None = None) -> dict:
    """The MAAPAK reader on one image. Returns the answer, a SAFE/UNSAFE verdict against an optional limit, the
    readings of every dial and the stage images (JPEG bytes)."""
    from reader import viz
    from reader.pipeline import answer, pick_ring, value_on
    rgb = load_rgb(raw)
    q = question.strip() or "What does the needle read?"
    t0 = time.time()
    with HEAVY:
        res = answer(rgb, q)
        st = viz.stages(rgb, res)
    readings, plates = [], []
    for i, d in enumerate(res.get("dials", [])):
        if not d.get("ok"):
            readings.append({"dial": i + 1, "ok": False, "reason": d.get("reason", "not readable")})
            continue
        for kind, p in d["pointers"].items():
            for ring in d["rings"]:
                if ring.get("ok"):
                    v, sd = value_on(ring, p)
                    readings.append({"dial": i + 1, "ok": True, "pointer": kind, "scale": ring["color"],
                                     "value": round(float(v), 4), "pm": round(float(2.5 * sd), 4)})
        if d.get("plate"):
            plates.append({"dial": i + 1, "tag": d["plate"].get("tag"), "max": d["plate"].get("max")})
    verdict = None
    if limit is not None:
        d = (res.get("dials") or [{}])[0]
        ring = pick_ring(d, None)[0] if d.get("ok") else None
        if ring and "main" in d.get("pointers", {}):
            v, sd = value_on(ring, d["pointers"]["main"])
            e = 2.5 * sd
            verdict = {"limit": limit, "value": round(float(v), 4), "pm": round(float(e), 4),
                       "state": "UNSAFE" if v - e > limit else ("SAFE" if v + e < limit else "CHECK MANUALLY")}
        else:
            verdict = {"limit": limit, "state": "CHECK MANUALLY", "value": None, "pm": None}
    single = len(res.get("dials", [])) <= 1
    stages = []
    for name, arr in st.items():
        num = name.split("_")[0]
        if not single and num in ("2", "3"):
            continue    # on a panel, show where each dial is and what each needle reads
        cap = STAGE_CAPTIONS.get(num, name)
        if not single and "dial" in name:
            cap += f" (dial {name.rsplit('dial', 1)[1]})"
        stages.append({"name": name, "caption": cap, "jpeg": _jpeg(arr)})
    ans = res.get("answer")
    if isinstance(ans, (float, np.floating)):
        ans = round(float(ans), 4)
    return {"status": res.get("status"), "answer": ans, "reason": res.get("reason", ""), "question": q,
            "readings": readings, "plates": plates, "verdict": verdict, "stages": stages,
            "seconds": round(time.time() - t0, 2)}


def to_json(result: dict) -> dict:
    """Stage images as data URLs (for the live app)."""
    out = dict(result)
    out["stages"] = [{"name": s["name"], "caption": s["caption"],
                      "src": "data:image/jpeg;base64," + base64.b64encode(s["jpeg"]).decode()}
                     for s in result["stages"]]
    return out


# ---- the factory -----------------------------------------------------------------------------------------------
def build(template: str, difficulty: int, seed: int, style: str | None, root: Path = ROOT, tries: int = 20,
          out_rel: str = "out/factory") -> dict:
    """Build a task the way the factory does: from the given seed upward, the first seed whose task passes every
    check. The seeds that were skipped, and why, are returned too."""
    from factory.build import build_task
    from gen.families.gauge.templates import TaskRejected
    out = root / out_rel
    t0 = time.time()
    skipped, rec = [], None
    with HEAVY:
        for s in range(int(seed), int(seed) + tries):
            try:
                rec = build_task(template, s, int(difficulty), style or None, out)
            except TaskRejected as e:
                skipped.append({"seed": s, "why": str(e)[:160]})
                rec = None
                continue
            if rec.get("checks_passed"):
                break
            skipped.append({"seed": s, "why": "failed " + ", ".join(k for k, ok in rec["checks"].items() if not ok)})
            rec = None
    if rec is None:
        return {"ok": False, "reason": f"no fair task in seeds {seed}-{int(seed) + tries - 1}", "skipped": skipped,
                "seconds": round(time.time() - t0, 2)}
    reader = None
    try:   # the 10th check ran the MAAPAK reader on the finished picture
        ra = json.loads((out / rec["check_file"]).read_text(encoding="utf-8")).get("reader_agrees", {})
        reader = {"answer": ra.get("reader_answer"), "abstained": bool(ra.get("abstained")), "agrees": bool(ra.get("pass"))}
    except (OSError, ValueError):
        pass
    return {"ok": True, "seed": rec["seed"], "level": int(difficulty), "skipped": skipped, "task_id": rec["task_id"],
            "question": rec["question"], "answer": rec["answer"], "tolerance": rec.get("tolerance_abs"),
            "unit": rec.get("unit", ""), "style": rec.get("style"), "reader": reader,
            "check_file": f"{out_rel}/{rec['check_file']}",
            "image": f"{out_rel}/{rec['image']}", "checks": rec["checks"], "problems": rec.get("problems", []),
            "traps": [{"kind": x["kind"], "name": TRAP_NAMES.get(x["kind"], x["kind"]), "answer": x["answer"]}
                      for x in rec.get("traps", [])], "seconds": round(time.time() - t0, 2)}


# ---- asking a model live (needs the key; one free request each) -------------------------------------------------
def ask(raw: bytes, question: str, model: str, root: Path = ROOT) -> dict:
    from eval.client import CallFailed, OpenRouter, reply_text
    from eval.prompt import HINTS, PROMPT_TEMPLATE, extract
    kind = "label" if question.lower().startswith("which") else "number"
    prompt = PROMPT_TEMPLATE.format(question=question.strip(), hint=HINTS[kind])
    buf = io.BytesIO()
    Image.fromarray(load_rgb(raw)).save(buf, "PNG")
    t0 = time.time()
    client = OpenRouter(root / "results/cache", log=lambda *a: None)
    try:
        resp = client.call(model, prompt, buf.getvalue())
    except CallFailed as e:
        return {"ok": False, "error": str(e)[:300], "seconds": round(time.time() - t0, 1)}
    text, finish, _ = reply_text(resp)
    return {"ok": True, "model": model, "name": display_name(model), "answer": extract(text, kind), "text": text[-1500:],
            "finish": finish, "cached": bool(resp.get("_cached")), "seconds": round(time.time() - t0, 1)}
