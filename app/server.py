"""The MAAPAK web app server (standard library only). Run it with `python -m factory app` (see the README)."""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import api, review

STATIC = Path(__file__).resolve().parent / "static"
SERVED = ("tasks/", "results/", "out/", "site/")   # folders whose files the browser may load
MAX_BODY = 30 * 1024 * 1024
REVIEW_CACHE: dict = {}


def _safe(root: Path, rel: str) -> Path | None:
    rel = unquote(rel).lstrip("/")
    if ".." in Path(rel).parts or not rel.startswith(SERVED):
        return None
    p = (root / rel).resolve()
    return p if p.is_file() and str(p).startswith(str(root.resolve())) else None


def _image_bytes(root: Path, body: dict) -> bytes:
    if body.get("image"):
        m = re.match(r"data:image/[\w.+-]+;base64,(.*)", body["image"], re.S)
        if not m:
            raise ValueError("image must be a data URL")
        return base64.b64decode(m.group(1))
    p = _safe(root, body.get("path", ""))
    if not p:
        raise ValueError("unknown image path")
    return p.read_bytes()


def make_handler(root: Path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "MAAPAK"

        def log_message(self, fmt, *args):  # quieter console: one line per API call
            if "/api/" in (args[0] if args else ""):
                super().log_message(fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html"):
                    return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
                if path.startswith("/static/"):
                    f = STATIC / Path(unquote(path[len("/static/"):])).name
                    if f.is_file():
                        ctype = ("font/woff2" if f.suffix == ".woff2" else mimetypes.guess_type(f.name)[0]
                                 or "application/octet-stream")
                        return self._send(200, f.read_bytes(), ctype + ("; charset=utf-8" if "text" in ctype or
                                                                        "javascript" in ctype else ""))
                if path.startswith("/files/"):
                    f = _safe(root, path[len("/files/"):])
                    if f:
                        return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or
                                          "application/octet-stream")
                if path == "/api/health":
                    return self._json({"ok": True})
                if path == "/api/overview":
                    return self._json(api.overview(root))
                if path == "/api/review":
                    if "items" not in REVIEW_CACHE:
                        REVIEW_CACHE["items"] = review.items(root)
                    return self._json({"items": REVIEW_CACHE["items"],
                                       "verdicts": review.load(root / "tasks/final/hand_check.json")})
                self._json({"error": "not found"}, 404)
            except Exception as e:  # noqa: BLE001  (the page shows the message instead of hanging)
                traceback.print_exc()
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def do_POST(self):
            path = urlparse(self.path).path
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._json({"error": "image too large (30 MB at most)"}, 413)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if path == "/api/read":
                    lim = body.get("limit")
                    res = api.read(_image_bytes(root, body), body.get("question", ""),
                                   float(lim) if lim not in (None, "") else None)
                    return self._json(api.to_json(res))
                if path == "/api/build":
                    return self._json(api.build(body.get("template", "read_value"), int(body.get("difficulty", 2)),
                                                int(body.get("seed", 1)), body.get("style") or None, root))
                if path == "/api/ask":
                    return self._json(api.ask(_image_bytes(root, body), body.get("question", ""),
                                              body.get("model") or "nvidia/nemotron-3.5-super-vl:free", root))
                if path == "/api/review":
                    entries = review.save(root / "tasks/final/hand_check.json", body["task_id"], body["verdict"],
                                          body.get("by", ""), body.get("note", ""))
                    return self._json({"verdicts": entries})
                self._json({"error": "not found"}, 404)
            except (ValueError, KeyError) as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)
    return Handler


def serve(root: Path, host: str = "0.0.0.0", port: int = 8090):
    httpd = ThreadingHTTPServer((host, port), make_handler(root))
    print(f"MAAPAK app on http://localhost:{port}  (Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
