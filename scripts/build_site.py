"""Build the demo page data: site/assets/* and site/data.js from tasks/final (+ results/final if present).

    python scripts/build_site.py            then open site/index.html (or deploy the site/ folder)
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    tasks_dir = ROOT / "tasks" / "final"
    site = ROOT / "site"
    assets = site / "assets"
    if assets.exists():
        shutil.rmtree(assets)
    assets.mkdir(parents=True)
    answers = {}
    res = ROOT / "results" / "final" / "analysis.csv"
    if res.exists():
        for r in csv.DictReader(res.open(encoding="utf-8")):
            answers.setdefault(r["task_id"], []).append({"model": r["model"], "parsed": r["parsed"],
                                                         "correct": r["correct"] == "1", "mode": r["failure_mode"]})
    out = []
    for line in (tasks_dir / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        data = json.loads((tasks_dir / t["data"]).read_text(encoding="utf-8"))
        shutil.copy(tasks_dir / t["image"], assets / f"{t['task_id']}.png")
        shutil.copy(tasks_dir / "solutions" / f"{t['task_id']}.png", assets / f"{t['task_id']}_solution.png")
        # clickable targets: the ports (or servers) an answer can name
        spots = []
        q = data["question"]
        for d in data["scene"]["devices"]:
            if t["template"] == "spof" and d["kind"] == "server":
                nb = d["meta"]["name_box"]
                spots.append({"label": d["name"], "x": (nb[0] + nb[2]) / 2, "y": (nb[1] + nb[3]) / 2, "r": 40})
            for p in d["ports"]:
                key = f"{p['device']}:{p['name']}"
                if t["template"] == "trace_port" and p["device"] == q["end"].split(":")[0]:
                    spots.append({"label": p["name"], "x": p["x"], "y": p["y"], "r": 14})
                if t["template"] == "ot_breach" and p["device"] == "SW-OT-01":
                    spots.append({"label": p["name"], "x": p["x"], "y": p["y"], "r": 14})
        out.append({"id": t["task_id"], "template": t["template"], "style": t["style"], "question": t["question"],
                    "answer": t["answer"], "answer_type": t["answer_type"], "image": f"assets/{t['task_id']}.png",
                    "solution": f"assets/{t['task_id']}_solution.png", "spots": spots,
                    "models": answers.get(t["task_id"], []), "references": t["references"]})
    (site / "data.js").write_text("window.JAAL_TASKS = " + json.dumps(out, indent=1) + ";\n", encoding="utf-8")
    print(f"site/data.js: {len(out)} tasks ({'with' if answers else 'without'} model answers)")


if __name__ == "__main__":
    main()
