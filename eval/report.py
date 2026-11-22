"""Turn a results folder into summary.md / summary.json: scores, per-template breakdown, failure modes."""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

TEMPLATE_NAMES = {
    "trace_port": "follow one cord to its far port",
    "trace_vlan": "follow one cord, then read the port map",
    "count_vlan": "follow every cord from a panel and count one VLAN",
    "ot_breach": "find the OT-switch cord that reaches an IT device",
    "spof": "find the server a switch failure isolates",
}
MODE_NAMES = {
    "wrong_turn": "left the cord at a crossing and followed the crossing cord",
    "same_colour_nearby": "picked a nearby port with a cord of the same colour",
    "straight_across": "picked the port straight across from the start (no tracing)",
    "adjacent_port": "landed one port off (misread the end)",
    "echo_start": "repeated the start port's number",
    "lookup_panel_number": "looked up the panel's own number instead of tracing",
    "count_all_cords": "counted every cord, ignoring the VLAN",
    "off_by_one": "count off by one",
    "other_ot_port": "named another OT-switch port",
    "other_server": "named another server",
    "no_answer": "no ANSWER line in the reply",
    "other": "wrong answer not matching a known failure mode",
}


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_rows(results: Path) -> list[dict]:
    with (results / "analysis.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def summarise(results: Path) -> dict:
    rows = load_rows(results)
    cfg = json.loads((results / "run_config.json").read_text(encoding="utf-8"))
    models = cfg["models"]
    out = {"models": models, "n_tasks": cfg["n_tasks"], "settings": {k: cfg.get(k) for k in
                                                                    ("temperature", "max_tokens", "reasoning")},
           "date_utc": cfg.get("date_utc"), "per_model": {}, "per_template": defaultdict(dict),
           "failure_modes": {}, "per_task": defaultdict(dict), "complete": True}
    for m in models:
        mr = [r for r in rows if r["model"] == m]
        ok = sum(1 for r in mr if r["correct"] == "1")
        n = len(mr)
        cost = sum(float(r["cost_usd"] or 0) for r in mr)
        out["per_model"][m] = {"correct": ok, "n": n, "accuracy": round(ok / n, 3) if n else 0.0,
                               "ci95": [round(v, 3) for v in wilson(ok, n)], "cost_usd": round(cost, 4),
                               "incomplete": sum(1 for r in mr if r["error"])}
        if out["per_model"][m]["incomplete"]:
            out["complete"] = False
        modes = Counter()
        for r in mr:
            if r["correct"] != "1":
                for k in r["failure_mode"].split("|"):
                    modes[k.split("@")[0]] += 1
        out["failure_modes"][m] = dict(modes.most_common())
        by_t = defaultdict(list)
        for r in mr:
            by_t[r["question_type"]].append(r["correct"] == "1")
            out["per_task"][r["task_id"]][m] = {"parsed": r["parsed"], "correct": r["correct"] == "1",
                                                "mode": r["failure_mode"], "ref": r["ref_answer"],
                                                "template": r["question_type"], "difficulty": r["difficulty"],
                                                "style": r["style"]}
        for t, v in by_t.items():
            out["per_template"][t][m] = [sum(v), len(v)]
    out["per_template"] = dict(out["per_template"])
    out["per_task"] = dict(out["per_task"])
    both_wrong = [t for t, d in out["per_task"].items() if all(not d[m]["correct"] for m in models if m in d)]
    out["stumped_all_models"] = both_wrong
    return out


def short(m: str) -> str:
    return m.split("/")[-1]


def markdown(s: dict, title: str = "Results") -> str:
    models = s["models"]
    L = [f"# {title}", "", f"Models: {', '.join(f'`{m}`' for m in models)}. Settings: temperature "
         f"{s['settings']['temperature']}, max_tokens {s['settings']['max_tokens']}, reasoning "
         f"{json.dumps(s['settings']['reasoning'])}. Run (UTC): {s.get('date_utc')}.", ""]
    L += ["| Model | Correct | Accuracy | 95% CI (Wilson) | Cost (USD) | Incomplete replies |",
          "|---|---|---|---|---|---|"]
    for m in models:
        p = s["per_model"][m]
        L.append(f"| `{m}` | {p['correct']}/{p['n']} | {p['accuracy']:.0%} | {p['ci95'][0]:.0%}–{p['ci95'][1]:.0%} | "
                 f"{p['cost_usd']:.4f} | {p['incomplete']} |")
    L += ["", "| Template (reasoning required) | " + " | ".join(short(m) for m in models) + " |",
          "|---|" + "---|" * len(models)]
    for t, d in s["per_template"].items():
        L.append(f"| `{t}` ({TEMPLATE_NAMES.get(t, t)}) | " + " | ".join(
            f"{d.get(m, [0, 0])[0]}/{d.get(m, [0, 0])[1]}" for m in models) + " |")
    L += ["", "How the wrong answers went wrong (a wrong answer can match more than one failure mode):", ""]
    L += ["| Failure mode | " + " | ".join(short(m) for m in models) + " |", "|---|" + "---|" * len(models)]
    kinds = sorted({k for m in models for k in s["failure_modes"][m]})
    for k in kinds:
        L.append(f"| {MODE_NAMES.get(k, k)} | " + " | ".join(str(s['failure_modes'][m].get(k, 0)) for m in models) + " |")
    L += ["", "| Task | Template | Reference | " + " | ".join(short(m) for m in models) + " |",
          "|---|---|---|" + "---|" * len(models)]
    for tid, d in sorted(s["per_task"].items()):
        any_m = next(iter(d.values()))
        cells = []
        for m in models:
            e = d.get(m)
            if not e:
                cells.append("–")
                continue
            mark = "✓" if e["correct"] else "✗"
            mode = "" if e["correct"] else f" ({e['mode'].split('|')[0]})"
            cells.append(f"{mark} {e['parsed'] or '∅'}{mode}")
        L.append(f"| `{tid}` | {any_m['template']} | {any_m['ref']} | " + " | ".join(cells) + " |")
    if not s["complete"]:
        L += ["", "**Incomplete:** some replies were API errors or cut off. Fix the cause and re-run every task."]
    return "\n".join(L) + "\n"


def write_summary(results: Path, title: str = "Results") -> dict:
    s = summarise(results)
    (results / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    (results / "summary.md").write_text(markdown(s, title), encoding="utf-8")
    return s
