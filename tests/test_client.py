"""The free-tier rules of the OpenRouter client, with a fake network (no key, no request leaves the machine)."""
import pytest

from eval.client import (CallFailed, ModelSkipped, OpenRouter, QuotaExhausted, classify, free_vision_models,
                         token_limits)


class Resp:
    def __init__(self, status, payload, headers=None):
        self.status_code, self._p, self.headers = status, payload, headers or {}

    def json(self):
        return self._p


OK = Resp(200, {"choices": [{"message": {"content": "reasoning...\nANSWER: 4.2"}, "finish_reason": "stop"}],
                "usage": {"cost": 0}})
EMPTY = Resp(200, {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]})
BUSY = Resp(429, {"error": {"code": 429, "message": "Provider returned error",
                            "metadata": {"raw": "rate limited upstream", "provider_name": "X"}}})
DAILY = Resp(429, {"error": {"code": 429, "message": "Rate limit exceeded: free-models-per-day"}})
MINUTE = Resp(429, {"error": {"code": 429, "message": "Rate limit exceeded",
                              "metadata": {"error_type": "rate_limit_exceeded"}}}, {"X-RateLimit-Reset": "5"})


def client(tmp_path, replies, **kw):
    sent = []

    def post(url, headers, json, timeout):
        sent.append(json)
        return replies.pop(0)
    kw.setdefault("limits", {})
    c = OpenRouter(tmp_path / "cache", post=post, sleep=lambda s: None, min_gap=0, log=lambda *a: None, **kw)
    return c, sent


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-real")


def test_classify():
    assert classify(200, OK.json(), {}) == "ok"
    assert classify(429, BUSY.json(), {}) == "busy"
    assert classify(429, DAILY.json(), {}) == "daily"
    assert classify(429, MINUTE.json(), {"X-RateLimit-Reset": "5"}) == "minute"
    assert classify(429, MINUTE.json(), {"X-RateLimit-Limit": "50"}) == "daily"
    assert classify(404, {"error": {"message": "No endpoints found"}}, {}) == "fatal"
    assert classify(502, {}, {}) == "busy" and classify(-1, {}, {}) == "busy"


def test_reply_is_cached_and_never_asked_again(tmp_path):
    c, sent = client(tmp_path, [OK])
    assert "ANSWER: 4.2" in c.call("m/a:free", "q", b"png")["response"]["choices"][0]["message"]["content"]
    assert c.call("m/a:free", "q", b"png")["_cached"] and len(sent) == 1


def test_daily_limit_stops_the_whole_run(tmp_path):
    c, sent = client(tmp_path, [DAILY])
    with pytest.raises(QuotaExhausted):
        c.call("m/a:free", "q", b"png")
    with pytest.raises(QuotaExhausted):        # no second request is spent
        c.call("m/b:free", "q", b"png")
    assert len(sent) == 1


def test_busy_provider_is_retried_twice_then_the_model_is_skipped(tmp_path):
    c, sent = client(tmp_path, [BUSY] * 6)
    for _ in range(2):
        with pytest.raises(CallFailed):
            c.call("m/a:free", "q", b"png")
    assert len(sent) == 6
    with pytest.raises(ModelSkipped):
        c.call("m/a:free", "q2", b"png")
    assert len(sent) == 6


def test_busy_then_ok_and_empty_reply_is_retried(tmp_path):
    c, sent = client(tmp_path, [BUSY, EMPTY, OK])
    assert c.call("m/a:free", "q", b"png")["attempts"] == 3 and len(sent) == 3


def test_per_minute_limit_waits_and_does_not_skip(tmp_path):
    c, sent = client(tmp_path, [MINUTE, OK])
    c.call("m/a:free", "q", b"png")
    assert len(sent) == 2 and not c.skipped


def test_platform_limit_that_never_clears_is_treated_as_daily(tmp_path):
    c, sent = client(tmp_path, [MINUTE, MINUTE, MINUTE, OK])
    with pytest.raises(QuotaExhausted):
        c.call("m/a:free", "q", b"png")
    assert len(sent) == 3


def test_max_calls_protects_the_quota(tmp_path):
    c, sent = client(tmp_path, [OK, OK, OK], max_calls=2)
    c.call("m/a:free", "q1", b"png")
    c.call("m/a:free", "q2", b"png")
    with pytest.raises(QuotaExhausted):
        c.call("m/a:free", "q3", b"png")
    assert len(sent) == 2


def test_max_tokens_lowered_to_the_providers_limit(tmp_path):
    c, sent = client(tmp_path, [OK], limits={"m/a:free": 16384})
    c.call("m/a:free", "q", b"png")
    assert sent[0]["max_tokens"] == 16384 and sent[0]["temperature"] == 0


def test_free_vision_filter():
    models = [{"id": "a/vl:free", "architecture": {"input_modalities": ["text", "image"]},
               "pricing": {"prompt": "0", "completion": "0"}, "context_length": 128000,
               "top_provider": {"max_completion_tokens": 8192}, "supported_parameters": ["reasoning"]},
              {"id": "b/text:free", "architecture": {"input_modalities": ["text"]}, "pricing": {}},
              {"id": "c/paid", "architecture": {"input_modalities": ["image"]},
               "pricing": {"prompt": "0.000001", "completion": "0.000002"}},
              {"id": "openrouter/free", "architecture": {"input_modalities": ["image"]},
               "pricing": {"prompt": "0", "completion": "0"}}]
    assert [m["id"] for m in free_vision_models(models)] == ["a/vl:free"]
    assert token_limits(models[:1]) == {"a/vl:free": 8192}


def test_refused_requests_skip_the_model_after_two(tmp_path):
    bad = Resp(400, {"error": {"code": 400, "message": "image input not supported"}})
    c, sent = client(tmp_path, [bad, bad, OK])
    for q in ("q1", "q2"):
        with pytest.raises(CallFailed):
            c.call("m/a:free", q, b"png")
    with pytest.raises(ModelSkipped):
        c.call("m/a:free", "q3", b"png")
    assert len(sent) == 2


def test_busy_replies_are_tried_again_in_a_later_pass(tmp_path):
    from PIL import Image
    from eval.run import evaluate
    Image.new("RGB", (8, 8)).save(tmp_path / "x.png")
    tasks = [{"task_id": f"t{i}", "question": f"What does PI-{i} read? Answers within ±0.1 bar count as correct.",
              "answer": 4.2, "answer_type": "number", "tolerance_abs": 0.1, "question_type": "read_value",
              "difficulty": 2, "style": "classic", "image": "x.png", "traps": []} for i in range(2)]
    c, sent = client(tmp_path, [BUSY] * 6 + [OK, OK])
    rows = evaluate(tasks, tmp_path, tmp_path / "res", ["m/a:free"], client=c, workers=1, passes=2,
                    pass_pause=0, sleep=lambda s: None, log=lambda *a: None)
    assert [r["status"] for r in rows] == ["ok", "ok"] and [r["correct"] for r in rows] == [1, 1]
    assert c.replies == 2 and len(sent) == 8


def test_per_model_budget_is_used_and_capped(tmp_path):
    c, sent = client(tmp_path, [OK, OK], limits={"m/a:free": 65536, "m/b:free": 16384},
                     max_tokens_for={"m/a:free": 65536, "m/b:free": 99999})
    c.call("m/a:free", "q", b"png")
    c.call("m/b:free", "q", b"png")
    assert [x["max_tokens"] for x in sent] == [65536, 16384]


def test_a_per_model_budget_or_effort_never_reuses_a_reply_made_with_other_settings(tmp_path):
    first, sent = client(tmp_path, [OK])
    first.call("m/a:free", "q", b"png")                       # cached with the base settings
    again, sent2 = client(tmp_path, [OK, OK], max_tokens_for={"m/a:free": 65536})
    again.limits = None                                       # as at the start of a real run
    assert not again.call("m/a:free", "q", b"png")["_cached"] and len(sent2) == 1
    third, sent3 = client(tmp_path, [OK], max_tokens_for={"m/a:free": 65536}, effort_for={"m/a:free": "medium"})
    assert not third.call("m/a:free", "q", b"png")["_cached"] and sent3[0]["reasoning"] == {"effort": "medium"}
