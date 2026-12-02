"""Answer extraction, tolerance scoring and the results file format (with mock models, no API key)."""
import csv

from eval.prompt import build_prompt, extract, score
from eval.run import COLUMNS, evaluate, trap_kinds


def _task(**kw):
    t = {"task_id": "t1", "question": "What does it read, in bar? Answers within ±0.1 bar count as correct.",
         "answer": 6.35, "answer_type": "number", "tolerance_abs": 0.1, "question_type": "read_value",
         "difficulty": 2, "style": "classic", "image": "x.png",
         "traps": [{"kind": "nearest_number", "answer": 6.0}]}
    t.update(kw)
    return t


def test_extract_numbers():
    assert extract("so about six and a third\nANSWER: 6.3 bar", "number") == "6.3"
    assert extract("ANSWER: **−0.4**", "number") == "-0.4"
    assert extract("ANSWER: 2,5", "number") == "2.5"
    assert extract("ANSWER: 1,450 psi", "number") == "1450"
    assert extract("no final line", "number") == ""
    assert extract("ANSWER: B-3.", "label") == "B-3"


def test_tolerance_scoring():
    t = _task()
    assert score("6.3", t) == 1 and score("6.45", t) == 1 and score("6.2", t) == 0 and score("", t) == 0
    assert score("b-3", {"answer": "B-3", "answer_type": "label"}) == 1


def test_failure_modes():
    t = _task()
    assert trap_kinds(t, "6.0") == ["nearest_number"]
    assert trap_kinds(t, "9") == ["other"] and trap_kinds(t, "") == ["no_answer"]


def test_prompt_keeps_the_tolerance():
    assert "±0.1" in build_prompt(_task())


def test_mock_run_writes_the_ten_columns(tmp_path):
    from PIL import Image
    Image.new("RGB", (8, 8)).save(tmp_path / "x.png")
    out = tmp_path / "results"
    rows = evaluate([_task()], tmp_path, out, ["mock/oracle", "mock/trap"], cache_dir=tmp_path / "c",
                    log=lambda *a: None)
    assert {r["model"]: r["correct"] for r in rows} == {"mock/oracle": 1, "mock/trap": 0}
    with (out / "responses.csv").open(encoding="utf-8") as f:
        assert tuple(csv.DictReader(f).fieldnames) == COLUMNS
