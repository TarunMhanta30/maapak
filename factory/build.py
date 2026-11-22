"""Build tasks: data JSON first, image rendered from that file, every check run, everything hashed.

A task folder holds
  tasks.jsonl          accepted tasks, one JSON object per line (the organisers' format)
  data/<id>.json       the structured data of each task (scene, question, answer, traps)
  images/<id>.png      the image, rendered from the data JSON
  checks/<id>.json     the full results of every automatic check
  solutions/<id>.png   the same image with the answer's cords highlighted (for the hand check and demo)
  rejected.jsonl       tasks that failed a check, with the reasons (pool and selection runs)
  generation_log.json  the funnel: how many were generated, rejected by which check, accepted
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from gen.families.rack import render as R
from gen.families.rack.templates import GENERATOR_VERSION, TaskRejected, make_task_data, solution_cables
from validate.checks import pixels_sha256, run_checks, sha256, summary


def canonical_json(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def task_id(template: str, difficulty: int, style: str, seed: int) -> str:
    return f"rack-{template}-d{difficulty}-{style}-s{seed:05d}"


def build_task(template: str, seed: int, difficulty: int, style: str | None, out: Path,
               knob_overrides: dict | None = None, check: bool = True, solution: bool = True) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for sub in ("data", "images", "checks", "solutions"):
        (out / sub).mkdir(exist_ok=True)
    t0 = time.time()
    data = make_task_data(template, seed, difficulty, style, knob_overrides)
    tid = task_id(template, difficulty, data["style"], seed)
    data["task_id"] = tid
    data_bytes = canonical_json(data)
    data_path = out / "data" / f"{tid}.json"
    data_path.write_bytes(data_bytes)                      # 1. data first
    stored = json.loads(data_path.read_bytes())            # 2. the image is drawn from the file on disk
    png = R.render(stored["scene"], stored["style"])
    img_path = out / "images" / f"{tid}.png"
    img_path.write_bytes(png)
    q = stored["question"]
    rec = {
        "task_id": tid,
        "image": f"images/{tid}.png",
        "question": q["text"],
        "answer": q["answer"],
        "answer_type": q["answer_type"],
        "question_type": template,
        "family": stored["family"],
        "template": template,
        "difficulty": int(difficulty),
        "style": stored["style"],
        "seed": int(seed),
        "knob_overrides": knob_overrides or {},
        "generator_version": GENERATOR_VERSION,
        "data": f"data/{tid}.json",
        "data_sha256": sha256(data_bytes),
        "image_sha256": sha256(png),
        "pixels_sha256": pixels_sha256(png),
        "references": stored["references"],
        "traps": stored["traps"],
        "stats": stored["stats"],
        "build_seconds": None,
    }
    if solution:
        (out / "solutions" / f"{tid}.png").write_bytes(
            R.render(stored["scene"], stored["style"], highlight=solution_cables(stored)))
    if check:
        res = run_checks(rec, out)
        (out / "checks" / f"{tid}.json").write_bytes(canonical_json(res))
        rec["checks"] = summary(res)
        rec["checks_passed"] = all(rec["checks"].values())
        rec["check_file"] = f"checks/{tid}.json"
        rec["problems"] = [f"{k}: {p}" for k, v in res.items() for p in v.get("problems", [])][:12]
    rec["build_seconds"] = round(time.time() - t0, 2)
    return rec


def _write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=False) + "\n" for r in rows),
                    encoding="utf-8")


def _clean_record(rec: dict) -> dict:
    out = {k: v for k, v in rec.items() if k not in ("problems", "build_seconds")}
    return out


def build_from_spec(spec: dict, out: Path, log=print) -> dict:
    """Run a spec. Two rules:
      first_valid  for each entry, try seeds upward from seed_start and keep the first n that pass every
                   check (the selection rule for the reported set, fixed before any model is run)
      all          build every listed seed and keep the ones that pass (pools and pilots)
    """
    out.mkdir(parents=True, exist_ok=True)
    accepted, rejected = [], []
    funnel = {"generated": 0, "generation_failed": 0, "accepted": 0, "rejected_by": {}}
    t0 = time.time()
    for e in spec["entries"]:
        template, diff, style = e["template"], int(e["difficulty"]), e.get("style")
        overrides = e.get("knob_overrides") or spec.get("knob_overrides") or {}
        if spec.get("rule", "all") == "first_valid":
            seeds = range(int(e["seed_start"]), int(e["seed_start"]) + int(spec.get("max_seeds_per_entry", 60)))
            need = int(e.get("n", 1))
        else:
            seeds = e["seeds"] if "seeds" in e else range(int(e["seed_start"]), int(e["seed_start"]) + int(e["count"]))
            need = None
        got = 0
        for seed in seeds:
            if need is not None and got >= need:
                break
            try:
                rec = build_task(template, int(seed), diff, style, out, overrides)
            except TaskRejected as ex:
                funnel["generation_failed"] += 1
                rejected.append({"template": template, "seed": int(seed), "difficulty": diff, "style": style,
                                 "problems": [f"generator: {ex}"]})
                continue
            funnel["generated"] += 1
            if rec["checks_passed"]:
                accepted.append(_clean_record(rec))
                funnel["accepted"] += 1
                got += 1
                log(f"  accepted {rec['task_id']}  answer={rec['answer']!r}  ({rec['build_seconds']}s)")
            else:
                for k, ok in rec["checks"].items():
                    if not ok:
                        funnel["rejected_by"][k] = funnel["rejected_by"].get(k, 0) + 1
                rejected.append({"task_id": rec["task_id"], "template": template, "seed": int(seed),
                                 "difficulty": diff, "style": rec["style"], "failed": [k for k, ok in
                                                                                     rec["checks"].items() if not ok],
                                 "problems": rec["problems"]})
                for sub in ("images", "data", "solutions"):
                    p = out / sub / f"{rec['task_id']}.{'json' if sub == 'data' else 'png'}"
                    if p.exists() and spec.get("drop_rejected_files", True):
                        p.unlink()
                log(f"  rejected {rec['task_id']}: {', '.join(k for k, ok in rec['checks'].items() if not ok)}")
        if need is not None and got < need:
            log(f"  WARNING: only {got} of {need} valid tasks for {template} d{diff} {style}")
    _write_jsonl(out / "tasks.jsonl", accepted)
    _write_jsonl(out / "rejected.jsonl", rejected)
    funnel["seconds"] = round(time.time() - t0, 1)
    funnel["spec"] = spec
    funnel["generator_version"] = GENERATOR_VERSION
    (out / "generation_log.json").write_text(json.dumps(funnel, indent=2), encoding="utf-8")
    return funnel


def load_tasks(folder: Path) -> list[dict]:
    rows = []
    for line in (folder / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows
