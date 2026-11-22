"""The checks accept the reported tasks and catch broken ones."""
import copy
import json
import shutil
from pathlib import Path

from factory.build import load_tasks
from validate import fairness, solvers
from validate.checks import run_checks, summary

ROOT = Path(__file__).resolve().parent.parent
FINAL = ROOT / "tasks" / "final"


def _copy_task(tmp: Path, t: dict) -> Path:
    for sub in ("data", "images"):
        (tmp / sub).mkdir(parents=True, exist_ok=True)
    shutil.copy(FINAL / t["data"], tmp / t["data"])
    shutil.copy(FINAL / t["image"], tmp / t["image"])
    return tmp


def test_solver_agrees_with_every_reported_answer():
    for t in load_tasks(FINAL):
        data = json.loads((FINAL / t["data"]).read_text())
        assert solvers.answer_from_links(data, solvers.links_from_data(data)) == t["answer"]
        assert solvers.uniqueness(data)[0]
        assert t["answer"] not in solvers.shortcut_predictions(data).values()


def test_all_checks_pass_on_a_reported_task():
    t = next(x for x in load_tasks(FINAL) if x["template"] == "trace_port")
    res = run_checks(t, FINAL)
    assert all(summary(res).values()), {k: v.get("problems") for k, v in res.items() if not v["pass"]}
    assert res["pixel_solver"]["pixel_answer"] == t["answer"]


def test_wrong_answer_is_caught(tmp_path):
    t = next(x for x in load_tasks(FINAL) if x["template"] == "ot_breach")
    _copy_task(tmp_path, t)
    bad = dict(t, answer=t["answer"] + 1)
    s = summary(run_checks(bad, tmp_path))
    assert not s["independent_answer"] and not s["schema"] and not s["pixel_solver"]


def test_edited_image_is_caught(tmp_path):
    t = next(x for x in load_tasks(FINAL) if x["template"] == "spof")
    _copy_task(tmp_path, t)
    from PIL import Image
    p = tmp_path / t["image"]
    im = Image.open(p).convert("RGB")
    im.putpixel((800, 600), (255, 0, 0))
    im.save(p)
    s = summary(run_checks(t, tmp_path))
    assert not s["data_first"]


def test_unfair_geometry_is_caught():
    t = next(x for x in load_tasks(FINAL) if x["template"] == "trace_port")
    data = json.loads((FINAL / t["data"]).read_text())
    ok = fairness.check_geometry(data)
    assert ok["pass"], ok["problems"]
    bad = copy.deepcopy(data)
    c0, c1 = bad["scene"]["cables"][0], bad["scene"]["cables"][1]
    c1["ctrl"] = [[x + 6.0, y] for x, y in c0["ctrl"]]       # a second cord running right beside the first
    res = fairness.check_geometry(bad)
    assert not res["pass"]
    assert any("deg" in p or "plug" in p for p in res["problems"])
