"""The organisers' format checker passes on a copy of the repository whose results folder is filled by the
offline mock models (the real results need the OpenRouter key)."""
import importlib.util
import shutil
from pathlib import Path

from eval.run import evaluate
from factory.build import load_tasks

ROOT = Path(__file__).resolve().parent.parent


def _checker():
    spec = importlib.util.spec_from_file_location("check_submission",
                                                  ROOT / "tools" / "track2-format-check" / "check_submission.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_format_checker_has_no_fail(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("README.md", "Dockerfile", "requirements.txt"):
        shutil.copy(ROOT / name, repo / name)
    for d in ("validate", "eval", "factory", "gen", "configs", "docs"):
        shutil.copytree(ROOT / d, repo / d, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tasks" / "final", repo / "tasks" / "final")
    tasks = load_tasks(repo / "tasks" / "final")
    evaluate(tasks, repo / "tasks" / "final", repo / "results" / "final", ["mock/oracle", "mock/trap"],
             cache_dir=tmp_path / "cache", allow_mock=True)
    rep, chosen = _checker().run(repo)
    fails = [m for _, lv, m in rep.items if lv == "FAIL"]
    assert not fails, fails
    assert chosen == {"tasks": "tasks/final", "results": "results/final"}
