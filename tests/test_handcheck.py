"""Hand check: the review material, saving verdicts, and the README section writer."""
import json
from pathlib import Path

from app.review import explain, load, save
from factory.readme import _replace_section

ROOT = Path(__file__).resolve().parents[1]


def test_verdicts_are_saved_and_replace_old_entries(tmp_path):
    f = tmp_path / "hand_check.json"
    f.write_text(json.dumps([{"task_id": "t1", "by": "x", "reading": "garbage"}]))   # an older, unusable format
    assert load(f) == []
    save(f, "t1", "matches", "Tarun Mhanta")
    save(f, "t2", "differs", "Tarun Mhanta", "needle looks one tick lower")
    save(f, "t1", "matches", "Tarun Mhanta")
    got = {e["task_id"]: e for e in load(f)}
    assert set(got) == {"t1", "t2"} and got["t2"]["note"] and got["t1"]["verdict"] == "matches"


def test_explanation_matches_the_reference(tmp_path):
    from gen.families.gauge.templates import make_task_data
    data = make_task_data("dual_scale", 3, 2)
    lines = " ".join(explain(data))
    assert "Two scales are printed" in lines and "other-scale trap" in lines
    panel = make_task_data("safety_panel", 5, 2)
    text = " ".join(explain(panel, "B-1"))
    assert text.count("**over**") == 1


def test_readme_section_is_replaced_up_to_the_next_heading():
    text = "# T\n\n## Key findings\n\nold text\n\n## Hand check\n\nkeep\n"
    out = _replace_section(text, "Key findings", "new text")
    assert "## Key findings\n\nnew text\n\n## Hand check\n\nkeep" in out
