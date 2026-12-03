"""Static copy of the web app for GitHub Pages: the same page, with the data (and the reader's stage images for
every reported task) written into site/. Images of tasks are taken from the repository (../tasks/...), so the
site is served from the repository root (Pages: branch main, folder / (root)); site/index.html also opens
straight from disk."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from factory.deploy import deploy_info

from . import api, review

STATIC = Path(__file__).resolve().parent / "static"


KEEP = {"factory"}   # written by `maapak catalogue` (slow to rebuild), kept when the rest is rewritten


def clear(out: Path) -> None:
    """Empty the site folder except what `maapak catalogue` wrote."""
    if not out.exists():
        return
    for child in out.iterdir():
        if child.name in KEEP:
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()


def _v(f: Path) -> str:
    """A content hash for a file's address, so a browser never pairs a new page with an old cached script."""
    return hashlib.sha1(f.read_bytes()).hexdigest()[:10] if f.is_file() else "0"


def page_html(info: dict, factory: bool, out: Path | None = None) -> str:
    v = (lambda name: _v(out / name)) if out else (lambda name: "0")
    scripts = ('<script>window.MAAPAK_STATIC=true;window.MAAPAK_BASE="../";'
               f'window.MAAPAK_LIVE={json.dumps(info["live_url"])};</script>\n'
               f'<script src="data.js?v={v("data.js")}"></script>')
    if factory:
        scripts += f'\n<script src="factory/catalogue.js?v={v("factory/catalogue.js")}"></script>'
    page = (STATIC / "index.html").read_text(encoding="utf-8").replace("<!--STATIC-->", scripts)
    return (page.replace('href="static/app.css"', f'href="static/app.css?v={v("static/app.css")}"')
                .replace('src="static/app.js"', f'src="static/app.js?v={v("static/app.js")}"'))


def export(root: Path, out: Path, log=print, live_url: str | None = None) -> Path:
    info = deploy_info(root, live_url)
    clear(out)
    (out / "static").mkdir(parents=True, exist_ok=True)
    for f in STATIC.iterdir():
        if f.is_file() and f.name != "index.html":
            shutil.copy2(f, out / "static" / f.name)
    factory = (out / "factory" / "catalogue.js").is_file()
    if not factory:
        log("  no site/factory yet: the factory tab shows the reported tasks only (run `maapak catalogue` first)")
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
    (out / "index.html").write_text(page_html(info, factory, out), encoding="utf-8")   # last: it names the others
    (root / ".nojekyll").touch()
    log(f"static site written to {out} (open {out / 'index.html'}; on GitHub Pages it is /site/)"
        + (f"; it links to the live app at {info['live_url']}" if info["live_url"] else ""))
    return out
