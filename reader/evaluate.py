"""How well the MAAPAK reader does on a task folder: coverage (how often it answers instead of saying CHECK
MANUALLY), accuracy when it answers, and confident errors, by question type, level and style. The
held-out style is reported on its own, because the reader was never tuned on it."""
from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from gen.families.gauge.styles import HELD_OUT

from .pipeline import answer


def judge(rec: dict, res: dict) -> str:
    if res.get("status") != "ANSWERED":
        return "abstained"
    if rec["answer_type"] == "number":
        ok = abs(float(res["answer"]) - float(rec["answer"])) <= float(rec["tolerance_abs"]) + 1e-9
    else:
        ok = str(res["answer"]) == str(rec["answer"])
    return "correct" if ok else "wrong"


def evaluate(tasks: list[dict], folder: Path, log=print) -> dict:
    rows = []
    for t in tasks:
        rgb = np.asarray(Image.open(folder / t["image"]).convert("RGB"))
        t0 = time.time()
        try:
            res = answer(rgb, t["question"])
        except Exception as e:  # a crash counts as an abstention, and is reported
            res = {"status": "CHECK MANUALLY", "reason": f"error: {e!r}"}
        state = judge(t, res)
        rows.append({"task_id": t["task_id"], "type": t["question_type"], "level": t["difficulty"],
                     "style": t["style"], "state": state, "answer": t["answer"],
                     "reader": res.get("answer"), "reason": res.get("reason", ""),
                     "seconds": round(time.time() - t0, 2)})
        log(f"  {state:9s} {t['task_id']}" + (f"  reader {res.get('answer')!r} vs {t['answer']!r}" if state == "wrong"
                                               else (f"  ({res.get('reason')})" if state == "abstained" else "")))
    return {"rows": rows, "summary": summarise(rows)}


def _stats(rows):
    n = len(rows)
    c = sum(r["state"] == "correct" for r in rows)
    w = sum(r["state"] == "wrong" for r in rows)
    a = n - c - w
    return {"tasks": n, "correct": c, "wrong": w, "abstained": a,
            "accuracy_overall": round(c / n, 4) if n else None,
            "coverage": round((c + w) / n, 4) if n else None,
            "accuracy_when_answering": round(c / (c + w), 4) if c + w else None}


def summarise(rows: list[dict]) -> dict:
    out = {"all": _stats(rows),
           "tuning_styles": _stats([r for r in rows if r["style"] not in HELD_OUT]),
           "held_out_styles": _stats([r for r in rows if r["style"] in HELD_OUT])}
    for key in ("type", "level", "style"):
        g = defaultdict(list)
        for r in rows:
            g[r[key]].append(r)
        out[f"by_{key}"] = {str(k): _stats(v) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}
    return out


def markdown(s: dict) -> str:
    def line(name, st):
        acc = "–" if st["accuracy_when_answering"] is None else f"{st['accuracy_when_answering']:.0%}"
        return (f"| {name} | {st['tasks']} | {st['correct']} | {st['wrong']} | {st['abstained']} | "
                f"{(st['accuracy_overall'] or 0):.0%} | {acc} |")
    head = ("| Set | Tasks | Correct | Wrong (confident) | Said CHECK MANUALLY | Correct overall | "
            "Correct when it answered |\n|---|---|---|---|---|---|---|")
    lines = [head, line("All", s["all"]), line("Tuning styles", s["tuning_styles"]),
             line("Held-out style (never tuned on)", s["held_out_styles"])]
    for k in ("by_type", "by_level"):
        for name, st in s[k].items():
            lines.append(line(f"{k[3:]} {name}", st))
    return "\n".join(lines)


def write(result: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "reader_report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "reader_report.md").write_text("# MAAPAK reader\n\n" + markdown(result["summary"]) + "\n", encoding="utf-8")
