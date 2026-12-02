"""The prompt sent with every task, answer extraction and scoring."""
from __future__ import annotations

import re

PROMPT_TEMPLATE = """{question}

How to read the image:
- Use only what you can see in the image.
- Read the numbers printed on the dial's scale and count the small tick marks between them.
- Give the value the question asks for, in the unit it asks for.

Work it out carefully, then give your final answer on the last line, exactly in this form:
ANSWER: <{hint}>"""

BLIND_NOTE = "(The image is not available to you. Give your best guess anyway.)\n\n"

HINTS = {"number": "a number only, without the unit", "integer": "a whole number",
         "label": "the tag exactly as printed", "sequence": "a JSON list", "multiple_choice": "the option letter"}


def build_prompt(task: dict, blind: bool = False) -> str:
    p = PROMPT_TEMPLATE.format(question=task["question"], hint=HINTS[task["answer_type"]])
    return (BLIND_NOTE + p) if blind else p


_ANS = re.compile(r"answer\s*[:：]\s*(.+)", re.I)
_NUM = re.compile(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)")


def extract(text: str, answer_type: str) -> str:
    """The answer from the reply's last 'ANSWER:' line; empty when there is none."""
    if not text:
        return ""
    hits = _ANS.findall(text)
    if not hits:
        m = re.findall(r"answer is\s*[:\-]?\s*\**([A-Za-z0-9\-\.−]+)", text, re.I)
        if not m:
            return ""
        raw = m[-1]
    else:
        raw = hits[-1]
    raw = raw.strip().strip("*`'\"<>[](). ").replace("**", "").replace("−", "-").replace("–", "-")
    if answer_type in ("number", "integer"):
        raw = re.sub(r"(?<=\d),(?=\d{3}\b)", "", raw)  # 1,000 -> 1000
        raw = re.sub(r"(?<=\d),(?=\d)", ".", raw)      # 2,5 -> 2.5
        m = _NUM.search(raw)
        if not m:
            return ""
        v = m.group(0)
        return v if answer_type == "number" else (str(int(float(v))) if float(v).is_integer() else v)
    if answer_type == "label":
        m = re.search(r"[A-Za-z0-9][A-Za-z0-9\-_.]*", raw)
        return m.group(0).rstrip(".") if m else ""
    return raw


def norm_label(s: str) -> str:
    return re.sub(r"[^a-z0-9\-]", "", str(s).lower())


def score(parsed: str, task: dict) -> int:
    if parsed == "":
        return 0
    at, ref = task["answer_type"], task["answer"]
    if at == "number":
        try:
            return int(abs(float(parsed) - float(ref)) <= float(task.get("tolerance_abs") or 0) + 1e-9)
        except ValueError:
            return 0
    if at == "integer":
        try:
            return int(float(parsed) == float(ref))
        except ValueError:
            return 0
    if at == "label":
        return int(norm_label(parsed) == norm_label(ref))
    return int(str(parsed).strip() == str(ref).strip())
