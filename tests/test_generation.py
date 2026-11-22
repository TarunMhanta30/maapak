"""Determinism and generation: the same seed always gives the same data, image, question and answer."""
import json
from pathlib import Path

import pytest

from factory.build import build_task, canonical_json, load_tasks
from gen.families.rack import render as R
from gen.families.rack.templates import TEMPLATES, make_task_data
from gen.rng import StableRNG, derive_seed

ROOT = Path(__file__).resolve().parent.parent


def test_rng_sequence_is_fixed():
    r = StableRNG(42)
    assert [round(r.random(), 12) for _ in range(3)] == [0.639426798458, 0.025010755223, 0.275029318369]
    assert r.randint(1, 48) == 11
    assert r.choice(["a", "b", "c", "d"]) == "c"
    assert derive_seed("jaal", 1, "x") == 1481954789214442556


@pytest.mark.parametrize("template", TEMPLATES)
def test_same_seed_same_data_and_image(template):
    a = make_task_data(template, 11, 2, "field")
    b = make_task_data(template, 11, 2, "field")
    assert canonical_json(a) == canonical_json(b)
    assert R.render(a["scene"], a["style"]) == R.render(b["scene"], b["style"])
    c = make_task_data(template, 12, 2, "field")
    assert canonical_json(a) != canonical_json(c)


@pytest.mark.parametrize("template", TEMPLATES)
def test_answer_types(template):
    d = make_task_data(template, 5, 1, "doc")
    q = d["question"]
    if q["answer_type"] == "integer":
        assert isinstance(q["answer"], int)
    else:
        assert q["answer_type"] == "label" and isinstance(q["answer"], str)
    assert str(q["answer"]) not in q["text"].split()
    assert d["references"]


def test_reported_tasks_rebuild_identical(tmp_path):
    tasks = load_tasks(ROOT / "tasks" / "final")
    assert len(tasks) == 10
    for t in tasks[:3]:
        rec = build_task(t["template"], t["seed"], t["difficulty"], t["style"], tmp_path, check=False, solution=False)
        assert rec["data_sha256"] == t["data_sha256"]
        assert rec["image_sha256"] == t["image_sha256"]
        assert rec["question"] == t["question"] and rec["answer"] == t["answer"]


def test_reported_set_covers_every_template_and_style():
    tasks = load_tasks(ROOT / "tasks" / "final")
    assert {t["template"] for t in tasks} == set(TEMPLATES)
    assert {t["style"] for t in tasks} == {"field", "doc"}
    assert all(t["checks_passed"] for t in tasks)
    spec = json.loads((ROOT / "configs" / "final.json").read_text())
    assert spec["rule"] == "first_valid"
