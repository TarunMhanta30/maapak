"""Where the MAAPAK app is published: the static copy on GitHub Pages and the public app on Render. Kept in
configs/deploy.json, written by `site --live-url`, read by `site` and `readme`."""
from __future__ import annotations

import json
from pathlib import Path

DEPLOY = "configs/deploy.json"
PAGES_URL = "https://tarunmhanta30.github.io/maapak/"


def deploy_info(root: Path, live_url: str | None = None, video_url: str | None = None) -> dict:
    """The published addresses. A live_url or video_url given here is saved, so later runs of `site` and `readme`
    keep it ("" removes it)."""
    f = Path(root) / DEPLOY
    info = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    info.setdefault("pages_url", PAGES_URL)
    info.setdefault("live_url", "")
    info.setdefault("video_url", "")
    changed = False
    for key, value, flag in (("live_url", live_url, "--live-url"), ("video_url", video_url, "--video-url")):
        if value is None:
            continue
        value = value.strip().rstrip("/")
        if value and not value.startswith(("https://", "http://")):
            raise ValueError(f"{flag} must start with https:// (got {value!r})")
        info[key] = value
        changed = True
    if changed:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    return info


def live_line(info: dict) -> str:
    """The README line under the title."""
    parts = [f"Live demo (no install): {info['pages_url']}"]
    if info.get("live_url"):
        parts.append(f"Live app (reads your own gauge photo): {info['live_url']} (free server; the first visit "
                     f"wakes it in about a minute)")
    parts.append(f"Demo video: {info['video_url']}" if info.get("video_url") else "Demo video: linked on the submission form")
    return " · ".join(parts)
