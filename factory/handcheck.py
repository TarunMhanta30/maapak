"""Hand check: a person reads every reported gauge by eye before seeing the reference answer.

  hand-check --tasks tasks/final --sheet          writes out/handcheck/index.html (images and questions, no answers)
  hand-check --tasks tasks/final --by "Name"      asks for each reading in the terminal (docker run -it ...), then
                                                  shows the reference; saves <tasks>/hand_check.json

Nothing is filled in for the person: an empty reading is saved as skipped, and the README lists what was typed.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
from pathlib import Path

from eval.prompt import norm_label

from .build import load_tasks


def sheet(folder: Path, out: Path) -> Path:
    tasks = load_tasks(folder)
    out.mkdir(parents=True, exist_ok=True)
    cards = []
    for i, t in enumerate(tasks, 1):
        src = Path(os.path.relpath(folder / t["image"], out)).as_posix()
        cards.append(f"""<section><h2>{i}. <code>{html.escape(t['task_id'])}</code></h2>
<p>{html.escape(t['question'])}</p>
<a href="{src}" target="_blank"><img src="{src}" alt="{html.escape(t['task_id'])}"></a></section>""")
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>MAAPAK hand check</title>
<style>body{{font-family:Inter,system-ui,sans-serif;background:#0a0a0a;color:#e6e6e6;max-width:1100px;margin:auto;
padding:24px}}h1{{color:#faff69}}section{{background:#121212;border:1px solid #2a2a2a;border-radius:12px;
padding:16px;margin:16px 0}}img{{width:100%;border-radius:8px}}code{{color:#faff69}}p{{font-size:17px}}</style>
</head><body><h1>MAAPAK hand check: {len(tasks)} tasks</h1>
<p>Read each gauge from the image alone (click an image to open it full size and zoom in). Type your reading in
the terminal. The reference answer is shown only after you type yours.</p>
{''.join(cards)}</body></html>"""
    path = out / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def _agrees(t: dict, reading: str) -> bool:
    if t["answer_type"] == "label":
        return norm_label(reading) == norm_label(t["answer"])
    try:
        x = float(reading.replace(",", ".").replace("−", "-").split()[0])
    except (ValueError, IndexError):
        return False
    return abs(x - float(t["answer"])) <= float(t.get("tolerance_abs") or 0) + 1e-9


def run(folder: Path, by: str, redo: bool = False, ask=input, say=print) -> list[dict]:
    tasks = load_tasks(folder)
    path = folder / "hand_check.json"
    done = {e["task_id"]: e for e in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}
    say(f"Hand check of {len(tasks)} tasks by {by}. Open out/handcheck/index.html to see the images. Type what you "
        f"read (a number in the unit asked, or a boiler tag). Press Enter alone to skip a task.")
    for i, t in enumerate(tasks, 1):
        if t["task_id"] in done and done[t["task_id"]].get("reading") and not redo:
            continue
        say(f"\n[{i}/{len(tasks)}] {t['task_id']}\n  {t['question']}")
        reading = ask("  Your reading: ").strip()
        e = {"task_id": t["task_id"], "by": by, "reading": reading, "reference": t["answer"],
             "tolerance_abs": t.get("tolerance_abs"), "unit": t.get("unit", ""),
             "time_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "note": ""}
        if not reading:
            e["agrees"] = None
            say("  skipped")
        else:
            e["agrees"] = _agrees(t, reading)
            ref = f"{t['answer']}" + (f" ± {t['tolerance_abs']} {t.get('unit', '')}" if t.get("tolerance_abs") else "")
            if e["agrees"]:
                say(f"  agrees with the reference ({ref})")
            else:
                say(f"  DIFFERENT: the reference is {ref}. Look at the image again.")
                e["note"] = ask("  What do you see? (one line, Enter = no note): ").strip()
        done[t["task_id"]] = e
        path.write_text(json.dumps([done[k] for k in sorted(done)], indent=1, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    entries = [done[t["task_id"]] for t in tasks if t["task_id"] in done]
    ok = sum(e["agrees"] is True for e in entries)
    bad = sum(e["agrees"] is False for e in entries)
    say(f"\n{ok} agree, {bad} different, {len(tasks) - ok - bad} skipped. Saved {path}")
    return entries
