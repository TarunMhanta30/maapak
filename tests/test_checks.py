"""The checks: valid tasks pass all of them, and deliberately broken tasks are caught."""
from pathlib import Path

import pytest

from factory.build import build_task
from gen.families.gauge.templates import TEMPLATES, TaskRejected
from validate.mutation import run_mutation


def _valid(template, level, out: Path, start=1):
    for seed in range(start, start + 30):
        try:
            rec = build_task(template, seed, level, None, out)
        except TaskRejected:
            continue
        if rec["checks_passed"]:
            return rec
    raise AssertionError(f"no valid {template} task in 30 seeds")


@pytest.fixture(scope="module")
def tasks(tmp_path_factory):
    out = tmp_path_factory.mktemp("tasks")
    return out, {t: _valid(t, 2, out) for t in ("read_value", "peak_hold", "safety_panel")}


def test_every_template_gives_valid_tasks(tmp_path):
    for t in TEMPLATES:
        rec = _valid(t, 3, tmp_path)
        assert all(rec["checks"].values()), rec["problems"]
        assert rec["checks"]["reader_agrees"]  # the 10th check runs on every task


@pytest.mark.parametrize("mutation", ["wrong_answer_key", "pointer_drawn_off", "printed_numbers_shifted",
                                      "glare_over_pointer", "second_main_pointer", "answer_in_question",
                                      "unreadable_numbers", "camera_too_steep", "data_edited_after_render",
                                      "trap_inside_tolerance"])
def test_broken_reading_task_is_caught(tasks, mutation):
    out, recs = tasks
    r = run_mutation(mutation, recs["read_value"], out)
    assert r["caught"], r


def test_peak_pointer_mixup_is_caught(tasks):
    out, recs = tasks
    for m in ("wrong_answer_key", "pointer_drawn_off", "trap_inside_tolerance"):
        assert run_mutation(m, recs["peak_hold"], out)["caught"]


def test_second_boiler_over_is_caught(tasks):
    out, recs = tasks
    r = run_mutation("second_boiler_over", recs["safety_panel"], out)
    assert r["caught"] and "independent_answer" in r["caught_by"]
