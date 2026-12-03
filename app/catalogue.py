"""The task factory for the online copies of the app (GitHub Pages, Render), which cannot build tasks: every
question type x level for a range of seeds, built ahead by the same factory, the same skipping of unfair seeds and
the same 10 checks as the live builder. Only a display copy of each image (WebP) and its record are kept, in
site/factory/; `maapak site` keeps that folder."""
from __future__ import annotations

import json
import multiprocessing
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

LEVELS = (1, 2, 3)
OUT_REL = "out/catalogue"     # full builds (PNG, data, checks); removed once the display copies are written


def _one(job):
    template, level, seed, root = job
    from app import api
    t0 = time.time()
    r = api.build(template, level, seed, None, Path(root), out_rel=OUT_REL)
    r["build_seconds"] = round(time.time() - t0, 2)
    return template, level, seed, r


def build_catalogue(root: Path, seeds: list[int], workers: int = 3, log=print, templates=None,
                    levels=LEVELS) -> dict:
    from PIL import Image
    from gen.families.gauge.templates import GENERATOR_VERSION, TEMPLATES
    TEMPLATES = tuple(templates or TEMPLATES)
    root = Path(root)
    site = root / "site" / "factory"
    if site.exists():
        shutil.rmtree(site)
    (site / "img").mkdir(parents=True)
    jobs = [(t, lv, s, str(root)) for t in TEMPLATES for lv in levels for s in seeds]
    log(f"building {len(jobs)} tasks ({len(TEMPLATES)} question types x {len(levels)} levels x seeds "
        f"{seeds[0]}-{seeds[-1]}) with {workers} workers; every task must pass all 10 checks")
    t0 = time.time()
    tasks, index, done = {}, {}, 0
    # fresh worker processes (spawn): forking a process that already runs threads can deadlock
    with ProcessPoolExecutor(max_workers=max(1, workers), mp_context=multiprocessing.get_context("spawn")) as ex:
        for template, level, seed, r in ex.map(_one, jobs):
            done += 1
            key = f"{template}|{level}|{seed}"
            index[key] = {"task_id": r.get("task_id"), "skipped": r.get("skipped", []), "reason": r.get("reason", ""),
                          "seconds": r["build_seconds"]}
            if r["ok"] and r["task_id"] not in tasks:
                with Image.open(root / r["image"]) as im:
                    im.convert("RGB").save(site / "img" / f"{r['task_id']}.webp", "WEBP", quality=82, method=6)
                tasks[r["task_id"]] = {
                    "task_id": r["task_id"], "template": template, "level": level, "seed": r["seed"],
                    "style": r.get("style"), "question": r["question"], "answer": r["answer"],
                    "tolerance": r["tolerance"], "unit": r["unit"], "image": f"factory/img/{r['task_id']}.webp",
                    "checks": r["checks"], "traps": r["traps"], "reader": r.get("reader")}
            log(f"  [{done}/{len(jobs)}] {template} level {level} seed {seed}: "
                + (f"{r['task_id']}" + (f" (skipped {', '.join(str(x['seed']) for x in r['skipped'])})"
                                        if r["skipped"] else "") if r["ok"] else f"no fair task ({r['reason']})")
                + f", {r['build_seconds']} s")
    cat = {"generator_version": GENERATOR_VERSION, "built_utc": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
           "seeds": list(seeds), "levels": list(levels), "templates": list(TEMPLATES), "tasks": tasks,
           "index": index}
    (site / "catalogue.js").write_text("window.MAAPAK_FACTORY = " + json.dumps(cat, ensure_ascii=False,
                                                                              separators=(",", ":")) + ";\n",
                                       encoding="utf-8")
    shutil.rmtree(root / OUT_REL, ignore_errors=True)
    size = sum(f.stat().st_size for f in site.rglob("*") if f.is_file())
    failed = sum(1 for v in index.values() if not v["task_id"])
    log(f"{len(tasks)} tasks for {len(index)} choices ({failed} with no fair task) in {time.time() - t0:.0f} s; "
        f"site/factory is {size / 2 ** 20:.1f} MB. Now run `maapak site` to write the page around it.")
    return cat
