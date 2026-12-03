"""OpenRouter chat-completions client, built for the free tier.

Free models (IDs ending in :free) allow 20 requests a minute, and 50 a day on an account that has never bought
credits; a failed attempt can count toward the daily limit too. So this client:

  - caches every complete reply under (model, prompt, image SHA-256, settings): a re-run sends only what is missing;
  - counts only complete replies toward --max-calls: in our pilot, 16 requests were sent and the key's daily
    count went up by 10, the number of complete replies (a provider's 429 did not count);
  - starts requests at least 3.2 s apart (under 20 a minute);
  - stops the whole run as soon as the daily limit is reached (QuotaExhausted) instead of retrying into it;
  - retries a busy provider (an upstream 429, a 5xx, a timeout, an empty reply) at most twice;
  - after two calls in a row to one model have failed, skips that model for the rest of the run;
  - lowers max_tokens to what the model's provider can return (from the public model list).

The key is read from the OPENROUTER_API_KEY environment variable only. It is never logged or written to a file.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import threading
import time
from pathlib import Path

import requests

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"
KEY_URL = "https://openrouter.ai/api/v1/key"
# free vision models (image input, $0) tried in the pilot; the reported run uses the two that answered every task
FREE_MODELS = ("nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-26b-a4b-it:free", "google/gemma-4-31b-it:free")
DEFAULT_MODELS = FREE_MODELS[:2]
SETTINGS = {"temperature": 0, "max_tokens": 32000, "reasoning": {"effort": "high"}}
MIN_GAP_S = 3.2          # 20 requests a minute at most
BUSY_TRIES = 3           # attempts per call when the provider is busy
SKIP_AFTER = 2           # failed calls in a row before a model is skipped for the rest of the run
PROMPT_MARGIN = 6000     # tokens kept free for the prompt and the image when max_tokens is lowered


class CallFailed(Exception):
    pass


class QuotaExhausted(CallFailed):
    pass


class ModelSkipped(CallFailed):
    pass


def cache_key(model: str, prompt: str, image_sha: str | None, settings: dict) -> str:
    blob = json.dumps({"model": model, "prompt": prompt, "image": image_sha, "settings": settings},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def _api_key() -> str:
    return os.environ.get("OPENROUTER_API_KEY", "").strip()


def list_models(timeout: float = 30.0) -> list[dict]:
    """OpenRouter's public model list (no key needed, costs no request from the free quota)."""
    r = requests.get(MODELS_URL, timeout=timeout)
    r.raise_for_status()
    return r.json().get("data", [])


def _is_free(m: dict) -> bool:
    pr = m.get("pricing") or {}
    zero = all(str(pr.get(k, "1")).strip() in ("0", "0.0", "0.00") for k in ("prompt", "completion"))
    return m.get("id", "").endswith(":free") or zero


def free_vision_models(models: list[dict]) -> list[dict]:
    """Free models that take an image, routers left out (a router picks a different model each time)."""
    out = []
    for m in models:
        mods = (m.get("architecture") or {}).get("input_modalities") or []
        if not _is_free(m) or "image" not in mods or m.get("id", "").startswith("openrouter/"):
            continue
        out.append({"id": m["id"], "name": m.get("name", ""), "context": m.get("context_length"),
                    "max_output": (m.get("top_provider") or {}).get("max_completion_tokens"),
                    "reasoning": "reasoning" in (m.get("supported_parameters") or [])})
    return sorted(out, key=lambda x: x["id"])


def token_limits(models: list[dict]) -> dict:
    """{model id: the largest max_tokens its provider accepts}, from the public model list."""
    out = {}
    for m in models:
        cap = (m.get("top_provider") or {}).get("max_completion_tokens")
        ctx = m.get("context_length")
        lims = [v for v in (cap, (ctx - PROMPT_MARGIN) if ctx else None) if v]
        if lims:
            out[m["id"]] = int(min(lims))
    return out


def key_status(timeout: float = 30.0) -> dict:
    """The key's free-model allowance for today: {'used', 'limit', 'remaining'} (no model request is spent)."""
    key = _api_key()
    if not key:
        raise CallFailed("OPENROUTER_API_KEY is not set (pass it with docker run -e OPENROUTER_API_KEY)")
    r = requests.get(KEY_URL, headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
    if r.status_code != 200:
        raise CallFailed(f"HTTP {r.status_code} from {KEY_URL}: {r.text[:200]}")
    d = r.json().get("data", {})
    free = d.get("free_model_daily_requests") or {}
    return {"used": free.get("used"), "limit": free.get("limit"), "remaining": free.get("remaining"),
            "is_free_tier": d.get("is_free_tier"), "label": d.get("label")}


def _seconds_until_reset(headers) -> float | None:
    v = (headers or {}).get("X-RateLimit-Reset") or (headers or {}).get("x-ratelimit-reset")
    try:
        t = float(v)
    except (TypeError, ValueError):
        return None
    if t > 1e12:   # milliseconds since the epoch
        t /= 1000.0
    return t - time.time() if t > 1e9 else t


def classify(status: int, payload: dict, headers) -> str:
    """ok | daily (free daily limit reached) | minute (per-minute limit) | busy (retry later) | fatal (do not retry)."""
    err = payload.get("error") if isinstance(payload, dict) else None
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if status == 200 and choices and not err and not (choices[0] or {}).get("error"):
        return "ok"
    text = json.dumps(err or {}).lower()
    if status == 429:
        meta = (err or {}).get("metadata") or {}
        if meta.get("provider_name") or meta.get("provider_code") or "raw" in meta \
                or "provider returned error" in text:
            return "busy"   # the model's provider is rate limiting everyone: not our daily allowance
        if "per-day" in text or "per day" in text or "per_day" in text:
            return "daily"
        if "per-min" in text or "per min" in text or "per_min" in text:
            return "minute"
        limit = str((headers or {}).get("X-RateLimit-Limit") or (headers or {}).get("x-ratelimit-limit") or "")
        if limit in ("50", "1000"):     # the daily caps (the per-minute cap is 20)
            return "daily"
        wait = _seconds_until_reset(headers)
        return "daily" if (wait is not None and wait > 120) else "minute"
    if status in (400, 401, 402, 403, 404, 413, 422):
        return "fatal"
    return "busy"           # 5xx, timeouts, errors reported inside a 200


def _gap_waiter(min_gap: float):
    lock, last = threading.Lock(), [0.0]

    def wait():
        with lock:
            pause = last[0] + min_gap - time.monotonic()
            if pause > 0:
                time.sleep(pause)
            last[0] = time.monotonic()
    return wait


class OpenRouter:
    def __init__(self, cache_dir: Path, settings: dict | None = None, timeout: float = 1800.0,
                 max_tries: int = BUSY_TRIES, skip_after: int = SKIP_AFTER, min_gap: float = MIN_GAP_S,
                 max_calls: int | None = None, log=print, sleep=time.sleep, post=None, limits: dict | None = None,
                 max_tokens_for: dict | None = None, effort_for: dict | None = None):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.settings = dict(settings or SETTINGS)
        self.timeout = timeout
        self.max_tries = max_tries
        self.skip_after = skip_after
        self.max_calls = max_calls
        self.log = log
        self.sleep = sleep
        self.post = post or requests.post
        self.limits = limits            # None: fetched from the public model list before the first real call
        self.max_tokens_for = dict(max_tokens_for or {})   # per-model budgets (still capped by the provider)
        self.effort_for = dict(effort_for or {})           # per-model reasoning effort
        self.attempts: list[dict] = []                      # settings that left replies cut off
        self.retry_log: list[dict] = []
        self.wait_turn = _gap_waiter(min_gap)
        self.lock = threading.Lock()
        self.sent = 0                    # requests actually sent in this run (each one may count toward the quota)
        self.cached = 0
        self.replies = 0                 # complete new replies in this run (what the free daily limit counts)
        self.fail_streak: dict[str, int] = {}
        self.skipped: dict[str, str] = {}   # busy for now: cleared before the next pass
        self.gone: dict[str, str] = {}      # refused or not found: not tried again in this run
        self.stop_reason = ""

    def new_pass(self):
        """Give busy models another chance (a later pass, after a pause)."""
        with self.lock:
            self.skipped.clear()
            self.fail_streak.clear()

    # ---- settings per model ----------------------------------------------------------------------------------
    def _ensure_limits(self):
        if self.limits is None:
            try:
                self.limits = token_limits(list_models())
            except (requests.RequestException, ValueError, KeyError) as e:
                self.log(f"    (could not read the public model list: {type(e).__name__}; max_tokens left as set)")
                self.limits = {}

    def requested(self, model: str) -> dict:
        """The settings asked for this model, before the provider's cap."""
        s = dict(self.settings)
        if model in self.max_tokens_for:
            s["max_tokens"] = int(self.max_tokens_for[model])
        if model in self.effort_for:
            s["reasoning"] = {"effort": self.effort_for[model]}
        return s

    def settings_for(self, model: str) -> dict:
        s = self.requested(model)
        cap = (self.limits or {}).get(model)
        if cap and s.get("max_tokens", 0) > cap:
            s["max_tokens"] = cap
        return s

    def _path(self, model, prompt, img_sha, settings) -> Path:
        return self.cache / f"{cache_key(model, prompt, img_sha, settings)}.json"

    def cached_reply(self, model: str, prompt: str, png: bytes | None) -> dict | None:
        img_sha = hashlib.sha256(png).hexdigest() if png else None
        # only replies made with this model's own settings count: a per-model budget or effort is a different run
        for s in ([self.settings_for(model)] if self.limits is not None else []) + [self.requested(model)]:
            p = self._path(model, prompt, img_sha, s)
            if p.exists():
                out = json.loads(p.read_text(encoding="utf-8"))
                out["_cached"] = True
                return out
        return None

    # ---- one call -------------------------------------------------------------------------------------------
    def call(self, model: str, prompt: str, png: bytes | None) -> dict:
        hit = self.cached_reply(model, prompt, png)
        if hit:
            with self.lock:
                self.cached += 1
            return hit
        if self.stop_reason:
            raise QuotaExhausted(self.stop_reason)
        if model in self.gone:
            raise ModelSkipped(self.gone[model])
        if model in self.skipped:
            raise ModelSkipped(self.skipped[model])
        key = _api_key()
        if not key:
            raise CallFailed("OPENROUTER_API_KEY is not set (pass it with docker run -e OPENROUTER_API_KEY)")
        if self.limits is None:
            self._ensure_limits()
            hit = self.cached_reply(model, prompt, png)
            if hit:
                with self.lock:
                    self.cached += 1
                return hit
        settings = self.settings_for(model)
        img_sha = hashlib.sha256(png).hexdigest() if png else None
        content = [{"type": "text", "text": prompt}]
        if png:
            content.append({"type": "image_url",
                            "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}})
        body = {"model": model, "messages": [{"role": "user", "content": content}], **settings,
                "usage": {"include": True}}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                   "HTTP-Referer": "https://github.com/TarunMhanta30/maapak", "X-Title": "MAAPAK gauge benchmark"}
        busy, minute_waits, last = 0, 0, ""
        while True:
            with self.lock:
                if self.stop_reason:
                    raise QuotaExhausted(self.stop_reason)
                if self.max_calls is not None and self.replies >= self.max_calls:
                    self.stop_reason = f"this run's limit of {self.max_calls} new replies was reached"
                    raise QuotaExhausted(self.stop_reason)
                self.sent += 1
            self.wait_turn()
            t0 = time.time()
            try:
                r = self.post(ENDPOINT, headers=headers, json=body, timeout=self.timeout)
                status, hdrs = r.status_code, r.headers
                try:
                    payload = r.json()
                except ValueError:
                    payload = {}
            except requests.RequestException as e:
                status, hdrs, payload = -1, {}, {"error": {"message": f"{type(e).__name__}: {e}"}}
            kind = classify(status, payload, hdrs)
            if kind == "ok":
                text, finish, _ = reply_text({"response": payload})
                if text.strip() or finish == "length":
                    out = {"request": {**{k: v for k, v in body.items() if k != "messages"}, "prompt": prompt,
                                       "image_sha256": img_sha},
                           "response": payload, "latency_s": round(time.time() - t0, 2), "attempts": busy + 1}
                    self._path(model, prompt, img_sha, settings).write_text(json.dumps(out, indent=1),
                                                                             encoding="utf-8")
                    with self.lock:
                        self.fail_streak[model] = 0
                        self.replies += 1
                    out["_cached"] = False
                    return out
                kind, payload = "busy", {"error": {"message": "empty reply (no text and not cut off)"}}
            if kind == "minute" and minute_waits >= 2:
                kind = "daily"   # a platform limit that does not clear within two minutes is the daily one
            err = payload.get("error") if isinstance(payload, dict) else None
            last = f"HTTP {status}: {json.dumps(err)[:240] if err else ''}"
            self.retry_log.append({"model": model, "kind": kind, "status": status, "error": last[:300],
                                   "time_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())})
            if kind == "daily":
                with self.lock:
                    self.stop_reason = ("the free daily limit is used up (it resets at 00:00 UTC = 05:30 IST); "
                                        "run the same command again then: finished replies are cached")
                raise QuotaExhausted(self.stop_reason)
            if kind == "fatal":
                with self.lock:
                    if status == 404:
                        self.gone[model] = f"{model} is not available on OpenRouter now ({last[:120]})"
                    self.fail_streak[model] = self.fail_streak.get(model, 0) + 1
                    if self.fail_streak[model] >= self.skip_after and model not in self.gone:
                        self.gone[model] = f"{model} refused {self.fail_streak[model]} requests in a row ({last[:120]})"
                        self.log(f"    DROPPING {model} for this run: {last[:100]}")
                raise CallFailed(last)
            if kind == "minute":
                minute_waits += 1
                wait = _seconds_until_reset(hdrs)
                wait = 61.0 if wait is None else min(65.0, max(2.0, wait + 1.0))
                self.log(f"    per-minute limit reached; waiting {wait:.0f}s")
                self.sleep(wait)
                continue
            busy += 1
            if busy >= self.max_tries:
                break
            ra = (hdrs or {}).get("Retry-After")
            try:
                wait = float(ra)
            except (TypeError, ValueError):
                wait = 20.0 * busy
            wait = min(90.0, max(wait, 20.0 * busy)) * (0.85 + 0.3 * random.random())
            self.log(f"    {model}: provider busy ({last[:70]}); retry {busy} in {wait:.0f}s")
            self.sleep(wait)
        self._failed(model)
        raise CallFailed(last)

    def _failed(self, model: str):
        with self.lock:
            self.fail_streak[model] = self.fail_streak.get(model, 0) + 1
            if self.fail_streak[model] >= self.skip_after and model not in self.skipped:
                self.skipped[model] = (f"{model}: its free provider was busy for {self.fail_streak[model]} calls in "
                                       f"a row")
                self.log(f"    pausing {model}: busy for {self.fail_streak[model]} calls in a row (tried again in "
                         f"the next pass)")


def reply_text(resp: dict) -> tuple[str, str, dict]:
    """(content, finish_reason, usage) from an OpenRouter response."""
    ch = (resp["response"].get("choices") or [{}])[0] or {}
    msg = ch.get("message", {}) or {}
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content, ch.get("finish_reason") or "", resp["response"].get("usage", {}) or {}
