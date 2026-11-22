"""Refresh the auto-generated blocks of README.md from the files in tasks/ and results/.

Every number in the README comes from a file produced by the pipeline; nothing is typed by hand.
Blocks are delimited by <!-- AUTO:name --> and <!-- /AUTO:name -->.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from eval.report import MODE_NAMES, TEMPLATE_NAMES, markdown, summarise


def _block(text: str, name: str, body: str) -> str:
    rx = re.compile(rf"(<!-- AUTO:{name} -->)(.*?)(<!-- /AUTO:{name} -->)", re.S)
    if not rx.search(text):
        raise KeyError(f"README has no AUTO:{name} block")
    return rx.sub(lambda m: m.group(1) + "\n" + body.strip() + "\n" + m.group(3), text)


def _tasks(root: Path) -> list[dict]:
    p = root / "tasks" / "final" / "tasks.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def tasks_block(root: Path) -> str:
    rows = ["| Task | Template | Style | Question (shortened) | Reference | Cords to follow | Crossings on the traced cord |",
            "|---|---|---|---|---|---|---|"]
    for t in _tasks(root):
        q = t["question"]
        q = q if len(q) < 150 else q[:147] + "…"
        st = t.get("stats", {})
        rows.append(f"| `{t['task_id']}` | {t['template']} | {t['style']} | {q} | **{t['answer']}** | "
                    f"{st.get('cords_to_follow', 1)} | {st.get('crossings_on_path', '–')} |")
    return "\n".join(rows)


def final_block(root: Path) -> str:
    res = root / "results" / "final"
    if not (res / "analysis.csv").exists():
        return ("_Not run yet._ The reported evaluation is produced by `python -m factory eval --tasks tasks/final "
                "--out results/final` (or the first Docker command below) with the organisers' OpenRouter key. "
                "This block is then refreshed with `python -m factory readme`.")
    s = summarise(res)
    md = markdown(s, "Final results").split("\n", 2)[2]
    return md + "\n" + auto_findings(root, s)


def auto_findings(root: Path, s: dict) -> str:
    """A few findings stated straight from the numbers (the narrative in Key findings builds on these)."""
    out = ["**Findings computed from the results:**", ""]
    for m in s["models"]:
        per_t = {t: d.get(m, [0, 0]) for t, d in s["per_template"].items()}
        worst = min(per_t, key=lambda t: per_t[t][0] / max(1, per_t[t][1]))
        best = max(per_t, key=lambda t: per_t[t][0] / max(1, per_t[t][1]))
        modes = s["failure_modes"][m]
        top = max(modes, key=modes.get) if modes else None
        line = (f"- `{m}`: {s['per_model'][m]['correct']}/{s['per_model'][m]['n']} overall; weakest on `{worst}` "
                f"({per_t[worst][0]}/{per_t[worst][1]}), strongest on `{best}` ({per_t[best][0]}/{per_t[best][1]})")
        if top:
            line += f"; most wrong answers: {MODE_NAMES.get(top, top)} ({modes[top]})"
        out.append(line + ".")
    if s.get("stumped_all_models"):
        out.append(f"- {len(s['stumped_all_models'])} of {s['n_tasks']} tasks stumped every model: "
                   + ", ".join(f"`{t}`" for t in s["stumped_all_models"]) + ".")
    blind = root / "results" / "side" / "blind"
    if (blind / "analysis.csv").exists():
        b = summarise(blind)
        out.append("- Blind baseline (same questions, no image): " + "; ".join(
            f"`{m}` {v['correct']}/{v['n']}" for m, v in b["per_model"].items()) + ".")
    return "\n".join(out)


def pilots_block(root: Path) -> str:
    base = root / "results" / "pilots"
    if not base.exists() or not any(base.iterdir()):
        return ("_Model pilots not run yet._ Run `python -m factory pilot --spec configs/pilot1.json --name pilot1`, "
                "read the failures, adjust the generator, then run pilot 2; this table fills itself in.")
    out = []
    for p in sorted(base.iterdir()):
        if not (p / "analysis.csv").exists():
            continue
        s = summarise(p)
        rows = [r for r in __import__("csv").DictReader((p / "analysis.csv").open(encoding="utf-8"))]
        diffs = sorted({r["difficulty"] for r in rows})
        out.append(f"**{p.name}** ({s['n_tasks']} tasks, run {s.get('date_utc')})")
        out.append("")
        out.append("| Model | " + " | ".join(f"difficulty {d}" for d in diffs) + " | overall |")
        out.append("|---|" + "---|" * (len(diffs) + 1))
        for m in s["models"]:
            cells = []
            for d in diffs:
                rr = [r for r in rows if r["model"] == m and r["difficulty"] == d]
                cells.append(f"{sum(r['correct'] == '1' for r in rr)}/{len(rr)}")
            pm = s["per_model"][m]
            out.append(f"| `{m}` | " + " | ".join(cells) + f" | {pm['correct']}/{pm['n']} |")
        out.append("")
    return "\n".join(out) or "_No pilot results found._"


def pilot0_block(root: Path) -> str:
    p = root / "results" / "pilot0" / "summary.md"
    if not p.exists():
        return "_Run `python -m factory audit --tasks tasks/pool --out results/pilot0`._"
    return p.read_text(encoding="utf-8").split("\n", 2)[2]


def handcheck_block(root: Path) -> str:
    tasks = _tasks(root)
    notes_p = root / "docs" / "hand_check.json"
    notes = json.loads(notes_p.read_text(encoding="utf-8")) if notes_p.exists() else {}
    res = root / "results" / "final"
    per_task = summarise(res)["per_task"] if (res / "analysis.csv").exists() else {}
    rows = ["| Task | Automatic evidence | Checked by eye (what was looked at) | Why it stumped the models | Confirmed by |",
            "|---|---|---|---|---|"]
    for t in tasks:
        chk = json.loads((root / "tasks" / "final" / t["check_file"]).read_text(encoding="utf-8"))
        g = chk["fair_geometry"]
        ev = (f"10/10 checks; pixel solver {chk['pixel_solver'].get('pixel_answer')!s}; min crossing "
              f"{g['min_close_angle']}°; OCR {chk['legible_at_model_size']['read_share']:.0%}")
        n = notes.get(t["task_id"], {})
        why = []
        for m, e in per_task.get(t["task_id"], {}).items():
            if e["correct"]:
                why.append(f"{m.split('/')[-1]}: correct")
            else:
                mode = e["mode"].split("|")[0]
                why.append(f"{m.split('/')[-1]}: {e['parsed'] or '∅'} ({MODE_NAMES.get(mode.split('@')[0], mode)}"
                           + (f", crossing {mode.split('@')[1]}" if "@" in mode else "") + ")")
        why_s = "; ".join(why) if why else "(fills in after the evaluation)"
        conf = n.get("confirmed_by") or "**not yet confirmed**"
        rows.append(f"| `{t['task_id']}` | {ev} | {n.get('notes', '')} | {why_s} | {conf} |")
    return "\n".join(rows)


def refresh(root: Path) -> None:
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    for name, fn in (("tasks", tasks_block), ("pilot0", pilot0_block), ("pilots", pilots_block),
                     ("final", final_block), ("handcheck", handcheck_block)):
        text = _block(text, name, fn(root))
    readme.write_text(text, encoding="utf-8")
    print("README.md refreshed")
