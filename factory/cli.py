"""MAAPAK command line. Run `python -m factory --help` (in Docker: `docker run --rm maapak --help`).

  generate   build tasks from a spec file (configs/*.json) into a task folder, every check run
  build      build one task (template, seed, difficulty, style)
  validate   re-run every automatic check on an existing task folder
  gallery    one picture of a whole task folder: every gauge with its answer
  read       read any gauge photo with the MAAPAK reader (optionally answer a question); saves stage images
  reader-eval  how often the MAAPAK reader is right, wrong or says CHECK MANUALLY on a task folder
  mutate     break valid tasks on purpose and show which checks catch each break
  models     list the free OpenRouter models that take an image (no key needed, no request spent)
  quota      how many free-model requests this key has left today
  eval       run models (and the MAAPAK reader) on a task folder, write responses.csv, run_config.json, raw replies
  reproduce  rebuild a task folder from its seeds, prove it is identical, then evaluate and score it
  fresh      build, check, evaluate and score one brand-new task end to end
  report     write summary.md / summary.json for a results folder
  readme     write the README's Pilot results, Key findings and Hand check sections from the results
  app        the MAAPAK web app on http://localhost:8090 (read a gauge, AI vs MAAPAK, task factory, hand check)
  site       write the static copy of the app to site/ (for GitHub Pages)
  catalogue  build the task factory's tasks for the online copies (site/factory: type x level x seeds)
  start      what the image does with no command: the public app on $PORT when a host sets it (Render),
             otherwise this help
  check      run the organisers' Track 2 format checker on this repository
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-26b-a4b-it:free"   # free; see `models`


def _models(s: str) -> list[str]:
    return [m.strip() for m in s.split(",") if m.strip()]


def cmd_generate(a):
    from .build import build_from_spec
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    out = Path(a.out)
    print(f"generating {spec.get('name', a.spec)} -> {out}")
    funnel = build_from_spec(spec, out)
    print(json.dumps({k: v for k, v in funnel.items() if k != "spec"}, indent=2))
    return 0


def cmd_build(a):
    from gen.families.gauge.templates import TaskRejected
    from .build import build_task
    try:
        rec = build_task(a.template, a.seed, a.difficulty, a.style, Path(a.out))
    except TaskRejected as e:
        print(f"seed {a.seed} could not produce a fair {a.template} task ({e}); try another seed")
        return 2
    print(json.dumps({k: rec[k] for k in ("task_id", "question", "answer", "checks_passed")}, indent=2,
                     ensure_ascii=False))
    if not rec["checks_passed"]:
        print("\n".join(rec["problems"]))
    return 0 if rec["checks_passed"] else 1


def cmd_validate(a):
    from validate.checks import PENDING, run_checks, summary
    from .build import load_tasks
    folder = Path(a.tasks)
    tasks = load_tasks(folder)
    bad = 0
    for t in tasks:
        s = summary(run_checks(t, folder))
        ok = all(s.values())
        bad += not ok
        fails = [k for k, v in s.items() if not v]
        print(f"{'PASS' if ok else 'FAIL'}  {t['task_id']}  ({sum(s.values())}/{len(s)} checks)"
              + (f"  failed: {', '.join(fails)}" if fails else ""))
    note = f" ({', '.join(PENDING)} not run)" if PENDING else ""
    print(f"{len(tasks) - bad}/{len(tasks)} tasks pass every check{note}")
    return 1 if bad else 0


def cmd_gallery(a):
    from .gallery import gallery
    out = Path(a.out) if a.out else Path(a.tasks) / "gallery.png"
    gallery(Path(a.tasks), out, cols=a.cols)
    print(f"wrote {out}")
    return 0


def cmd_read(a):
    import numpy as np
    from PIL import Image
    from reader import viz
    from reader.pipeline import answer, parse_question, pick_ring, value_on
    img = Image.open(a.image)
    try:
        from PIL import ImageOps
        img = ImageOps.exif_transpose(img)  # phone photos store their rotation separately
    except Exception:
        pass
    img = img.convert("RGB")
    if max(img.size) > 1600:  # phone photos: work at a size like the generated tasks
        k = 1600 / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    rgb = np.asarray(img)
    q = a.question or ""
    res = answer(rgb, q) if q else answer(rgb, "What does it read?")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(a.image).stem
    for name, im in viz.stages(rgb, res).items():
        Image.fromarray(im).save(out / f"{stem}_{name}.png")
    for i, d in enumerate(res.get("dials", [])):
        if not d.get("ok"):
            print(f"dial {i + 1}: not readable ({d.get('reason')})")
            continue
        for kind, p in d["pointers"].items():
            for ring in d["rings"]:
                if ring.get("ok"):
                    v, sd = value_on(ring, p)
                    print(f"dial {i + 1}: {kind} pointer on the {ring['color']} scale reads {v:.3f} ± {2.5 * sd:.3f}"
                          f"  (numbers used: {', '.join(f'{n['value']:g}' for n in ring['numbers'])})")
        if d.get("plate"):
            print(f"dial {i + 1}: plate {d['plate']['tag']}  MAX {d['plate']['max']}")
    if q:
        print(f"question: {q}")
        print(f"answer: {res.get('answer')!r}  [{res['status']}]" + (f"  {res.get('reason')}" if res.get('reason') else ""))
    if a.limit is not None and res.get("dials"):
        d = res["dials"][0]
        ring, _ = pick_ring(d, a.unit) if d.get("ok") else (None, "")
        if ring and "main" in d["pointers"]:
            v, sd = value_on(ring, d["pointers"]["main"])
            e = 2.5 * sd
            verdict = "UNSAFE" if v - e > a.limit else ("SAFE" if v + e < a.limit else "CHECK MANUALLY")
            print(f"limit {a.limit:g}: reading {v:.3f} ± {e:.3f} -> {verdict}")
        else:
            print(f"limit {a.limit:g}: CHECK MANUALLY (the dial could not be read)")
    print(f"stage images in {out}")
    return 0


def cmd_reader_eval(a):
    from reader.evaluate import evaluate, markdown, write
    from .build import load_tasks
    folder = Path(a.tasks)
    tasks = load_tasks(folder)
    print(f"MAAPAK reader on {len(tasks)} tasks in {folder}")
    res = evaluate(tasks, folder)
    out = Path(a.out) if a.out else folder
    write(res, out)
    print(markdown(res["summary"]))
    print(f"wrote {out / 'reader_report.md'}")
    return 0


def cmd_mutate(a):
    from validate.mutation import MUTATIONS, run_mutation
    from .build import load_tasks
    folder = Path(a.tasks)
    tasks = load_tasks(folder)
    picked, seen = [], Counter()
    for t in tasks:
        if seen[t["question_type"]] < a.per_type:
            picked.append(t)
            seen[t["question_type"]] += 1
    rows = []
    print(f"mutation testing: {len(MUTATIONS)} kinds of break x {len(picked)} valid tasks "
          f"({a.per_type} per question type)")
    for name in MUTATIONS:
        res = [r for r in (run_mutation(name, t, folder) for t in picked) if r is not None]
        caught = sum(r["caught"] for r in res)
        by = Counter(k for r in res for k in r["caught_by"])
        rows.append({"mutation": name, "applied": len(res), "caught": caught, "caught_by": dict(by)})
        print(f"  {'CAUGHT' if caught == len(res) else 'MISSED'}  {name:26s} {caught}/{len(res)}  "
              f"by: {', '.join(f'{k} ({v})' for k, v in by.most_common())}")
    total, caught = sum(r["applied"] for r in rows), sum(r["caught"] for r in rows)
    print(f"{caught}/{total} broken tasks caught ({caught / total:.0%})")
    out = Path(a.out) if a.out else folder / "mutation_report.json"
    out.write_text(json.dumps({"caught": caught, "total": total, "mutations": rows}, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0 if caught == total else 1


def _quota_line():
    from eval.client import CallFailed, key_status
    try:
        q = key_status()
    except (CallFailed, OSError, ValueError) as e:
        return f"free requests left today: unknown ({str(e)[:80]})"
    return (f"free requests left today: {q['remaining']} of {q['limit']} (used {q['used']}; the count resets at "
            f"00:00 UTC = 05:30 IST)")


def _run_reader(tasks, folder: Path, out: Path):
    from reader.evaluate import evaluate as reader_evaluate, write
    print(f"MAAPAK reader on the same {len(tasks)} tasks (runs here, no API):")
    write(reader_evaluate(tasks, folder, log=lambda *x: None), out / "reader")


def _reported_settings(a, models: list[str]) -> None:
    """reproduce and fresh repeat the reported run, so a model that needed its own settings there (a larger reply
    budget or a lower reasoning effort, see results/final/run_config.json) gets them here too, unless
    --max-tokens-for or --effort-for is given."""
    if a.max_tokens_for or a.effort_for:
        return
    f = ROOT / "results" / "final" / "run_config.json"
    if not f.is_file():
        return
    cfg = json.loads(f.read_text(encoding="utf-8"))
    tokens = {m: v for m, v in (cfg.get("max_tokens_by_model") or {}).items() if m in models}
    efforts = {m: (v or {}).get("effort") for m, v in (cfg.get("reasoning_by_model") or {}).items()
               if m in models and (v or {}).get("effort")}
    a.max_tokens_for = ",".join(f"{m}={v}" for m, v in tokens.items())
    a.effort_for = ",".join(f"{m}={v}" for m, v in efforts.items())
    for m in sorted(set(tokens) | set(efforts)):
        bits = ([f"max_tokens {tokens[m]}"] if m in tokens else []) + (
            [f"reasoning effort {efforts[m]}"] if m in efforts else [])
        print(f"  {m}: {', '.join(bits)}, as in the reported run (override with --max-tokens-for / --effort-for)")


def _pairs(text: str, conv) -> dict:
    out = {}
    for item in filter(None, (x.strip() for x in text.split(","))):
        name, _, v = item.rpartition("=")
        out[name.strip()] = conv(v.strip())
    return out


def cmd_eval(a):
    from eval.client import OpenRouter
    from eval.report import markdown, write_summary
    from eval.run import evaluate
    from .build import load_tasks
    tasks = load_tasks(Path(a.tasks))
    out = Path(a.out)
    models = _models(a.models)
    real = [m for m in models if not m.startswith("mock/")]
    print(f"{len(tasks)} tasks x {len(models)} models = {len(tasks) * len(models)} replies needed "
          f"({', '.join(models)})")
    if real and not os.environ.get("OPENROUTER_API_KEY", "").strip():
        print("OPENROUTER_API_KEY is not set. In PowerShell: $env:OPENROUTER_API_KEY = Read-Host \"Paste OpenRouter "
              "key\", then pass it to Docker with: docker run -e OPENROUTER_API_KEY ...")
        return 2
    if real:
        print("  " + _quota_line())
    settings = {"temperature": 0, "max_tokens": a.max_tokens, "reasoning": {"effort": a.effort}}
    lock = threading.Lock()

    def say(msg):
        with lock:
            print(msg, flush=True)
    client = OpenRouter(Path(a.cache), settings, max_calls=a.max_calls, log=say,
                        max_tokens_for=_pairs(a.max_tokens_for, int), effort_for=_pairs(a.effort_for, str))
    rows = evaluate(tasks, Path(a.tasks), out, models, settings, workers=a.workers, blind=a.blind,
                    allow_mock=a.allow_mock, passes=a.passes, client=client, log=say)
    for effort in _models(a.fallback_effort):      # e.g. "low,none": lower the effort until nothing is cut off
        cut = {m: sum(1 for r in rows if r["model"] == m and r["error"] == "length") for m in models}
        cut = {m: n for m, n in cut.items() if n}
        if not cut or client.stop_reason:
            break
        for m, n in cut.items():
            was = client.settings_for(m)
            client.attempts.append({"model": m, "max_tokens": was["max_tokens"],
                                    "effort": (was.get("reasoning") or {}).get("effort"),
                                    "cut_off": n, "of": len(tasks), "next_effort": effort})
            client.effort_for[m] = effort
        print(f"cut off at the token limit: {', '.join(f'{m} ({n} of {len(tasks)})' for m, n in cut.items())}. "
              f"Running {'it' if len(cut) == 1 else 'them'} again on every task with reasoning effort {effort}:",
              flush=True)
        client.new_pass()
        rows = evaluate(tasks, Path(a.tasks), out, models, settings, workers=a.workers, blind=a.blind,
                        allow_mock=a.allow_mock, passes=a.passes, client=client, log=say)
    bad = [m for m in models if any(r["model"] == m and (r["status"] != "ok" or r["error"]) for r in rows)]
    keep = [m for m in models if m not in bad]
    if a.drop_incomplete and bad and keep:
        print(f"leaving out of {out} the models with a reply missing or cut off: {', '.join(bad)}. Their replies "
              f"so far stay cached. Rewriting the results from the cache:")
        for m in bad:
            shutil.rmtree(out / "raw" / m.replace("/", "__").replace(":", "_"), ignore_errors=True)
        evaluate(tasks, Path(a.tasks), out, keep, settings, workers=a.workers, blind=a.blind,
                 allow_mock=a.allow_mock, passes=1, client=client, log=lambda *x: None)
    if not a.no_reader and not a.blind:
        _run_reader(tasks, Path(a.tasks), out)
    s = write_summary(out, a.title)
    print(markdown(s, a.title))
    if real:
        print(_quota_line())
    return 0 if s["complete"] else 1


def cmd_models(a):
    from eval.client import FREE_MODELS, free_vision_models, list_models
    try:
        rows = free_vision_models(list_models())
    except Exception as e:  # noqa: BLE001  (network trouble is reported, not raised)
        print(f"could not read OpenRouter's model list: {e}")
        return 1
    print(f"{len(rows)} free OpenRouter models take an image (checked now; the free list changes often):")
    print(f"  {'model ID':52s} {'context':>9s} {'max reply':>10s}  reasoning")
    for r in rows:
        mark = "  <- used here" if r["id"] in FREE_MODELS else ""
        print(f"  {r['id']:52s} {r['context'] or '?':>9} {r['max_output'] or '?':>10}  "
              f"{'yes' if r['reasoning'] else 'no '}{mark}")
    gone = [m for m in FREE_MODELS if m not in {r['id'] for r in rows}]
    if gone:
        print("  not in the free list any more: " + ", ".join(gone) + " (pick another with --models)")
    Path("out").mkdir(exist_ok=True)
    Path("out/free_vision_models.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


def cmd_quota(a):
    print(_quota_line())
    return 0


def cmd_reproduce(a):
    from .build import build_task, canonical_json, load_tasks
    src, out = Path(a.tasks), Path(a.out)
    tasks = load_tasks(src)
    print(f"rebuilding {len(tasks)} tasks from their seeds -> {out}")
    same, rebuilt = 0, []
    for t in tasks:
        rec = build_task(t["template"], t["seed"], t["difficulty"], t["style"], out, t.get("knob_overrides") or {},
                         check=not a.skip_checks)
        checks = {"data": rec["data_sha256"] == t["data_sha256"],
                  "image_bytes": rec["image_sha256"] == t["image_sha256"],
                  "image_pixels": rec["pixels_sha256"] == t["pixels_sha256"],
                  "question": rec["question"] == t["question"], "answer": rec["answer"] == t["answer"]}
        ok = checks["data"] and checks["image_pixels"] and checks["question"] and checks["answer"]
        same += ok
        flags = " ".join(f"{k}={'same' if v else 'DIFF'}" for k, v in checks.items())
        print(f"  {'IDENTICAL' if ok else 'DIFFERENT'}  {t['task_id']}  {flags}")
        rebuilt.append({k: v for k, v in rec.items() if k not in ("problems", "build_seconds")})
    (out / "tasks.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rebuilt),
                                     encoding="utf-8")
    (out / "reproduce_report.json").write_bytes(canonical_json({"identical": same, "total": len(tasks)}))
    print(f"{same}/{len(tasks)} tasks rebuilt identical (data, pixels, question, answer)")
    code = 0 if same == len(tasks) else 1
    if not a.no_eval:
        a.tasks, a.out = str(out), a.results
        _reported_settings(a, _models(a.models))
        code = max(code, cmd_eval(a))
    return code


def cmd_fresh(a):
    from eval.report import markdown, write_summary
    from eval.run import evaluate
    from gen.families.gauge.templates import TEMPLATES, TaskRejected
    from gen.rng import StableRNG
    from .build import build_task
    template = a.template or StableRNG(a.seed).choice(TEMPLATES)
    out = Path(a.out)
    print(f"fresh task: template={template} seed={a.seed} difficulty={a.difficulty}")
    try:
        rec = build_task(template, a.seed, a.difficulty, a.style, out / "tasks")
    except TaskRejected as e:
        print(f"  seed {a.seed} could not produce a fair task ({e}); it is dropped, never scored. Try another seed.")
        return 2
    print(f"  task {rec['task_id']}\n  question: {rec['question']}\n  reference answer: {rec['answer']!r}")
    for k, ok in rec["checks"].items():
        print(f"  check {k:24s} {'pass' if ok else 'FAIL'}")
    if not rec["checks_passed"]:
        print("  this seed did not give a valid task (it would be dropped, never scored); try another seed")
        print("  " + "\n  ".join(rec["problems"]))
        return 2
    (out / "tasks" / "tasks.jsonl").write_text(json.dumps(rec, ensure_ascii=False) + "\n", encoding="utf-8")
    if a.no_eval:
        return 0
    from eval.client import OpenRouter
    settings = {"temperature": 0, "max_tokens": a.max_tokens, "reasoning": {"effort": a.effort}}
    _reported_settings(a, _models(a.models))
    client = OpenRouter(Path(a.cache), settings, max_calls=a.max_calls, log=lambda m: print(m, flush=True),
                        max_tokens_for=_pairs(a.max_tokens_for, int), effort_for=_pairs(a.effort_for, str))
    evaluate([rec], out / "tasks", out / "results", _models(a.models), settings, workers=a.workers, allow_mock=True,
             passes=a.passes, client=client)
    if not a.no_reader:
        _run_reader([rec], out / "tasks", out / "results")
    s = write_summary(out / "results", f"Fresh task {rec['task_id']}")
    print(markdown(s, f"Fresh task {rec['task_id']}"))
    return 0


def cmd_report(a):
    from eval.report import markdown, write_summary
    s = write_summary(Path(a.results), a.title)
    print(markdown(s, a.title))
    return 0


def cmd_readme(a):
    from .deploy import deploy_info
    from .readme import update
    root = ROOT if a.root is None else Path(a.root)
    if a.video_url is not None:
        try:
            deploy_info(root, video_url=a.video_url)
        except ValueError as e:   # a mistyped link: say so, change nothing
            print(f"README not written: {e}")
            return 2
    update(root)
    return 0


def _port(default: int) -> int:
    try:
        return int(os.environ.get("PORT") or default)
    except ValueError:
        return default


def _public_env() -> bool:
    return os.environ.get("MAAPAK_PUBLIC", "").strip().lower() in ("1", "true", "yes")


def cmd_app(a):
    from app.server import serve
    serve(ROOT, port=a.port if a.port else _port(8090), public=a.public or _public_env())
    return 0


def cmd_start(a):
    """The image's default command. A host that runs the image as a web service (Render sets PORT; render.yaml
    also sets MAAPAK_PUBLIC=1) gets the public app; `docker run --rm maapak` with nothing else gets the help."""
    if os.environ.get("PORT") or _public_env():
        from app.server import serve
        serve(ROOT, port=_port(10000), public=True)
        return 0
    print(__doc__)
    print("Nothing to start: give a command (see above), e.g. docker run --rm -v \"${PWD}:/app\" maapak readme")
    return 0


def cmd_catalogue(a):
    from app.catalogue import build_catalogue
    lo, _, hi = a.seeds.partition("-")
    seeds = list(range(int(lo), int(hi or lo) + 1))
    build_catalogue(ROOT, seeds, workers=a.workers)
    return 0


def cmd_site(a):
    from app.site import export
    try:
        export(ROOT, ROOT / a.out, live_url=a.live_url)
    except ValueError as e:   # a mistyped --live-url: say so, change nothing
        print(f"site not written: {e}")
        return 2
    return 0


def cmd_check(a):
    return subprocess.call([sys.executable, str(ROOT / "tools" / "track2-format-check" / "check_submission.py"),
                            a.target] + (["--strict"] if a.strict else []))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="factory", description="MAAPAK: a visual task factory for industrial gauges")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def eval_args(p):
        p.add_argument("--models", default=MODELS, help=f"comma-separated OpenRouter model IDs (default {MODELS})")
        p.add_argument("--max-tokens", type=int, default=32000,
                       help="reply budget (default 32000; lowered per model to what its free provider accepts)")
        p.add_argument("--effort", default="high", help="reasoning effort (default high)")
        p.add_argument("--workers", type=int, default=2, help="requests in flight at once (default 2)")
        p.add_argument("--max-calls", type=int, default=None,
                       help="stop after this many new replies in this run (protects the free daily limit, which "
                            "counts replies)")
        p.add_argument("--passes", type=int, default=3,
                       help="passes over the replies still missing because a provider was busy (default 3; the "
                            "pause before pass n is 90*(n-1) s)")
        p.add_argument("--no-reader", action="store_true", help="do not run the MAAPAK reader on the same tasks")
        p.add_argument("--drop-incomplete", action="store_true",
                       help="after the run, keep only the models that answered every task completely (the others "
                            "stay cached)")
        p.add_argument("--effort-for", default="", help="per-model reasoning effort, e.g. \"vendor/model:free=medium\"")
        p.add_argument("--fallback-effort", default="",
                       help="if a model's reply is cut off, run that model again on every task with this reasoning "
                            "effort; a list (\"low,none\") is tried in order until no reply is cut off")
        p.add_argument("--max-tokens-for", default="",
                       help="per-model reply budgets, e.g. \"vendor/model:free=65536,other/model=16000\" (still "
                            "capped by what the provider accepts)")
        p.add_argument("--cache", default=str(ROOT / "results" / "cache"))
        p.add_argument("--blind", action="store_true", help="send the question without the image")
        p.add_argument("--allow-mock", action="store_true")
        p.add_argument("--title", default="Results")

    p = sub.add_parser("generate", help="build tasks from a spec file")
    p.add_argument("--spec", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_generate)
    p = sub.add_parser("build", help="build one task")
    p.add_argument("--template", required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--difficulty", type=int, default=3)
    p.add_argument("--style", default=None)
    p.add_argument("--out", default="out/build")
    p.set_defaults(fn=cmd_build)
    p = sub.add_parser("validate", help="re-run every check on a task folder")
    p.add_argument("--tasks", required=True)
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("gallery", help="one picture of a whole task folder")
    p.add_argument("--tasks", required=True)
    p.add_argument("--out", default=None)
    p.add_argument("--cols", type=int, default=4)
    p.set_defaults(fn=cmd_gallery)
    p = sub.add_parser("read", help="read a gauge photo with the MAAPAK reader")
    p.add_argument("--image", required=True)
    p.add_argument("--question", default=None, help="a task question (states unit and tolerance)")
    p.add_argument("--limit", type=float, default=None, help="safety limit for a SAFE/UNSAFE verdict")
    p.add_argument("--unit", default=None, help="unit of the limit when the dial has two scales (psi or bar...)")
    p.add_argument("--out", default="out/read")
    p.set_defaults(fn=cmd_read)
    p = sub.add_parser("reader-eval", help="score the MAAPAK reader on a task folder")
    p.add_argument("--tasks", required=True)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_reader_eval)
    p = sub.add_parser("mutate", help="break valid tasks on purpose; every break must be caught")
    p.add_argument("--tasks", required=True)
    p.add_argument("--per-type", type=int, default=1, help="valid tasks to break per question type (default 1)")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_mutate)
    p = sub.add_parser("models", help="list free OpenRouter models that take an image (no key needed)")
    p.set_defaults(fn=cmd_models)
    p = sub.add_parser("quota", help="free-model requests left today for OPENROUTER_API_KEY")
    p.set_defaults(fn=cmd_quota)
    p = sub.add_parser("eval", help="run models on a task folder")
    p.add_argument("--tasks", required=True)
    p.add_argument("--out", required=True)
    eval_args(p)
    p.set_defaults(fn=cmd_eval)
    p = sub.add_parser("reproduce", help="rebuild a task folder from its seeds and prove it is identical")
    p.add_argument("--tasks", default="tasks/final")
    p.add_argument("--out", default="out/rebuild/tasks")
    p.add_argument("--results", default="out/rebuild/results")
    p.add_argument("--no-eval", action="store_true")
    p.add_argument("--skip-checks", action="store_true")
    eval_args(p)
    p.set_defaults(fn=cmd_reproduce)
    p = sub.add_parser("fresh", help="build, check, evaluate and score one new task")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--template", default=None)
    p.add_argument("--difficulty", type=int, default=3)
    p.add_argument("--style", default=None)
    p.add_argument("--out", default="out/fresh")
    p.add_argument("--no-eval", action="store_true")
    eval_args(p)
    p.set_defaults(fn=cmd_fresh)
    p = sub.add_parser("report", help="summarise a results folder")
    p.add_argument("--results", required=True)
    p.add_argument("--title", default="Results")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("readme", help="write the README sections that come from the results")
    p.add_argument("--root", default=None)
    p.add_argument("--video-url", default=None, help="the demo video's address, written under the README title "
                                                     "(kept in configs/deploy.json)")
    p.set_defaults(fn=cmd_readme)
    p = sub.add_parser("app", help="the MAAPAK web app (docker run -p 127.0.0.1:8090:8090 ...)")
    p.add_argument("--port", type=int, default=None, help="port (default $PORT, else 8090)")
    p.add_argument("--public", action="store_true",
                   help="public mode (as hosted): reads uploaded photos, shows the reported results; building "
                        "tasks, asking models and saving verdicts are off")
    p.set_defaults(fn=cmd_app)
    p = sub.add_parser("start", help="default command of the image: the public app on $PORT (Render), else help")
    p.set_defaults(fn=cmd_start)
    p = sub.add_parser("catalogue", help="tasks built ahead for the factory tab of the online copies")
    p.add_argument("--seeds", default="1-8", help="seed range, e.g. 1-8")
    p.add_argument("--workers", type=int, default=3, help="parallel builds (each needs up to about 600 MB)")
    p.set_defaults(fn=cmd_catalogue)
    p = sub.add_parser("site", help="static copy of the app for GitHub Pages")
    p.add_argument("--out", default="site")
    p.add_argument("--live-url", default=None,
                   help="address of the hosted app (Render), linked from the static copy and the README; saved "
                        "in configs/deploy.json, so later runs keep it")
    p.set_defaults(fn=cmd_site)
    p = sub.add_parser("check", help="run the organisers' format checker")
    p.add_argument("target", nargs="?", default=str(ROOT))
    p.add_argument("--strict", action="store_true")
    p.set_defaults(fn=cmd_check)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
