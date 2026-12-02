"""Hand check agreement and the README section writer."""
from factory.handcheck import _agrees
from factory.readme import _replace_section


def test_hand_reading_agrees_within_tolerance():
    t = {"answer_type": "number", "answer": 13.5, "tolerance_abs": 0.25}
    assert _agrees(t, "13.4") and _agrees(t, "13,7 bar") and not _agrees(t, "14") and not _agrees(t, "abc")
    assert _agrees({"answer_type": "label", "answer": "B-3"}, "b-3") and not _agrees(
        {"answer_type": "label", "answer": "B-3"}, "B-4")


def test_readme_section_is_replaced_up_to_the_next_heading():
    text = "# T\n\n## Key findings\n\nold text\n\n## Hand check\n\nkeep\n"
    out = _replace_section(text, "Key findings", "new text")
    assert "new text" in out and "old text" not in out and "## Hand check\n\nkeep" in out
    assert "## Key findings\n\nnew text\n\n## Hand check" in out
