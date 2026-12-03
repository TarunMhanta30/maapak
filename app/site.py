"""Static copy of the web app for GitHub Pages: the same page, with the data (and the reader's stage images for
every reported task) written into site/. Images of tasks are taken from the repository (../tasks/...), so the
site is served from the repository root (Pages: branch main, folder / (root)); site/index.html also opens
straight from disk."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from factory.deploy import deploy_info

from . import api, review

STATIC = Path(__file__).resolve().parent / "static"


def export(root: Path, out: Path, log=print, live_url: str | None = None) -> Path:
    info = deploy_info(root, live_url)
    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    for f in STATIC.iterdir():
        if f.is_file() and f.name != "index.html":
            shutil.copy2(f, out / "static" / f.name)
    page = (STATIC / "index.html").read_text(encoding="utf-8").replace(
        "<!--STATIC-->", '<script>window.MAAPAK_STATIC=true;window.MAAPAK_BASE="../";'
                         f'window.MAAPAK_LIVE={json.dumps(info["live_url"])};</script>\n'
                         '<script src="data.js"></script>')
    (out / "index.html").write_text(page, encoding="utf-8")
    ov = api.overview(root)
    ov["has_key"] = False
    reads = {}
    for t in ov["tasks"]:
        log(f"  reading {t['task_id']}")
        res = api.read((root / t["image"]).read_bytes(), t["question"])
        folder = out / "img" / "read" / t["task_id"]
        folder.mkdir(parents=True, exist_ok=True)
        stages = []
        for k, s in enumerate(res["stages"]):
            (folder / f"{k}.jpg").write_bytes(s["jpeg"])
            stages.append({"name": s["name"], "caption": s["caption"], "src": f"img/read/{t['task_id']}/{k}.jpg"})
        res["stages"] = stages
        reads[t["task_id"]] = res
    items = review.items(root)
    (out / "img" / "review").mkdir(parents=True, exist_ok=True)
    for it in items:
        for v in it["views"]:
            name = Path(v["file"]).name
            shutil.copy2(root / v["file"], out / "img" / "review" / name)
            v["file"] = f"img/review/{name}"
    data = {"overview": ov, "review": {"items": items, "verdicts": review.load(root / "tasks/final/hand_check.json")},
            "reads": reads}
    (out / "data.js").write_text("window.MAAPAK_DATA = " + json.dumps(data, default=str, ensure_ascii=False) + ";\n",
                                 encoding="utf-8")
    (root / ".nojekyll").touch()
    log(f"static site written to {out} (open {out / 'index.html'}; on GitHub Pages it is /site/)"
        + (f"; it links to the live app at {info['live_url']}" if info["live_url"] else ""))
    return out
