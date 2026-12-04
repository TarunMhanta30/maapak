"""Step 6: the effort fallback chain, the public mode of the server (as on Render), the image's default command,
and the published addresses in the README and the static copy. No request leaves the machine."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from factory import cli
from factory.build import build_task
from factory.deploy import deploy_info, live_line


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    r = tmp_path_factory.mktemp("repo")
    rec = build_task("read_value", 1, 2, None, r / "tasks/final")
    (r / "tasks/final/tasks.jsonl").write_text(json.dumps(rec) + "\n", encoding="utf-8")
    return r


class _Resp:
    def __init__(self, finish):
        self.status_code, self.headers = 200, {}
        self._p = {"choices": [{"message": {"content": "thinking..." + ("" if finish == "length" else "\nANSWER: 4")},
                                "finish_reason": finish}], "usage": {"cost": 0}}

    def json(self):
        return self._p


def test_effort_chain_lowers_the_effort_until_no_reply_is_cut_off(repo, tmp_path, monkeypatch):
    import eval.client as ec
    sent = []

    def post(url, headers, json, timeout):
        effort = (json.get("reasoning") or {}).get("effort")
        sent.append(effort)
        return _Resp("stop" if effort == "none" else "length")

    class Fake(ec.OpenRouter):
        def __init__(self, *a, **kw):
            super().__init__(*a, **{**kw, "post": post, "limits": {}, "sleep": lambda s: None, "min_gap": 0})
    monkeypatch.setattr(ec, "OpenRouter", Fake)
    monkeypatch.setattr(cli, "_quota_line", lambda: "quota: test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")
    out = tmp_path / "results"
    code = cli.main(["eval", "--tasks", str(repo / "tasks/final"), "--out", str(out), "--models", "m/a:free",
                     "--cache", str(tmp_path / "cache"), "--fallback-effort", "low,none", "--no-reader",
                     "--passes", "1"])
    assert code == 0 and sent == ["high", "low", "none"]
    cfg = json.loads((out / "run_config.json").read_text(encoding="utf-8"))
    assert cfg["reasoning_by_model"] == {"m/a:free": {"effort": "none"}}
    assert [(x["effort"], x["next_effort"], x["cut_off"]) for x in cfg["cut_off_attempts"]] == [
        ("high", "low", 1), ("low", "none", 1)]
    rows = (out / "responses.csv").read_text(encoding="utf-8")
    assert "length" not in rows


def _serve(root, public):
    from http.server import ThreadingHTTPServer
    from app.server import make_handler
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(root, public=public))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def test_public_mode_serves_the_static_copy_and_reads_uploads_only(repo):
    site = repo / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text('<script>window.MAAPAK_STATIC=true;window.MAAPAK_BASE="../";</script>MAAPAK',
                                     encoding="utf-8")
    (site / "data.js").write_text("window.MAAPAK_DATA = {};", encoding="utf-8")
    httpd, base = _serve(repo, public=True)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    raw = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    post = lambda path, body: op.open(urllib.request.Request(base + path, method="POST", data=json.dumps(body).encode(),
                                                            headers={"Content-Type": "application/json"}))
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            raw.open(base + "/")
        assert e.value.code == 302 and e.value.headers["Location"] == "/site/"
        page = op.open(base + "/site/").read().decode()
        assert "window.MAAPAK_HOSTED=true;" in page
        assert json.loads(op.open(base + "/api/health").read()) == {"ok": True, "public": True}
        assert op.open(base + "/site/data.js").status == 200
        for path in ("/api/overview", "/api/review"):   # computed only in the local app
            with pytest.raises(urllib.error.HTTPError) as e:
                op.open(base + path)
            assert e.value.code == 404
        task = json.loads((repo / "tasks/final/tasks.jsonl").read_text(encoding="utf-8"))
        image = op.open(base + "/tasks/final/" + task["image"])
        assert image.headers["Content-Type"] == "image/png"
        for bad in ("/site/../README.md", "/tasks/../../etc/passwd"):
            with pytest.raises(urllib.error.HTTPError):
                op.open(base + bad)
        for path, body in (("/api/build", {"template": "read_value"}), ("/api/ask", {"image": ""}),
                           ("/api/review", {"task_id": "x", "verdict": "matches"})):
            with pytest.raises(urllib.error.HTTPError) as e:
                post(path, body)
            assert e.value.code == 403 and "local app" in json.loads(e.value.read())["error"]
        import base64
        data = "data:image/png;base64," + base64.b64encode((repo / "tasks/final" / task["image"]).read_bytes()).decode()
        res = json.loads(post("/api/read", {"image": data, "question": task["question"]}).read())
        assert res["status"] == "ANSWERED" and abs(res["answer"] - task["answer"]) <= task["tolerance_abs"]
        big = op.open(urllib.request.Request(base + "/api/read", method="POST", data=b"{}",
                                             headers={"Content-Type": "application/json",
                                                      "Content-Length": str(14 * 2 ** 20)}))
        assert False, big
    except urllib.error.HTTPError as e:
        assert e.code == 413
    finally:
        httpd.shutdown()


def test_local_mode_is_unchanged(repo):
    httpd, base = _serve(repo, public=False)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        assert b"Can AI read the" in op.open(base + "/").read()
        assert json.loads(op.open(base + "/api/health").read()) == {"ok": True, "public": False}
    finally:
        httpd.shutdown()


def test_start_serves_only_when_a_host_sets_the_port(monkeypatch, capsys):
    import app.server
    calls = []
    monkeypatch.setattr(app.server, "serve", lambda root, **kw: calls.append(kw))
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("MAAPAK_PUBLIC", raising=False)
    assert cli.main(["start"]) == 0 and not calls and "Nothing to start" in capsys.readouterr().out
    monkeypatch.setenv("PORT", "10000")
    assert cli.main(["start"]) == 0 and calls[-1] == {"port": 10000, "public": True}
    monkeypatch.delenv("PORT")
    monkeypatch.setenv("MAAPAK_PUBLIC", "1")
    assert cli.main(["start"]) == 0 and calls[-1] == {"port": 10000, "public": True}
    assert cli.main(["app", "--port", "8091"]) == 0 and calls[-1] == {"port": 8091, "public": True}
    monkeypatch.delenv("MAAPAK_PUBLIC")
    assert cli.main(["app"]) == 0 and calls[-1] == {"port": 8090, "public": False}


def test_live_address_is_saved_and_written_into_the_readme(tmp_path):
    assert deploy_info(tmp_path)["live_url"] == "" and not (tmp_path / "configs/deploy.json").exists()
    with pytest.raises(ValueError):
        deploy_info(tmp_path, "maapak.onrender.com")
    info = deploy_info(tmp_path, " https://maapak.onrender.com/ ")
    assert info["live_url"] == "https://maapak.onrender.com" and deploy_info(tmp_path) == info
    line = live_line(info)
    assert "https://tarunmhanta30.github.io/maapak/" in line and "https://maapak.onrender.com" in line
    from factory.readme import update
    (tmp_path / "README.md").write_text("# T\n\nLive page (no install): old · Demo video: x\n\n## At a glance\n\nx\n",
                                       encoding="utf-8")
    assert "Live links" in update(tmp_path, log=lambda *a: None)
    assert line in (tmp_path / "README.md").read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        deploy_info(tmp_path, video_url="youtu.be/abc")
    info = deploy_info(tmp_path, video_url="https://youtu.be/abc123")
    assert info["live_url"] == "https://maapak.onrender.com" and "Demo video: https://youtu.be/abc123" in live_line(info)
    update(tmp_path, log=lambda *a: None)
    assert "Demo video: https://youtu.be/abc123" in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_reproduce_and_fresh_use_the_reported_per_model_settings(tmp_path, monkeypatch, capsys):
    import argparse
    (tmp_path / "results/final").mkdir(parents=True)
    (tmp_path / "results/final/run_config.json").write_text(json.dumps({
        "max_tokens_by_model": {"v/nano:free": 65536, "v/other:free": 9000},
        "reasoning_by_model": {"v/nano:free": {"effort": "low"}}}), encoding="utf-8")
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    a = argparse.Namespace(max_tokens_for="", effort_for="")
    cli._reported_settings(a, ["v/super:free", "v/nano:free"])
    assert a.max_tokens_for == "v/nano:free=65536" and a.effort_for == "v/nano:free=low"
    assert "as in the reported run" in capsys.readouterr().out
    b = argparse.Namespace(max_tokens_for="", effort_for="v/nano:free=high")   # given on the command line: kept
    cli._reported_settings(b, ["v/nano:free"])
    assert b.max_tokens_for == "" and b.effort_for == "v/nano:free=high"
    assert cli._pairs(a.max_tokens_for, int) == {"v/nano:free": 65536}


def test_catalogue_keeps_display_copies_and_the_site_keeps_the_catalogue(tmp_path):
    from app.catalogue import build_catalogue
    from app.site import clear, page_html
    cat = build_catalogue(tmp_path, [1], workers=1, log=lambda *a: None, templates=["read_value"], levels=[1])
    assert len(cat["tasks"]) == 1 and list(cat["index"]) == ["read_value|1|1"]
    t = next(iter(cat["tasks"].values()))
    assert t["image"].endswith(".webp") and (tmp_path / "site" / t["image"]).is_file()
    assert t["reader"]["agrees"] and all(t["checks"].values()) and t["level"] == 1
    assert not (tmp_path / "out/catalogue").exists()   # the full builds are not kept
    js = (tmp_path / "site/factory/catalogue.js").read_text(encoding="utf-8")
    assert js.startswith("window.MAAPAK_FACTORY = ") and json.loads(js[js.index("=") + 1:].rstrip().rstrip(";"))
    (tmp_path / "site/data.js").write_text("x", encoding="utf-8")
    (tmp_path / "site/static").mkdir()
    clear(tmp_path / "site")
    assert sorted(p.name for p in (tmp_path / "site").iterdir()) == ["factory"]
    html = page_html({"live_url": ""}, factory=True)
    assert '<script src="factory/catalogue.js?v=0"></script>' in html and "window.MAAPAK_STATIC=true" in html
    assert "factory/catalogue.js" not in page_html({"live_url": ""}, factory=False)
