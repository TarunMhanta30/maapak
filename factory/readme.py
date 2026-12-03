"""Write the README sections that come from measured results: Pilot results, Key findings and Hand check.

Every number is read from the results folders (summary.json is rebuilt from analysis.csv first) and from
<tasks>/hand_check.json, so the README cannot drift from the evidence. Sections whose evidence is missing are
left as they are.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from eval.report import READER, MODE_NAMES, short, write_summary

LEVELS = {"1": "level 1 (straight on, no glare)", "2": "level 2 (12-24° tilt, a glare spot)",
          "3": "level 3 (24-36° tilt, glare streaks)"}
NUMERIC_TRAPS = ("nearest_number", "one_number_low", "one_number_high", "scale_midpoint")


def _frac(v) -> str:
    return f"{v[0]}/{v[1]}" if v and v[1] else "–"


def _replace_section(text: str, heading: str, body: str) -> str:
    m = re.search(rf"(?m)^## {re.escape(heading)}[ \t]*$", text)
    if not m:
        return text
    nxt = re.search(r"(?m)^## ", text[m.end():])
    end = m.end() + nxt.start() if nxt else len(text)
    return text[:m.end()] + "\n\n" + body.strip() + "\n\n" + text[end:]


def _wrong(s: dict, m: str) -> int:
    p = s["per_model"][m]
    return p["n"] - p["correct"] - p["incomplete"]


def _complete_models(s: dict) -> list[str]:
    return [m for m in s["models"] if s["per_model"][m]["incomplete"] == 0]


def pilot_section(s: dict, panel: dict | None = None) -> str:
    L = [f"The pilot ran before the reported set was built: `configs/pilot.json`, {s['n_tasks']} tasks (every "
         f"question type at level 1 and level 3, on seeds the reported set does not use), generator 1.0.0, "
         f"temperature 0, run {s.get('date_utc')} UTC. Results: `results/pilot/` (summary, raw replies, retries).",
         "", "| Model | Correct | " + " | ".join(LEVELS[lv].split(" (")[0].capitalize() for lv in s["per_level"])
         + " | Wrong answers that were the printed number nearest the needle |",
         "|---|---|" + "---|" * len(s["per_level"]) + "---|"]
    for m in s["models"]:
        p = s["per_model"][m]
        if p["incomplete"] == p["n"]:
            L.append(f"| `{m}` | no reply: its free provider answered every request with HTTP 429 (rate limited) |"
                     + " |" * (len(s["per_level"]) + 1))
            continue
        near = s["failure_modes"][m].get("nearest_number", 0)
        L.append(f"| `{m}` | {p['correct']}/{p['n']} | " + " | ".join(_frac(s["per_level"][lv].get(m))
                                                                     for lv in s["per_level"])
                 + f" | {near} of {_wrong(s, m)} |")
    if s.get("reader"):
        r = s["reader"]
        L.append(f"| MAAPAK reader (local, not a language model) | {r['correct']}/{r['n']} | " + " | ".join(
            _frac(s["per_level"][lv].get(READER)) for lv in s["per_level"])
                 + f" | never confidently wrong ({r['abstained']} CHECK MANUALLY) |")
    ok = _complete_models(s)
    m0 = ok[0] if ok else None
    if m0:
        p = s["per_model"][m0]
        near = s["failure_modes"][m0].get("nearest_number", 0)
        lv = s["per_level"]
        solved = s["per_template"].get("safety_panel", {}).get(m0, [0, 0])
        L += ["", "What the pilot showed, and what we changed because of it:", "",
              f"- **Reading between the printed numbers is the weakness.** {near} of the {_wrong(s, m0)} wrong "
              f"answers of `{short(m0)}` {'was' if near == 1 else 'were'} the printed number nearest the needle. No "
              f"change was needed: every "
              f"numeric needle already sits at least one tolerance away from every printed number.",
              f"- **Camera angle and glare did not decide it.** {_frac(lv.get('1', {}).get(m0))} correct straight "
              f"on (level 1) against {_frac(lv.get('3', {}).get(m0))} at 24-36° tilt with glare (level 3). The "
              f"levels were kept as they were; the reported set uses levels 2 and 3.",
              f"- **The safety panel was too easy: {_frac(solved)} solved.** The boiler over its maximum was 2-6 "
              f"small divisions above it, which can be seen without reading the scale. **Generator 1.1.0** puts it "
              f"1-3 divisions above, makes one safe boiler a close call 1-2 divisions below its maximum, and sets "
              f"the fairness margin of the `unique_answer` check to one small division, twice the tolerance of the "
              f"numeric questions (it was two)." + (
                  f" Panels built with 1.1.0 from `configs/panel_check.json` still pass every check ({panel['tasks']} "
                  f"accepted), and the MAAPAK reader answered {panel['correct']} of them correctly and was wrong "
                  f"{panel['wrong']} times ({panel['abstained']} CHECK MANUALLY; `results/pilot/panel_check/`)."
                  if panel else ""),
              "- The reported set (`tasks/final`) was built with 1.1.0, after these changes. Its seeds and its rule "
              "(the first seed from a fixed start that passes every check) were fixed in Step 1, before any model "
              "was run."]
    busy = [m for m in s["models"] if s["per_model"][m]["incomplete"] == s["per_model"][m]["n"]]
    if busy:
        L += [f"- `{'`, `'.join(busy)}` gave no reply in the pilot (its free provider was rate limited), so the "
              "reported run also tries other free vision models."]
    return "\n".join(L)


def findings_section(s: dict, pilot: dict | None, name=None) -> str:
    name = name or (lambda m: f"`{short(m)}`")
    ok = _complete_models(s)
    if not ok:
        return ""
    best = max(ok, key=lambda m: s["per_model"][m]["correct"])
    n = s["per_model"][best]["n"]
    scores = ", ".join(f"{name(m)} {s['per_model'][m]['correct']}/{n} (95% CI {s['per_model'][m]['ci95'][0]:.0%}-"
                       f"{s['per_model'][m]['ci95'][1]:.0%})" for m in ok)
    r = s.get("reader")
    per = []
    for m in ok:
        bits = []
        if (s.get("max_tokens_by_model") or {}).get(m):
            bits.append(f"max_tokens {s['max_tokens_by_model'][m]}")
        if (s.get("reasoning_by_model") or {}).get(m):
            e = s["reasoning_by_model"][m].get("effort")
            bits.append("reasoning off (effort none)" if e == "none" else f"reasoning effort {e}")
        if bits:
            per.append(f"{name(m)}: {', '.join(bits)}")
    settings = (f"temperature 0, max_tokens {s['settings']['max_tokens']}, reasoning effort "
                f"{(s['settings'].get('reasoning') or {}).get('effort')}" + (
                    f" ({'; '.join(per)}: {'its' if len(per) == 1 else 'their'} replies were cut off at the default "
                    f"settings, so every task was run again with these)" if per else ""))
    L = [f"Measured on the {s['n_tasks']} reported tasks (`results/final`, generator 1.1.0, {settings}, run "
         f"{s.get('date_utc')} UTC) with {len(ok)} free vision models. Every table is in `results/final/summary.md`; "
         f"every raw reply is in `results/final/raw/`.", ""]
    top = s["per_model"][best]["correct"]
    head = ("Free vision models cannot be trusted to read a gauge." if top <= n / 2
            else "The best free vision model read every reported gauge." if top == n
            else "The best free vision model reads most gauges, but not all.")
    line = f"1. **{head}** Correct answers: {scores}."
    if r:
        line += (f" The MAAPAK reader, which measures the needle angle against the printed scale, read {r['correct']}/"
                 f"{r['n']} correctly and was confidently wrong {r['wrong']} times (it said CHECK MANUALLY "
                 f"{r['abstained']} times).")
    L.append(line)
    wrong_num = sum(1 for d in s["per_task"].values() for m in ok
                    if m in d and not d[m]["correct"] and d[m]["template"] != "safety_panel")
    near = sum(s["failure_modes"][m].get("nearest_number", 0) for m in ok)
    wd = s.get("within_divisions", {})
    if wrong_num:
        close = [m for m in ok if m in wd and wd[m]["1"][0] > wd[m]["0.5"][0]]
        head2 = ("They get near the needle, but not to the last small division." if close
                 else "They do not read between the printed numbers." if near * 3 >= wrong_num
                 else "Their numeric readings miss by whole divisions.")
        parts = [f"{near} of the {wrong_num} wrong numeric answers {'was' if near == 1 else 'were'} the printed number "
                 f"nearest the needle."]
        if close:
            parts.append("Within one small division of the true reading: " + ", ".join(
                f"{name(m)} {_frac(wd[m]['1'])}" for m in close) + "; within the tolerance (half a division): " +
                ", ".join(f"{name(m)} {_frac(wd[m]['0.5'])}" for m in close) + ".")
        meds = [f"{name(m)} {s['median_miss_divisions'][m]}" for m in ok
                if s.get("median_miss_divisions", {}).get(m) is not None]
        if meds:
            parts.append(f"A wrong reading missed by a median of {', '.join(meds)} small divisions.")
        L.append(f"2. **{head2}** " + " ".join(parts))
    lv = s["per_level"]
    lvl = "; ".join(f"{LEVELS[k].split(' (')[0]}: " + ", ".join(f"{name(m)} {_frac(lv[k].get(m))}" for m in ok)
                    for k in lv)
    extra = ""
    if pilot:
        pm = [m for m in ok if m in pilot["models"] and pilot["per_model"][m]["incomplete"] == 0]
        if pm:
            extra = (" In the pilot, straight-on gauges with no glare (level 1) were no easier: " + ", ".join(
                f"{name(m)} {_frac(pilot['per_level'].get('1', {}).get(m))}" for m in pm) + ".")
    acc = {k: (sum(lv[k].get(m, [0, 0])[0] for m in ok), sum(lv[k].get(m, [0, 0])[1] for m in ok)) for k in lv}
    a2, a3 = (acc[k][0] / acc[k][1] if k in acc and acc[k][1] else None for k in ("2", "3"))
    head3 = ("Steeper tilt and glare made it worse." if a2 is not None and a3 is not None and a3 < a2 - 0.2
             else "Camera angle and glare are not the main problem; the dial is.")
    L.append(f"3. **{head3}** By level: {lvl}.{extra}")
    panel = {m: s["per_template"].get("safety_panel", {}).get(m) for m in ok}
    numeric = {m: [sum(v[0] for t, d in s["per_template"].items() if t != "safety_panel" for mm, v in d.items()
                       if mm == m), sum(v[1] for t, d in s["per_template"].items() if t != "safety_panel"
                                        for mm, v in d.items() if mm == m)] for m in ok}
    easier = [m for m in ok if panel.get(m) and panel[m][1] and numeric[m][1]
              and panel[m][0] / panel[m][1] >= 0.5 > numeric[m][0] / numeric[m][1]]
    um = {m: v for m, v in s.get("unsafe_misses", {}).items() if m in ok and v[1]}
    if um:
        miss = ", ".join(f"{name(m)} {v[0]} of {v[1]} panels" for m, v in um.items()) + (
            f"; MAAPAK reader {s['unsafe_misses'][READER][0]} of {s['unsafe_misses'][READER][1]}"
            if READER in s.get("unsafe_misses", {}) else "")
        if easier:
            def pil(m):
                v = (pilot or {}).get("per_template", {}).get("safety_panel", {}).get(m)
                inc = (pilot or {}).get("per_model", {}).get(m, {}).get("incomplete", 1)
                return f" (pilot, before the margin was tightened: {_frac(v)})" if v and v[1] and not inc else ""
            L.append(f"4. **Comparing is easier than reading.** " + "; ".join(
                f"{name(m)} found the boiler over its maximum in {_frac(panel[m])} panels{pil(m)} but read "
                f"{_frac(numeric[m])} numeric gauges correctly" for m in easier) + ". Deciding over or under a "
                "printed limit needs less precision than giving a value. A wrong panel answer is a missed alarm: "
                f"the boiler really over its maximum gets an all-clear. Missed: {miss}.")
        else:
            L.append("4. **On the safety panel, a wrong answer is a missed alarm.** Exactly one boiler is over its "
                     f"maximum; naming any other boiler gives the real one an all-clear. Missed: {miss}.")
    traps = {}
    for m in ok:
        for k, v in s["failure_modes"][m].items():
            if k not in ("other", "no_answer", "api_error") and k not in NUMERIC_TRAPS:
                traps[k] = traps.get(k, 0) + v
    if traps:
        L.append("5. **The traps they fell into, besides the nearest number:** " + "; ".join(
            f"{MODE_NAMES.get(k, k)}: {v}" for k, v in sorted(traps.items(), key=lambda kv: -kv[1])) + ".")
    noans = sum(s["failure_modes"][m].get("no_answer", 0) for m in ok)
    if noans:
        L.append(f"{5 + bool(traps)}. {noans} {'reply' if noans == 1 else 'replies'} had no final `ANSWER:` line and "
                 f"{'was' if noans == 1 else 'were'} scored wrong (the full replies are in `results/final/raw/`).")
    L += ["", f"{s['n_tasks']} tasks give wide confidence intervals (shown above): read these findings as how the "
          "models failed on these tasks, not as a leaderboard."]
    return "\n".join(L)


def glance_section(s: dict) -> str:
    from app.api import display_name
    L = ["| On the 10 reported tasks | Correct | Wrong |", "|---|---|---|"]
    r = s.get("reader")
    if r:
        L.append(f"| **MAAPAK reader** (runs locally, no AI model) | **{r['correct']}/{r['n']}** | **{r['wrong']}** "
                 f"(said CHECK MANUALLY {r['abstained']} times) |")
    for m in s["models"]:
        p = s["per_model"][m]
        L.append(f"| {display_name(m)} (free, `{m}`) | {p['correct']}/{p['n']} | {p['n'] - p['correct'] - p['incomplete']} |")
    wd = s.get("within_divisions", {})
    close = [m for m in s["models"] if m in wd and wd[m]["1"][0] > wd[m]["0.5"][0]]
    if close:
        m = close[0]
        L += ["", f"The models get near the needle but not to the last small division: {display_name(m)} was within one "
              f"division of the true reading on {_frac(wd[m]['1'])} numeric tasks, within the tolerance (half a "
              f"division) on {_frac(wd[m]['0.5'])}. Details: Key findings."]
    return "\n".join(L)


def handcheck_section(tasks: list[dict], entries: list[dict]) -> str:
    from app.review import METHOD
    by = {e["task_id"]: e for e in entries if e.get("verdict")}
    people = sorted({e["by"] for e in by.values()})
    ok = sum(by[t["task_id"]]["verdict"] == "matches" for t in tasks if t["task_id"] in by)
    L = [f"Every reported task is checked by a person ({', '.join(people) if people else 'not done yet'}) in the "
         f"app's Hand check tab: the person {METHOD}, then marks the reference as matching the picture or not. "
         f"Verdicts are saved with the time to `tasks/final/hand_check.json`. "
         f"{ok} of {len(tasks)} references match the picture" + (
             "." if len(by) == len(tasks) else f"; {len(tasks) - len(by)} not checked yet."), "",
         "| Task | Reference | Hand check | Checked by | Note |", "|---|---|---|---|---|"]
    for t in tasks:
        ref = f"{t['answer']}" + (f" ± {t['tolerance_abs']} {t.get('unit', '')}" if t.get("tolerance_abs") else "")
        e = by.get(t["task_id"])
        if not e:
            L.append(f"| `{t['task_id']}` | {ref} | not checked yet | | |")
            continue
        verdict = "matches the picture" if e["verdict"] == "matches" else "**does not match**"
        L.append(f"| `{t['task_id']}` | {ref} | {verdict} | {e['by']}, {e['time_utc']} UTC | {e.get('note', '')} |")
    return "\n".join(L)


def update(root: Path, log=print) -> list[str]:
    from .build import load_tasks
    readme = root / "README.md"
    text = readme.read_text(encoding="utf-8")
    done = []
    from .deploy import deploy_info, live_line
    text, k = re.subn(r"(?m)^Live (?:page|demo)\b.*$", lambda _: live_line(deploy_info(root)), text, count=1)
    if k:
        done.append("Live links")
    pilot = final = None
    if (root / "results/pilot/analysis.csv").exists():
        pilot = write_summary(root / "results/pilot", "Pilot")
        pc = root / "results/pilot/panel_check/reader_report.json"
        panel = json.loads(pc.read_text(encoding="utf-8"))["summary"]["all"] if pc.exists() else None
        text = _replace_section(text, "Pilot results", pilot_section(pilot, panel))
        done.append("Pilot results")
    if (root / "results/final/analysis.csv").exists():
        final = write_summary(root / "results/final", "Reported tasks")
        body = findings_section(final, pilot)
        if body:
            text = _replace_section(text, "Key findings", body)
            done.append("Key findings")
    hc = root / "tasks/final/hand_check.json"
    if (root / "tasks/final/tasks.jsonl").exists():
        from app.review import load
        tasks = load_tasks(root / "tasks/final")
        text = _replace_section(text, "Hand check", handcheck_section(tasks, load(hc)))
        done.append("Hand check")
    if final and final["complete"]:
        # the reproduce and fresh commands use the models that were reported
        models = ",".join(final["models"])
        m = re.search(r"(?m)^## Run in Docker[ \t]*$", text)
        if m:
            nxt = re.search(r"(?m)^## ", text[m.end():])
            end = m.end() + nxt.start() if nxt else len(text)
            block = re.sub(r'--models "[^"]*"', f'--models "{models}"', text[m.end():end])
            text = text[:m.end()] + block + text[end:]
            done.append("Run in Docker models")
    if final:
        text = _replace_section(text, "At a glance", glance_section(final))
        done.append("At a glance")
    readme.write_text(text, encoding="utf-8")
    log("README sections written from the results: " + (", ".join(done) if done else "none (no results yet)"))
    return done
