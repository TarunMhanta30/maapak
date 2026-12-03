"""Where the MAAPAK app is published: the static copy on GitHub Pages and the public app on Render. Kept in
configs/deploy.json, written by `site --live-url`, read by `site` and `readme`."""
from __future__ import annotations

import json
from pathlib import Path

DEPLOY = "configs/deploy.json"
PAGES_URL = "https://tarunmhanta30.github.io/maapak/"


def deploy_info(root: Path, live_url: str | None = None) -> dict:
    """The published addresses. A live_url given here is saved, so later runs of `site` and `readme` keep it
    ("" removes it)."""
    f = Path(root) / DEPLOY
    info = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    info.setdefault("pages_url", PAGES_URL)
    info.setdefault("live_url", "")
    if live_url is not None:
        live_url = live_url.strip().rstrip("/")
        if live_url and not live_url.startswith(("https://", "http://")):
            raise ValueError(f"--live-url must start with https:// (got {live_url!r})")
        info["live_url"] = live_url
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


def live_line(info: dict) -> str:
    """The README line under the title."""
    parts = [f"Live demo (no install): {info['pages_url']}"]
    if info.get("live_url"):
        parts.append(f"Live app (reads your own gauge photo): {info['live_url']} (free server; the first visit "
                     f"wakes it in about a minute)")
    parts.append("Demo video: linked on the submission form")
    return " · ".join(parts)
