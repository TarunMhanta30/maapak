"""The web app: data for the page, reading, building, the review, and the server routes (on a temporary repo)."""
import json
import threading
import urllib.request
from pathlib import Path

import pytest

from app import api, review
from factory.build import build_task


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    r = tmp_path_factory.mktemp("repo")
    recs = [build_task("read_value", 1, 2, None, r / "tasks/final"), build_task("safety_panel", 3, 2, None,
                                                                                 r / "tasks/final")]
    (r / "tasks/final/tasks.jsonl").write_text("".join(json.dumps(x) + "\n" for x in recs), encoding="utf-8")
    return r


def test_overview_without_results(root):
    o = api.overview(root)
    assert len(o["tasks"]) == 2 and o["final"] is None and o["findings"] == []


def test_read_and_verdict_against_a_limit(root):
    t = api.overview(root)["tasks"][0]
    res = api.read((root / t["image"]).read_bytes(), t["question"], limit=-1e9)
    assert res["status"] == "ANSWERED" and abs(res["answer"] - t["answer"]) <= t["tolerance"]
    assert res["verdict"]["state"] == "UNSAFE" and len(res["stages"]) == 4


def test_build_skips_unfair_seeds(root):
    b = api.build("dual_scale", 2, 77, None, root)
    assert b["ok"] and b["seed"] > 77 and b["skipped"] and all(b["checks"].values())


def test_review_items_and_server(root):
    items = review.items(root)
    assert len(items) == 2 and all(Path(root / v["file"]).exists() for it in items for v in it["views"])
    from http.server import ThreadingHTTPServer
    from app.server import make_handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(root))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        assert b"Can AI read the" in opener.open(base + "/").read()
        assert opener.open(base + "/static/app.js").status == 200
        o = json.loads(opener.open(base + "/api/overview").read())
        assert len(o["tasks"]) == 2
        img = opener.open(base + "/files/" + o["tasks"][0]["image"])
        assert img.headers["Content-Type"] == "image/png"
        with pytest.raises(urllib.error.HTTPError):
            opener.open(base + "/files/../../etc/passwd")
        req = urllib.request.Request(base + "/api/review", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"task_id": items[0]["task_id"], "verdict": "matches",
                                                      "by": "Test"}).encode())
        assert json.loads(opener.open(req).read())["verdicts"][0]["verdict"] == "matches"
    finally:
        httpd.shutdown()
