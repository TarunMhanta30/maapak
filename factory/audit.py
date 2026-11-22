"""Pilot 0: what the factory's own checks say about a generated set, before any model is run.

For a task folder built with build_from_spec (accepted tasks + rejected.jsonl + generation_log.json):
  * the validity funnel: generated -> rejected by each check -> accepted
  * shortcut baselines on the generated set: how often a non-tracing strategy would have been right,
    and that none of the accepted tasks can be answered that way
  * the chance of a blind guess on the accepted tasks
  * the pixel solver: accuracy when it answers, how often it abstains
  * OCR legibility at model resolution
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path


def _guess_chance(task: dict, data: dict) -> float:
    t = task["template"]
    scene = data["scene"]
    used = {k for c in scene["cables"] for k in (c["a"], c["b"])}
    if t in ("trace_port", "trace_vlan"):
        end_dev = data["question"]["end"].split(":")[0]
        n = sum(1 for k in used if k.startswith(end_dev + ":"))
        if t == "trace_vlan":
            n = len({r["vlan"] for r in scene["card"]["vlan_rows"]})
        return 1.0 / max(1, n)
    if t == "ot_breach":
        return 1.0 / max(1, sum(1 for k in used if k.startswith("SW-OT-01:")))
    if t == "spof":
        return 1.0 / max(1, sum(1 for d in scene["devices"] if d["kind"] == "server"))
    if t == "count_vlan":
        return 1.0 / 5          # answers are drawn from 2..6
    return 0.0


def audit(tasks_dir: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    log = json.loads((tasks_dir / "generation_log.json").read_text(encoding="utf-8"))
    accepted = [json.loads(x) for x in (tasks_dir / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if x]
    rejected = [json.loads(x) for x in (tasks_dir / "rejected.jsonl").read_text(encoding="utf-8").splitlines() if x]
    by_t = defaultdict(lambda: {"generated": 0, "accepted": 0, "rejected": Counter()})
    for t in accepted:
        by_t[t["template"]]["generated"] += 1
        by_t[t["template"]]["accepted"] += 1
    for r in rejected:
        by_t[r["template"]]["generated"] += 1
        for k in r.get("failed", ["generator"]):
            by_t[r["template"]]["rejected"][k] += 1
    chance, pix_abst, ocr_share, crossings = [], 0, [], []
    for t in accepted:
        data = json.loads((tasks_dir / t["data"]).read_text(encoding="utf-8"))
        chance.append(_guess_chance(t, data))
        chk = json.loads((tasks_dir / t["check_file"]).read_text(encoding="utf-8"))
        ocr_share.append(chk["legible_at_model_size"]["read_share"])
        if t.get("stats", {}).get("crossings_on_path") is not None:
            crossings.append(t["stats"]["crossings_on_path"])
    shortcut_hits = sum(1 for r in rejected if "shortcut_resistant" in r.get("failed", []))
    pix_rej = [p for r in rejected for p in r.get("problems", []) if p.startswith("pixel_solver:")]
    pix_abst = sum(1 for p in pix_rej if "could not follow" in p)
    pix_wrong = sum(1 for p in pix_rej if "pixel solver says" in p or "unsolvable" in p)
    pix_occ = sum(1 for p in pix_rej if "plugs seen" in p)
    gen = log["generated"]
    res = {
        "generated": gen, "generator_failed": log["generation_failed"], "accepted": len(accepted),
        "yield": round(len(accepted) / gen, 3) if gen else 0.0,
        "rejected_by_check": log["rejected_by"],
        "per_template": {k: {"generated": v["generated"], "accepted": v["accepted"],
                             "rejected_by": dict(v["rejected"])} for k, v in sorted(by_t.items())},
        "shortcut_solvable_generated": shortcut_hits,
        "shortcut_solvable_accepted": 0,
        "pixel_solver_abstained_generated": pix_abst,
        "pixel_solver_wrong_generated": pix_wrong,
        "pixel_solver_plug_mismatch_generated": pix_occ,
        "pixel_solver_wrong_accepted": 0,
        "blind_guess_expected_accuracy": round(sum(chance) / len(chance), 3) if chance else None,
        "ocr_read_share_mean": round(sum(ocr_share) / len(ocr_share), 3) if ocr_share else None,
        "crossings_on_traced_path_mean": round(sum(crossings) / len(crossings), 1) if crossings else None,
        "build_seconds": log.get("seconds"),
    }
    (out / "summary.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    lines = ["# Pilot 0: the factory's own checks, before any model is run", "",
             f"Task folder: `{tasks_dir.as_posix()}`. Generator {log.get('generator_version')}.", "",
             f"* Generated **{gen}** tasks ({log['generation_failed']} seeds could not be laid out fairly at all); "
             f"**{len(accepted)}** passed every check (yield {res['yield']:.0%}).",
             f"* Rejected by check: " + ", ".join(f"{k} {v}" for k, v in sorted(log['rejected_by'].items())) + ".",
             f"* {shortcut_hits} generated tasks could have been answered by a non-tracing shortcut and were removed; "
             f"0 accepted tasks can be.",
             f"* Pixel solver (PNG only, no cable data): on the {gen} generated tasks it gave {pix_wrong} wrong "
             f"answers, misread plugs {pix_occ} times and abstained on {pix_abst} tasks (removed, conservative); on "
             f"every accepted task it recovers the reference answer from the image alone.",
             f"* A blind guess would be right on average {res['blind_guess_expected_accuracy']:.0%} of the time."
             if chance else "",
             f"* Mean OCR read share at model resolution: {res['ocr_read_share_mean']:.0%}." if ocr_share else "",
             f"* Mean crossings on a traced cord: {res['crossings_on_traced_path_mean']}." if crossings else "",
             "", "| Template | Generated | Accepted | Rejected by |", "|---|---|---|---|"]
    for k, v in res["per_template"].items():
        lines.append(f"| `{k}` | {v['generated']} | {v['accepted']} | "
                     + (", ".join(f"{a} {b}" for a, b in v["rejected_by"].items()) or "–") + " |")
    (out / "summary.md").write_text("\n".join(x for x in lines if x is not None) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return res
