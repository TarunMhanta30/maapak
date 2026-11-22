"""OpenRouter chat-completions client with a disk cache and retries.

Every call is cached under a key made of (model, prompt, image SHA-256, settings), so re-running an
evaluation costs nothing and returns the same stored reply. Transient failures (429, 5xx, timeouts,
connection errors, upstream errors reported inside a 200) are retried with exponential backoff.
The key is read from the OPENROUTER_API_KEY environment variable only.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import time
from pathlib import Path

import requests

ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODELS = ("anthropic/claude-haiku-5.5", "openai/gpt-6-luna")
SETTINGS = {"temperature": 0, "max_tokens": 64000, "reasoning": {"effort": "high"}}
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class CallFailed(Exception):
    pass


def cache_key(model: str, prompt: str, image_sha: str | None, settings: dict) -> str:
    blob = json.dumps({"model": model, "prompt": prompt, "image": image_sha, "settings": settings},
                      sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


class OpenRouter:
    def __init__(self, cache_dir: Path, settings: dict | None = None, timeout: float = 600.0, max_tries: int = 8,
                 log=print):
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.settings = dict(settings or SETTINGS)
        self.timeout = timeout
        self.max_tries = max_tries
        self.log = log
        self.retry_log: list[dict] = []

    def call(self, model: str, prompt: str, png: bytes | None) -> dict:
        img_sha = hashlib.sha256(png).hexdigest() if png else None
        key = cache_key(model, prompt, img_sha, self.settings)
        path = self.cache / f"{key}.json"
        if path.exists():
            out = json.loads(path.read_text(encoding="utf-8"))
            out["_cached"] = True
            return out
        key_env = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not key_env:
            raise CallFailed("OPENROUTER_API_KEY is not set (pass it with docker run -e OPENROUTER_API_KEY)")
        content = [{"type": "text", "text": prompt}]
        if png:
            b64 = base64.b64encode(png).decode()
            content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}})
        body = {"model": model, "messages": [{"role": "user", "content": content}], **self.settings,
                "usage": {"include": True}}
        headers = {"Authorization": f"Bearer {key_env}", "Content-Type": "application/json",
                   "HTTP-Referer": "https://github.com/TarunMhanta30/jaal", "X-Title": "JAAL task factory"}
        last = ""
        for attempt in range(1, self.max_tries + 1):
            t0 = time.time()
            try:
                r = requests.post(ENDPOINT, headers=headers, json=body, timeout=self.timeout)
                status = r.status_code
                payload = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            except (requests.Timeout, requests.ConnectionError, ValueError) as e:
                status, payload, last = -1, {}, f"{type(e).__name__}: {e}"
            if status == 200 and payload.get("choices") and not payload.get("error"):
                out = {"request": {**{k: v for k, v in body.items() if k != "messages"}, "prompt": prompt,
                                   "image_sha256": img_sha},
                       "response": payload, "latency_s": round(time.time() - t0, 2), "attempts": attempt}
                path.write_text(json.dumps(out, indent=1), encoding="utf-8")
                out["_cached"] = False
                return out
            err = payload.get("error") if isinstance(payload, dict) else None
            last = last or f"HTTP {status}: {json.dumps(err)[:300] if err else ''}"
            retryable = status in RETRY_STATUS or status == -1 or (status == 200 and err)
            self.retry_log.append({"model": model, "attempt": attempt, "status": status, "error": last[:300]})
            if not retryable or attempt == self.max_tries:
                raise CallFailed(last)
            wait = min(60.0, 2.0 ** attempt) * (0.75 + 0.5 * random.random())
            self.log(f"    retry {attempt} for {model} after {last[:80]} (sleep {wait:.0f}s)")
            time.sleep(wait)
            last = ""
        raise CallFailed(last)


def reply_text(resp: dict) -> tuple[str, str, dict]:
    """(content, finish_reason, usage) from an OpenRouter response."""
    ch = resp["response"]["choices"][0]
    msg = ch.get("message", {}) or {}
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content, ch.get("finish_reason") or "", resp["response"].get("usage", {}) or {}
