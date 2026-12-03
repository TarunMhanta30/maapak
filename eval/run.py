"""Evaluate models on a task folder and write the results folder.

results/<run>/
  responses.csv      one row per model and task, the organisers' 10 columns
  analysis.csv       the same rows plus template, difficulty and the failure mode each wrong answer matches
  run_config.json    model IDs, settings, the prompt template, date, task folder
  raw/<model>/<task_id>.json   the full API reply of every call
  retries.json       every failed attempt (busy provider, rate limit), with the time it happened
  reader/            the MAAPAK reader on the same tasks (runs locally; not a language model)
  summary.md/.json   written by eval/report.py

Free models are rate limited, so a run can stop before every reply is in (the daily limit, or a provider that
stays busy). Rows not answered yet are written as api_error, and the run says how many are missing. Running the
same command again sends only the missing requests: every complete reply is cached.

Mock models (mock/oracle, mock/trap, mock/random) exist to test the pipeline without an API key. They can
never be written into a results folder named 'final'.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gen.families.gauge.templates import GENERATOR_VERSION

from .client import (DEFAULT_MODELS, ENDPOINT, MIN_GAP_S, SETTINGS, CallFailed, ModelSkipped, OpenRouter,
                     QuotaExhausted, reply_text)
from .prompt import PROMPT_TEMPLATE, build_prompt, extract, norm_label, score

COLUMNS = ("model", "task_id", "status", "parsed", "question_type", "response", "ref_answer", "correct",
           "finish_reason", "error")


def _mock_reply(model: str, task: dict) -> dict:
    ans = task["answer"]
    if model == "mock/oracle":
        pick = ans
    elif model == "mock/trap":
        traps = task.get("traps") or []
        pick = traps[0]["answer"] if traps else ans
    else:
        h = int(hashlib.sha256((model + task["task_id"]).encode()).hexdigest(), 16)
        traps = task.get("traps") or []
        pick = (traps[h % len(traps)]["answer"] if traps and h % 3 else ans)
    text = f"(mock reply) I read the dial.\nANSWER: {pick}"
    return {"request": {"model": model}, "response": {"choices": [{"message": {"content": text},
                                                                   "finish_reason": "stop"}],
                                                      "usage": {"cost": 0.0}}, "latency_s": 0.0, "attempts": 1}


def err_divisions(task: dict, parsed) -> str:
    """How far a numeric answer is from the reference, in small divisions of the scale asked about (the
    tolerance is half a division). Empty for tag answers and missing answers."""
    if task["answer_type"] != "number" or parsed in ("", None) or not task.get("tolerance_abs"):
        return ""
    try:
        return f"{abs(float(parsed) - float(task['answer'])) / (2 * float(task['tolerance_abs'])):.3f}"
    except ValueError:
        return ""


def trap_kinds(task: dict, parsed: str) -> list[str]:
    if parsed == "":
        return ["no_answer"]
    out = []
    for t in task.get("traps", []):
        a = t["answer"]
        if task["answer_type"] == "label":
            same = norm_label(parsed) == norm_label(a)
        else:
            try:
                same = abs(float(parsed) - float(a)) <= float(task.get("tolerance_abs") or 0) + 1e-9
            except ValueError:
                same = False
        if same:
            out.append(t["kind"])
    return out or ["other"]


def evaluate(tasks: list[dict], task_dir: Path, out: Path, models=DEFAULT_MODELS, settings: dict | None = None,
             cache_dir: Path | None = None, workers: int = 2, blind: bool = False, allow_mock: bool = False,
             max_calls: int | None = None, log=print, client: OpenRouter | None = None, passes: int = 3,
             pass_pause: float = 90.0, sleep=time.sleep) -> list[dict]:
    if any(m.startswith("mock/") for m in models) and "final" in out.parts and not allow_mock:
        raise SystemExit("refusing to write mock model results into a 'final' results folder")
    out.mkdir(parents=True, exist_ok=True)
    settings = dict(settings or SETTINGS)
    client = client or OpenRouter(cache_dir or (out.parent / "cache"), settings, max_calls=max_calls,
                                  log=lambda m: say(m))
    # task by task, every model on a task before the next task: if the run stops early, each model has
    # answered the same tasks
    jobs = [(m, t) for t in tasks for m in models]
    done = [0, len(jobs)]   # finished in this pass, total in this pass
    say_lock = threading.Lock()

    def say(msg):
        with say_lock:
            log(msg)

    def run(job):
        model, task = job
        prompt = build_prompt(task, blind=blind)
        png = None if blind else (task_dir / task["image"]).read_bytes()
        t0 = time.time()
        quiet, why = False, ""
        try:
            resp = _mock_reply(model, task) if model.startswith("mock/") else client.call(model, prompt, png)
            err = ""
        except QuotaExhausted as e:                    # reported once at the end, not once per task
            resp, err, quiet, why = None, str(e), True, "quota"
        except ModelSkipped as e:
            resp, err, quiet, why = None, str(e), True, "gone" if model in client.gone else "busy"
        except CallFailed as e:
            resp, err, why = None, str(e), "gone" if model in client.gone else "busy"
        done[0] += 1
        if resp is not None:
            text, finish, _ = reply_text(resp)
            parsed = extract(text, task["answer_type"])
            mark = "cut off" if finish == "length" else ("right" if score(parsed, task) else "wrong")
            src = "cached" if resp.get("_cached") else f"{time.time() - t0:.0f}s"
            say(f"  [{done[0]}/{done[1]}] {mark:7s} {model}  {task['task_id']}  answer {parsed or '-'} "
                f"(ref {task['answer']}, {src})")
        elif not quiet:
            say(f"  [{done[0]}/{done[1]}] missing {model}  {task['task_id']}  ({err[:90]})")
        return model, task, prompt, resp, err, why

    # a busy free provider often clears within minutes, and its 429s did not count toward the daily limit, so
    # the replies still missing are tried again in later passes, after a pause
    results: dict[int, tuple] = {}
    todo = list(range(len(jobs)))
    for n_pass in range(1, max(1, passes) + 1):
        if n_pass > 1:
            todo = [i for i in todo if results[i][3] is None and results[i][5] == "busy"]
            if not todo or client.stop_reason:
                break
            wait = pass_pause * (n_pass - 1)
            say(f"  pass {n_pass} of {passes}: {len(todo)} replies still missing because a provider was busy; "
                f"trying them again in {wait:.0f}s")
            sleep(wait)
            client.new_pass()
            done[0], done[1] = 0, len(todo)
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for i, res in zip(todo, pool.map(run, [jobs[i] for i in todo])):
                results[i] = res
    results = [results[i][:5] for i in range(len(jobs))]
    rows, analysis = [], []
    for model, task, prompt, resp, err in results:
        raw_dir = out / "raw" / model.replace("/", "__").replace(":", "_")
        raw_dir.mkdir(parents=True, exist_ok=True)
        if resp is None:
            row = {"model": model, "task_id": task["task_id"], "status": "api_error", "parsed": "",
                   "question_type": task["question_type"], "response": "", "ref_answer": task["answer"],
                   "correct": "", "finish_reason": "", "error": "api_error"}
            (raw_dir / f"{task['task_id']}.json").write_text(json.dumps({"error": err}, indent=1), encoding="utf-8")
            kinds, usage = ["api_error"], {}
        else:
            text, finish, usage = reply_text(resp)
            (raw_dir / f"{task['task_id']}.json").write_text(json.dumps(resp, indent=1), encoding="utf-8")
            length = finish == "length"
            parsed = extract(text, task["answer_type"])
            corr = "" if length else score(parsed, task)
            row = {"model": model, "task_id": task["task_id"], "status": "ok", "parsed": parsed,
                   "question_type": task["question_type"], "response": text, "ref_answer": task["answer"],
                   "correct": corr, "finish_reason": finish, "error": "length" if length else ""}
            kinds = [] if corr == 1 else trap_kinds(task, parsed)
        rows.append(row)
        analysis.append({**{k: row[k] for k in ("model", "task_id", "question_type", "parsed", "ref_answer",
                                                 "correct", "finish_reason", "error")},
                         "difficulty": task["difficulty"], "style": task["style"],
                         "failure_mode": "|".join(kinds),
                         "err_divisions": err_divisions(task, row["parsed"]),
                         "tilt_deg": task.get("stats", {}).get("tilt_deg", ""),
                         "glare_max": task.get("stats", {}).get("glare_max", ""),
                         "blur": task.get("stats", {}).get("blur", ""),
                         "cost_usd": usage.get("cost", ""), "completion_tokens": usage.get("completion_tokens", ""),
                         "cached": bool(resp and resp.get("_cached"))})
    rows.sort(key=lambda r: (r["model"], r["task_id"]))
    analysis.sort(key=lambda r: (r["model"], r["task_id"]))
    with (out / "responses.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    with (out / "analysis.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(analysis[0].keys()))
        w.writeheader()
        w.writerows(analysis)
    real = [m for m in models if not m.startswith("mock/")]
    by_model = {m: client.settings_for(m)["max_tokens"] for m in real}
    cfg = {"models": list(models), "endpoint": ENDPOINT, **settings, "blind": blind,
           "max_tokens_by_model": {m: v for m, v in by_model.items() if v != settings.get("max_tokens")},
           "reasoning_by_model": {m: client.settings_for(m).get("reasoning") for m in real
                                  if client.settings_for(m).get("reasoning") != settings.get("reasoning")},
           "max_tokens_rule": "max_tokens for every model, lowered to what its free provider accepts; a model whose "
                              "reply was cut off was run again on every task with a larger budget (max_tokens_by_model) "
                              "and, if still cut off, with a lower reasoning effort (reasoning_by_model)",
           "cut_off_attempts": list(getattr(client, "attempts", [])),
           "rate_limits": f"free models: requests started at least {MIN_GAP_S}s apart; a busy provider is retried "
                          "at most twice; a model is skipped after two failed calls in a row; missing replies are "
                          "sent again on the next run (complete replies are cached, never re-asked)",
           "prompt_template": PROMPT_TEMPLATE, "image_format": "PNG, base64 data URL, 1024x1024 (single gauge) or 1800x900 (panel)",
           "task_folder": str(task_dir), "n_tasks": len(tasks), "generator_version": GENERATOR_VERSION,
           "date_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
           "scoring": "number: correct when within the task's tolerance_abs (stated in the question); label: "
                      "case-insensitive match ignoring spaces and punctuation except hyphens; the answer is taken "
                      "from the reply's last 'ANSWER:' line",
           "repeats": "one reply per (model, task); no retries of completed replies, no best-of-n"}
    (out / "run_config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    (out / "retries.json").write_text(json.dumps(client.retry_log, indent=1), encoding="utf-8")
    missing = [r for r in rows if r["status"] != "ok"]
    cut = [r for r in rows if r["error"] == "length"]
    log(f"  requests sent this run: {client.sent}, of which complete new replies: {client.replies} (what the "
        f"free daily limit counts); replies reused from the cache: {client.cached}")
    for m, why in {**client.skipped, **client.gone}.items():
        log(f"  not answered: {why}")
    if client.stop_reason:
        log(f"  STOPPED: {client.stop_reason}")
    if missing:
        log(f"  {len(missing)} of {len(rows)} replies are still missing. Run the same command again later: only "
            f"the missing ones are sent.")
    if cut:
        log(f"  {len(cut)} replies were cut off by max_tokens: that model cannot finish within its limit.")
    if not missing and not cut:
        log(f"  complete: all {len(rows)} replies are in")
    return rows
