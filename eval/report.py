"""Turn a results folder into summary.md / summary.json: scores, per-template breakdown, failure modes."""
from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from gen.families.gauge.templates import TEMPLATE_INFO as TEMPLATE_NAMES

MODE_NAMES = {
    "nearest_number": "gave the nearest printed number instead of reading between the numbers",
    "scale_midpoint": "gave the middle of the scale (a guess)",
    "one_number_low": "read one printed number too low",
    "one_number_high": "read one printed number too high",
    "other_scale": "read the other scale (wrong unit ring)",
    "other_pointer": "read the other pointer (current needle vs red peak pointer)",
    "counted_from_zero": "counted from zero although the scale starts elsewhere",
    "dropped_minus_sign": "dropped the minus sign of a vacuum reading",
    "most_deflected_needle": "picked the needle turned furthest, ignoring each gauge's own range",
    "closest_safe_boiler": "picked the boiler closest to its limit that is still under it",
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


READER = "MAAPAK reader"
DIVS = (0.5, 1, 2, 4)


def load_rows(results: Path) -> list[dict]:
    with (results / "analysis.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_reader(results: Path) -> dict:
    """{task_id: reader row} from results/<run>/reader/reader_report.json, when the reader was run."""
    f = results / "reader" / "reader_report.json"
    if not f.exists():
        return {}
    return {r["task_id"]: r for r in json.loads(f.read_text(encoding="utf-8"))["rows"]}


def _tolerance(results: Path, task_id: str):
    """The tolerance of a numeric task, from the results folder's run config task folder."""
    cache = _tolerance.__dict__.setdefault("cache", {})
    key = str(results)
    if key not in cache:
        cfg = json.loads((results / "run_config.json").read_text(encoding="utf-8"))
        folder = Path(cfg.get("task_folder", ""))
        tols = {}
        f = folder / "tasks.jsonl"
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    tols[t["task_id"]] = t.get("tolerance_abs")
        cache[key] = tols
    v = cache[key].get(task_id)
    return float(v) if v else None


def _err(results: Path, r: dict):
    """Error of one numeric answer in small divisions (from analysis.csv, or worked out for older files)."""
    if r.get("err_divisions") not in ("", None):
        return float(r["err_divisions"])
    tol = _tolerance(results, r["task_id"])
    try:
        return abs(float(r["parsed"]) - float(r["ref_answer"])) / (2 * tol) if tol and r["parsed"] != "" else None
    except (ValueError, TypeError):
        return None


def _fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


def summarise(results: Path) -> dict:
    rows = load_rows(results)
    cfg = json.loads((results / "run_config.json").read_text(encoding="utf-8"))
    models = cfg["models"]
    out = {"models": models, "n_tasks": cfg["n_tasks"], "settings": {k: cfg.get(k) for k in
                                                                    ("temperature", "max_tokens", "reasoning")},
           "max_tokens_by_model": cfg.get("max_tokens_by_model") or {}, "blind": cfg.get("blind", False),
           "reasoning_by_model": cfg.get("reasoning_by_model") or {},
           "date_utc": cfg.get("date_utc"), "per_model": {}, "per_template": defaultdict(dict),
           "per_level": defaultdict(dict), "failure_modes": {}, "unsafe_misses": {},
           "per_task": defaultdict(dict), "complete": True}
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
        by_t, by_l = defaultdict(list), defaultdict(list)
        panel = [r for r in mr if r["question_type"] == "safety_panel" and not r["error"]]
        out["unsafe_misses"][m] = [sum(r["correct"] != "1" for r in panel), len(panel)]
        for r in mr:
            by_l[str(r["difficulty"])].append(r["correct"] == "1")
            by_t[r["question_type"]].append(r["correct"] == "1")
            out["per_task"][r["task_id"]][m] = {"parsed": r["parsed"], "correct": r["correct"] == "1",
                                                "mode": r["failure_mode"], "ref": r["ref_answer"],
                                                "template": r["question_type"], "difficulty": r["difficulty"],
                                                "style": r["style"]}
        for t, v in by_t.items():
            out["per_template"][t][m] = [sum(v), len(v)]
        for lv, v in by_l.items():
            out["per_level"][lv][m] = [sum(v), len(v)]
    # how far off the numeric answers were, in small divisions: the share within k divisions is the accuracy the
    # model would get if the tolerance were k divisions instead of half a division
    out["within_divisions"], out["median_miss_divisions"] = {}, {}
    for m in models:
        errs = [_err(results, r) for r in rows if r["model"] == m and r["question_type"] != "safety_panel"]
        out["within_divisions"][m] = {str(k): [sum(e is not None and e <= k + 1e-9 for e in errs), len(errs)]
                                      for k in DIVS}
        miss = sorted(e for e in errs if e is not None and e > 0.5 + 1e-9)
        out["median_miss_divisions"][m] = round(miss[len(miss) // 2], 2) if miss else None
    reader = load_reader(results)
    if reader:
        rr = [reader[t] for t in out["per_task"] if t in reader]
        ok = sum(r["state"] == "correct" for r in rr)
        out["reader"] = {"correct": ok, "n": len(rr), "accuracy": round(ok / len(rr), 3) if rr else 0.0,
                         "ci95": [round(v, 3) for v in wilson(ok, len(rr))],
                         "wrong": sum(r["state"] == "wrong" for r in rr),
                         "abstained": sum(r["state"] == "abstained" for r in rr)}
        panel = [r for r in rr if r["type"] == "safety_panel"]
        out["unsafe_misses"][READER] = [sum(r["state"] == "wrong" for r in panel), len(panel)]
        num = [r for r in rr if r["type"] != "safety_panel"]
        errs = []
        for r in num:
            tol = next((d for d in [_tolerance(results, r["task_id"])] if d), None)
            errs.append(abs(float(r["reader"]) - float(r["answer"])) / (2 * tol)
                        if (r["state"] != "abstained" and tol and r["reader"] is not None) else None)
        out["within_divisions"][READER] = {str(k): [sum(e is not None and e <= k + 1e-9 for e in errs), len(errs)]
                                           for k in DIVS}
        for r in rr:
            out["per_template"][r["type"]].setdefault(READER, [0, 0])
            out["per_level"][str(r["level"])].setdefault(READER, [0, 0])
            for d in (out["per_template"][r["type"]][READER], out["per_level"][str(r["level"])][READER]):
                d[0] += r["state"] == "correct"
                d[1] += 1
            out["per_task"][r["task_id"]][READER] = {"parsed": _fmt(r["reader"]),
                                                     "state": r["state"], "correct": r["state"] == "correct"}
    out["per_template"] = dict(out["per_template"])
    out["per_level"] = dict(sorted(out["per_level"].items()))
    out["per_task"] = dict(out["per_task"])
    stumped = [t for t, d in out["per_task"].items() if all(not d[m]["correct"] for m in models if m in d)]
    out["stumped_all_models"] = stumped
    return out


def short(m: str) -> str:
    return m.split("/")[-1]


def _cols(s: dict) -> list[str]:
    return list(s["models"]) + ([READER] if s.get("reader") else [])


def _name(m: str) -> str:
    return "MAAPAK reader" if m == READER else short(m)


def markdown(s: dict, title: str = "Results") -> str:
    models, cols = s["models"], _cols(s)
    caps = ", ".join(f"`{short(m)}` {v}" for m, v in (s.get("max_tokens_by_model") or {}).items())
    efforts = "".join(f" (`{short(m)}`: {json.dumps(v)})" for m, v in (s.get("reasoning_by_model") or {}).items())
    L = [f"# {title}", "", f"Models: {', '.join(f'`{m}`' for m in models)}. Settings: temperature "
         f"{s['settings']['temperature']}, max_tokens {s['settings']['max_tokens']}"
         f"{f' ({caps})' if caps else ''}, reasoning {json.dumps(s['settings']['reasoning'])}{efforts}"
         f"{', image withheld (blind baseline)' if s.get('blind') else ''}. Run (UTC): {s.get('date_utc')}.", ""]
    L += ["| Model | Correct | Accuracy | 95% CI (Wilson) | Incomplete replies |", "|---|---|---|---|---|"]
    for m in models:
        p = s["per_model"][m]
        L.append(f"| `{m}` | {p['correct']}/{p['n']} | {p['accuracy']:.0%} | {p['ci95'][0]:.0%}–{p['ci95'][1]:.0%} | "
                 f"{p['incomplete']} |")
    if s.get("reader"):
        r = s["reader"]
        L.append(f"| MAAPAK reader (runs locally, not a language model) | {r['correct']}/{r['n']} | {r['accuracy']:.0%} | "
                 f"{r['ci95'][0]:.0%}–{r['ci95'][1]:.0%} | wrong {r['wrong']}, said CHECK MANUALLY {r['abstained']} |")
    L += ["", "| Question type | " + " | ".join(_name(m) for m in cols) + " |", "|---|" + "---|" * len(cols)]
    for t, d in s["per_template"].items():
        L.append(f"| `{t}` ({TEMPLATE_NAMES.get(t, t)}) | " + " | ".join(
            f"{d.get(m, [0, 0])[0]}/{d.get(m, [0, 0])[1]}" for m in cols) + " |")
    L += ["", "| Level | " + " | ".join(_name(m) for m in cols) + " |", "|---|" + "---|" * len(cols)]
    names = {"1": "1 (straight on, no glare)", "2": "2 (12-24° tilt, glare spot)", "3": "3 (24-36° tilt, glare streaks)"}
    for lv, d in s["per_level"].items():
        L.append(f"| {names.get(lv, lv)} | " + " | ".join(
            f"{d.get(m, [0, 0])[0]}/{d.get(m, [0, 0])[1]}" for m in cols) + " |")
    um = {m: v for m, v in s.get("unsafe_misses", {}).items() if v[1]}
    if um:
        L += ["", "Safety panel: how often the boiler that is over its limit was missed (a safe boiler named "
              "instead, so the real one gets an all-clear):", "",
              "| " + " | ".join(_name(m) for m in um) + " |", "|" + "---|" * len(um),
              "| " + " | ".join(f"{v[0]}/{v[1]}" for v in um.values()) + " |"]
    L += ["", "How the wrong answers went wrong (each trap is a specific misreading, computed when the task was "
          "built; a wrong answer can match more than one):", ""]
    L += ["| Failure mode | " + " | ".join(short(m) for m in models) + " |", "|---|" + "---|" * len(models)]
    kinds = sorted({k for m in models for k in s["failure_modes"][m]})
    for k in kinds:
        L.append(f"| {MODE_NAMES.get(k, k)} | " + " | ".join(str(s['failure_modes'][m].get(k, 0)) for m in models) + " |")
    wd = s.get("within_divisions") or {}
    if wd and any(v["0.5"][1] for v in wd.values()):
        L += ["", "How close the numeric answers were. Each column is the share of numeric answers within that many "
              "small divisions of the true reading; the tolerance is half a division, so the first column is the "
              "score. Read across a row to see how loose the tolerance would have to be:", "",
              "| Model | " + " | ".join(f"within {k} div." for k in DIVS) + " | Median miss (div.) |",
              "|---|" + "---|" * (len(DIVS) + 1)]
        for m in [c for c in cols if c in wd]:
            med = (s.get("median_miss_divisions") or {}).get(m)
            L.append(f"| {_name(m)} | " + " | ".join(f"{wd[m][str(k)][0]}/{wd[m][str(k)][1]}" for k in DIVS)
                     + f" | {'–' if med is None else med} |")
    L += ["", "| Task | Level | Reference | " + " | ".join(_name(m) for m in cols) + " |",
          "|---|---|---|" + "---|" * len(cols)]
    for tid, d in sorted(s["per_task"].items()):
        any_m = next(v for k, v in d.items() if k != READER)
        cells = []
        for m in cols:
            e = d.get(m)
            if not e:
                cells.append("–")
            elif m == READER:
                cells.append({"correct": f"✓ {e['parsed']}", "wrong": f"✗ {e['parsed']}"}.get(e["state"],
                                                                                         "CHECK MANUALLY"))
            else:
                mode = "" if e["correct"] else f" ({e['mode'].split('|')[0]})"
                cells.append(f"{'✓' if e['correct'] else '✗'} {e['parsed'] or '∅'}{mode}")
        L.append(f"| `{tid}` | {any_m['difficulty']} | {any_m['ref']} | " + " | ".join(cells) + " |")
    if not s["complete"]:
        L += ["", "**Incomplete:** some replies are missing (rate limit or busy provider) or were cut off. Run the "
              "same command again: only the missing replies are sent."]
    return "\n".join(L) + "\n"


def write_summary(results: Path, title: str = "Results") -> dict:
    s = summarise(results)
    (results / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    (results / "summary.md").write_text(markdown(s, title), encoding="utf-8")
    return s
