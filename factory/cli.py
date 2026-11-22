"""JAAL command line. Run `python -m factory --help`.

  generate   build tasks from a spec file (configs/*.json) into a task folder, every check run
  build      build one task (template, seed, difficulty, style)
  validate   re-run every automatic check on an existing task folder
  eval       run models on a task folder, write responses.csv, run_config.json, raw replies
  reproduce  rebuild a task folder from its seeds, prove it is identical, then evaluate and score it
  fresh      build, check, evaluate and score one brand-new task end to end
  report     write summary.md / summary.json for a results folder
  audit      pilot 0: what the factory's own checks and shortcut baselines say about a task folder
  pilot      generate a pilot set, evaluate it, summarise it
  readme     refresh the auto-generated tables in README.md from the results
  slides     regenerate slides/JAAL_slides.pptx with the current numbers
  site       rebuild the demo page data (site/data.js, site/assets)
  check      run the organisers' Track 2 format checker on this repository
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = "anthropic/claude-haiku-5.5,openai/gpt-6-luna"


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
    from gen.families.rack.templates import TaskRejected
    from .build import build_task
    try:
        rec = build_task(a.template, a.seed, a.difficulty, a.style, Path(a.out))
    except TaskRejected as e:
        print(f"seed {a.seed} could not produce a fair {a.template} scene ({e}); try another seed")
        return 2
    print(json.dumps({k: rec[k] for k in ("task_id", "question", "answer", "checks_passed")}, indent=2))
    if not rec["checks_passed"]:
        print("\n".join(rec["problems"]))
    return 0 if rec["checks_passed"] else 1


def cmd_validate(a):
    from validate.checks import run_checks, summary
    from .build import load_tasks
    folder = Path(a.tasks)
    bad = 0
    for t in load_tasks(folder):
        res = run_checks(t, folder)
        s = summary(res)
        ok = all(s.values())
        bad += not ok
        fails = [k for k, v in s.items() if not v]
        print(f"{'PASS' if ok else 'FAIL'}  {t['task_id']}" + (f"  failed: {', '.join(fails)}" if fails else ""))
    print(f"{bad} task(s) failed")
    return 1 if bad else 0


def cmd_eval(a):
    from eval.report import markdown, write_summary
    from eval.run import evaluate
    from .build import load_tasks
    tasks = load_tasks(Path(a.tasks))
    out = Path(a.out)
    settings = {"temperature": 0, "max_tokens": a.max_tokens, "reasoning": {"effort": a.effort}}
    evaluate(tasks, Path(a.tasks), out, _models(a.models), settings, cache_dir=Path(a.cache), workers=a.workers,
             blind=a.blind, allow_mock=a.allow_mock)
    s = write_summary(out, a.title)
    print(markdown(s, a.title))
    return 0 if s["complete"] else 1


def cmd_reproduce(a):
    from validate.checks import pixels_sha256, sha256
    from .build import build_task, canonical_json, load_tasks
    src = Path(a.tasks)
    out = Path(a.out)
    tasks = load_tasks(src)
    print(f"rebuilding {len(tasks)} tasks from their seeds -> {out}")
    same = 0
    rebuilt = []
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
    (out / "tasks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rebuilt), encoding="utf-8")
    (out / "reproduce_report.json").write_bytes(canonical_json({"identical": same, "total": len(tasks)}))
    print(f"{same}/{len(tasks)} tasks rebuilt identical (data, pixels, question, answer)")
    code = 0 if same == len(tasks) else 1
    if not a.no_eval:
        a.tasks, a.out = str(out), a.results
        code = max(code, cmd_eval(a))
    return code


def cmd_fresh(a):
    from eval.report import markdown, write_summary
    from eval.run import evaluate
    from gen.families.rack.templates import TEMPLATES
    from gen.rng import StableRNG
    from .build import build_task
    rng = StableRNG(a.seed)
    template = a.template or rng.choice(TEMPLATES)
    out = Path(a.out)
    print(f"fresh task: template={template} seed={a.seed} difficulty={a.difficulty}")
    from gen.families.rack.templates import TaskRejected
    try:
        rec = build_task(template, a.seed, a.difficulty, a.style, out / "tasks")
    except TaskRejected as e:
        print(f"  seed {a.seed} could not produce a fair scene ({e}); it is dropped, never scored. Try another seed.")
        return 2
    print(f"  task {rec['task_id']}\n  question: {rec['question']}\n  reference answer: {rec['answer']!r}")
    for k, ok in rec["checks"].items():
        print(f"  check {k:24s} {'pass' if ok else 'FAIL'}")
    if not rec["checks_passed"]:
        print("  this seed did not give a valid task (it would be dropped, never scored); try another seed")
        print("  " + "\n  ".join(rec["problems"]))
        return 2
    (out / "tasks" / "tasks.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
    if a.no_eval:
        return 0
    settings = {"temperature": 0, "max_tokens": a.max_tokens, "reasoning": {"effort": a.effort}}
    evaluate([rec], out / "tasks", out / "results", _models(a.models), settings, cache_dir=Path(a.cache),
             workers=a.workers, allow_mock=True)
    s = write_summary(out / "results", f"Fresh task {rec['task_id']}")
    print(markdown(s, f"Fresh task {rec['task_id']}"))
    return 0


def cmd_report(a):
    from eval.report import markdown, write_summary
    s = write_summary(Path(a.results), a.title)
    print(markdown(s, a.title))
    return 0


def cmd_audit(a):
    from .audit import audit
    audit(Path(a.tasks), Path(a.out))
    return 0


def cmd_pilot(a):
    a.spec = a.spec
    a.out = str(ROOT / "tasks" / "pilots" / a.name)
    cmd_generate(a)
    a.tasks = a.out
    a.out = str(ROOT / "results" / "pilots" / a.name)
    a.title = f"Pilot {a.name}"
    return cmd_eval(a)


def cmd_readme(a):
    from .readme import refresh
    refresh(ROOT)
    return 0


def cmd_slides(a):
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_slides", ROOT / "scripts" / "make_slides.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    return 0


def cmd_site(a):
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    return 0


def cmd_check(a):
    return subprocess.call([sys.executable, str(ROOT / "tools" / "track2-format-check" / "check_submission.py"),
                            a.target] + (["--strict"] if a.strict else []))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="factory", description="JAAL: a visual task factory for network rack cabling")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def eval_args(p, default_out=None):
        p.add_argument("--models", default=MODELS, help=f"comma-separated OpenRouter model IDs (default {MODELS})")
        p.add_argument("--max-tokens", type=int, default=64000)
        p.add_argument("--effort", default="high", help="reasoning effort (default high)")
        p.add_argument("--workers", type=int, default=4)
        p.add_argument("--cache", default=str(ROOT / "results" / "cache"))
        p.add_argument("--blind", action="store_true", help="send the question without the image")
        p.add_argument("--allow-mock", action="store_true")
        p.add_argument("--title", default="Results")

    p = sub.add_parser("generate"); p.add_argument("--spec", required=True); p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_generate)
    p = sub.add_parser("build")
    p.add_argument("--template", required=True); p.add_argument("--seed", type=int, required=True)
    p.add_argument("--difficulty", type=int, default=3); p.add_argument("--style", default=None)
    p.add_argument("--out", default="out/build"); p.set_defaults(fn=cmd_build)
    p = sub.add_parser("validate"); p.add_argument("--tasks", required=True); p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("eval"); p.add_argument("--tasks", required=True); p.add_argument("--out", required=True)
    eval_args(p); p.set_defaults(fn=cmd_eval)
    p = sub.add_parser("reproduce"); p.add_argument("--tasks", default="tasks/final")
    p.add_argument("--out", default="out/rebuild/tasks"); p.add_argument("--results", default="out/rebuild/results")
    p.add_argument("--no-eval", action="store_true"); p.add_argument("--skip-checks", action="store_true")
    eval_args(p); p.set_defaults(fn=cmd_reproduce)
    p = sub.add_parser("fresh"); p.add_argument("--seed", type=int, required=True)
    p.add_argument("--template", default=None); p.add_argument("--difficulty", type=int, default=3)
    p.add_argument("--style", default=None); p.add_argument("--out", default="out/fresh")
    p.add_argument("--no-eval", action="store_true"); eval_args(p); p.set_defaults(fn=cmd_fresh)
    p = sub.add_parser("report"); p.add_argument("--results", required=True); p.add_argument("--title", default="Results")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("audit"); p.add_argument("--tasks", required=True); p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_audit)
    p = sub.add_parser("pilot"); p.add_argument("--spec", required=True); p.add_argument("--name", required=True)
    eval_args(p); p.set_defaults(fn=cmd_pilot)
    p = sub.add_parser("readme"); p.set_defaults(fn=cmd_readme)
    p = sub.add_parser("slides"); p.set_defaults(fn=cmd_slides)
    p = sub.add_parser("site"); p.set_defaults(fn=cmd_site)
    p = sub.add_parser("check"); p.add_argument("target", nargs="?", default=str(ROOT))
    p.add_argument("--strict", action="store_true"); p.set_defaults(fn=cmd_check)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
