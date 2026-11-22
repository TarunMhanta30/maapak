"""Evaluation harness: answer extraction, scoring, the OpenRouter client (against a local fake server),
retries, caching and the results format."""
import csv
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from eval import client as C
from eval.prompt import build_prompt, extract, score
from eval.run import COLUMNS, evaluate
from factory.build import load_tasks

ROOT = Path(__file__).resolve().parent.parent
FINAL = ROOT / "tasks" / "final"


def test_extract_and_score():
    assert extract("I traced it.\nANSWER: 37", "integer") == "37"
    assert extract("**ANSWER:** port 12.", "integer") == "12"
    assert extract("answer: srv-db-02", "label") == "srv-db-02"
    assert extract("The answer is 9", "integer") == "9"
    assert extract("no idea", "integer") == ""
    assert score("37", 37, "integer") == 1 and score("36", 37, "integer") == 0
    assert score("SRV-DB-02", "srv-db-02", "label") == 1
    assert score("", 5, "integer") == 0


def test_prompt_never_contains_the_answer():
    for t in load_tasks(FINAL):
        p = build_prompt(t)
        assert t["question"] in p and "ANSWER:" in p
        assert f"ANSWER: {t['answer']}" not in p


class _Fake(BaseHTTPRequestHandler):
    calls = 0
    reply = "Followed it through two crossings.\nANSWER: 13"

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n))
        assert body["temperature"] == 0 and body["reasoning"] == {"effort": "high"}
        assert body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
        type(self).calls += 1
        if type(self).calls == 1:                       # first call: rate limited, must be retried
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": {"message": "rate limited"}}')
            return
        out = {"choices": [{"message": {"content": type(self).reply}, "finish_reason": "stop"}],
               "usage": {"cost": 0.0012, "completion_tokens": 321}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture()
def fake_server(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _Fake)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    monkeypatch.setattr(C, "ENDPOINT", f"http://127.0.0.1:{srv.server_port}/v1/chat/completions")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
    monkeypatch.delenv("https_proxy", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    _Fake.calls = 0
    yield srv
    srv.shutdown()


def test_openrouter_client_retries_caches_and_writes_results(tmp_path, fake_server):
    task = next(t for t in load_tasks(FINAL) if t["task_id"] == "rack-trace_port-d3-field-s01000")
    out = tmp_path / "results"
    rows = evaluate([task], FINAL, out, ["test/model-a"], cache_dir=tmp_path / "cache", workers=1)
    assert _Fake.calls == 2                                  # one 429, one success
    assert rows[0]["parsed"] == "13" and rows[0]["correct"] == 1 and rows[0]["finish_reason"] == "stop"
    with (out / "responses.csv").open() as f:
        r = list(csv.DictReader(f))
    assert tuple(r[0].keys()) == COLUMNS and r[0]["status"] == "ok" and r[0]["error"] == ""
    cfg = json.loads((out / "run_config.json").read_text())
    assert cfg["temperature"] == 0 and cfg["max_tokens"] == 64000 and "prompt_template" in cfg
    assert (out / "raw" / "test__model-a" / f"{task['task_id']}.json").exists()
    assert json.loads((out / "retries.json").read_text())[0]["status"] == 429
    evaluate([task], FINAL, tmp_path / "again", ["test/model-a"], cache_dir=tmp_path / "cache", workers=1)
    assert _Fake.calls == 2                                  # served from the cache, no new call


def test_mock_models_never_write_into_final(tmp_path):
    tasks = load_tasks(FINAL)[:1]
    with pytest.raises(SystemExit):
        evaluate(tasks, FINAL, tmp_path / "results" / "final", ["mock/oracle"])
