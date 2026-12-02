"""The generator: tidy scales, exact value <-> angle mapping, deterministic tasks, stated tolerances."""
import json

import pytest

from gen.families.gauge import scale as S
from gen.families.gauge.render import render_array
from gen.families.gauge.templates import TEMPLATES, TaskRejected, make_task_data

SW = {"start_deg": 225.0, "sweep_deg": 270.0}


@pytest.mark.parametrize("lo,hi,step", [(0, 10, 2), (0, 16, 2), (0, 6, 1), (0, 2.5, 0.5), (-1, 3, 0.5),
                                        (-20, 120, 20), (50, 250, 25)])
def test_tidy_scales_label_both_ends(lo, hi, step):
    st, div = S.nice_steps(lo, hi)
    assert st == step
    ring = S.make_ring("bar", lo, hi, SW)
    vals = [l["value"] for l in ring["labels"]]
    assert vals[0] == lo and vals[-1] == hi


def test_angle_and_value_are_inverse():
    for v in (0.0, 2.35, 7.5, 10.0):
        a = S.angle_of(SW, 0, 10, v)
        assert abs(S.value_of(SW, 0, 10, a) - v) < 1e-12
    assert S.angle_of(SW, 0, 10, 0) == 225.0 and S.angle_of(SW, 0, 10, 10) == -45.0


def test_secondary_ring_converts_exactly():
    ring = S.make_ring("psi", 0, 10, SW, a=S.PSI_PER_BAR, exact=False)
    lab = next(l for l in ring["labels"] if l["value"] == 100)
    assert abs(S.value_of(SW, 0, 10, lab["angle"]) * S.PSI_PER_BAR - 100) < 1e-9


def test_printed_minus_sign():
    assert S.label_text(-1) == "−1" and S.label_text(0.5) == "0.5" and S.fmt(-0.25) == "-0.25"


def _first(template, level, start=1):
    for seed in range(start, start + 40):
        try:
            return seed, make_task_data(template, seed, level)
        except TaskRejected:
            continue
    raise AssertionError(f"no {template} task in 40 seeds")


@pytest.mark.parametrize("template", TEMPLATES)
def test_same_seed_same_task(template):
    seed, a = _first(template, 2)
    b = make_task_data(template, seed, 2)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert (render_array(a["scene"]) == render_array(b["scene"])).all()


@pytest.mark.parametrize("template", TEMPLATES)
def test_question_states_tolerance_and_unit(template):
    _, d = _first(template, 3)
    q = d["question"]
    if q["answer_type"] == "number":
        assert f"±{S.fmt(q['tolerance_abs'])} {q['unit']}" in q["text"]
        assert q["tolerance_abs"] > 0
    else:
        assert q["answer_type"] == "label" and q["answer"].startswith("B-")
    assert d["references"] and d["traps"]


@pytest.mark.parametrize("template", TEMPLATES)
def test_rebuild_with_recorded_style_is_identical(template):
    """The judges rebuild from (template, seed, difficulty, style): naming the style must not change the task."""
    seed, a = _first(template, 3)
    b = make_task_data(template, seed, 3, a["style"])
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
