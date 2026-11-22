"""The prompt sent with every task, answer extraction and scoring."""
from __future__ import annotations

import re

PROMPT_TEMPLATE = """{question}

How to read the image:
- Use only what you can see in the image.
- Each cord is one continuous cable from plug to plug. Where two cords cross, the cord on top hides the
  one below it for a short stretch; the hidden cord continues on the other side.
- Port numbers and device names are printed on the equipment.

Work it out carefully, then give your final answer on the last line, exactly in this form:
ANSWER: <{hint}>"""

BLIND_NOTE = "(The image is not available to you. Give your best guess anyway.)\n\n"

HINTS = {"integer": "a whole number", "label": "the name exactly as printed", "number": "a number",
         "sequence": "a JSON list", "multiple_choice": "the option letter"}


def build_prompt(task: dict, blind: bool = False) -> str:
    p = PROMPT_TEMPLATE.format(question=task["question"], hint=HINTS[task["answer_type"]])
    return (BLIND_NOTE + p) if blind else p


_ANS = re.compile(r"answer\s*[:：]\s*(.+)", re.I)


def extract(text: str, answer_type: str) -> str:
    """The answer from the reply's last 'ANSWER:' line; empty when there is none."""
    if not text:
        return ""
    hits = _ANS.findall(text)
    if not hits:
        m = re.findall(r"answer is\s*[:\-]?\s*\**([A-Za-z0-9\-\.]+)", text, re.I)
        if not m:
            return ""
        raw = m[-1]
    else:
        raw = hits[-1]
    raw = raw.strip().strip("*`'\"<>[](). ").replace("**", "")
    if answer_type == "integer":
        m = re.search(r"-?\d+", raw)
        return m.group(0) if m else ""
    if answer_type == "label":
        m = re.search(r"[A-Za-z0-9][A-Za-z0-9\-_.]*", raw)
        return m.group(0).rstrip(".") if m else ""
    return raw


def norm_label(s: str) -> str:
    return re.sub(r"[^a-z0-9\-]", "", str(s).lower())


def score(parsed: str, ref, answer_type: str) -> int:
    if parsed == "":
        return 0
    if answer_type == "integer":
        try:
            return int(int(parsed) == int(ref))
        except ValueError:
            return 0
    if answer_type == "label":
        return int(norm_label(parsed) == norm_label(ref))
    return int(str(parsed).strip() == str(ref).strip())
