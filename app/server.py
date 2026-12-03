"""The MAAPAK web app server (standard library only). Run it with `python -m factory app` (see the README).

Public mode (`app --public`, or `start` on a host that sets PORT, as on Render) serves the static copy of the app
(site/, with the reported results and the readings made when it was written) and reads uploaded photos live.
Building tasks, asking models and saving verdicts are refused there: the free server has 512 MB and a tenth of
a CPU (building a panel needs about 600 MB), no API key is stored on it, and its disk is wiped on every restart."""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import api, review

STATIC = Path(__file__).resolve().parent / "static"
SERVED = ("tasks/", "results/", "out/", "site/")   # folders whose files the browser may load
MAX_BODY = 30 * 1024 * 1024
MAX_BODY_PUBLIC = 13 * 1024 * 1024   # a 9 MB photo, base64-encoded in JSON
REVIEW_CACHE: dict = {}
PUBLIC_NOTE = ("This hosted copy only reads uploaded photos. Building tasks, asking a model and saving hand-check "
               "verdicts work in the local app (README, Run in Docker).")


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


def make_handler(root: Path, public: bool = False):
    slots = threading.BoundedSemaphore(2)   # public mode: one reading running and one waiting, the rest are told
    # to try again (a tenth of a CPU reads a photo in tens of seconds)

    class Handler(BaseHTTPRequestHandler):
        server_version = "MAAPAK"

        def log_message(self, fmt, *args):  # quieter console: one line per API call
            if "/api/" in (args[0] if args else ""):
                super().log_message(fmt, *args)

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store", extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _file(self, f: Path, cache: str = "no-store"):
            ctype = ("font/woff2" if f.suffix == ".woff2" else mimetypes.guess_type(f.name)[0]
                     or "application/octet-stream")
            if ctype.startswith("text/") or "javascript" in ctype:
                ctype += "; charset=utf-8"
            return self._send(200, f.read_bytes(), ctype, cache)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, default=str).encode(), "application/json")

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if public:   # the static copy, served from the repository as GitHub Pages serves it
                    if path in ("/", "/index.html", "/site"):
                        return self._send(302, b"", "text/plain", extra={"Location": "/site/"})
                    if path in ("/site/", "/site/index.html"):
                        page = root / "site" / "index.html"
                        if not page.is_file():
                            return self._json({"error": "site/ is missing: run `maapak site` first"}, 500)
                        html = page.read_text(encoding="utf-8").replace(
                            "window.MAAPAK_STATIC=true;", "window.MAAPAK_STATIC=true;window.MAAPAK_HOSTED=true;", 1)
                        return self._send(200, html.encode(), "text/html; charset=utf-8")
                    if path.startswith(("/site/", "/tasks/", "/results/")):
                        f = _safe(root, path)
                        if f:
                            return self._file(f, "no-store" if f.suffix in (".html", ".js") else "public, max-age=600")
                elif path in ("/", "/index.html"):
                    return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
                if path.startswith("/static/"):
                    f = STATIC / Path(unquote(path[len("/static/"):])).name
                    if f.is_file():
                        return self._file(f)
                if path.startswith("/files/"):
                    f = _safe(root, path[len("/files/"):])
                    if f:
                        return self._file(f)
                if path == "/api/health":
                    return self._json({"ok": True, "public": public})
                if public:   # the static copy has its data in site/data.js; nothing else is computed for visitors
                    return self._json({"error": "not found"}, 404)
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
            cap = MAX_BODY_PUBLIC if public else MAX_BODY
            if n > cap:
                return self._json({"error": f"image too large ({cap // 2 ** 20 * 3 // 4} MB at most)"}, 413)
            if public and path != "/api/read":
                self.rfile.read(n)
                return self._json({"error": PUBLIC_NOTE}, 403)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if path == "/api/read":
                    lim = body.get("limit")
                    if public and not slots.acquire(blocking=False):
                        return self._json({"error": "The free server is reading other photos. Try again in a "
                                                    "minute."}, 503)
                    try:
                        res = api.read(_image_bytes(root, body), body.get("question", ""),
                                       float(lim) if lim not in (None, "") else None)
                    finally:
                        if public:
                            slots.release()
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


def serve(root: Path, host: str = "0.0.0.0", port: int = 8090, public: bool = False):
    if public:
        import cv2
        cv2.setNumThreads(1)   # a tenth of a CPU: threads only add overhead
    httpd = ThreadingHTTPServer((host, port), make_handler(root, public))
    print(f"MAAPAK app on http://localhost:{port}{' (public mode: reads uploaded photos; building, asking models '
          'and saving verdicts are off)' if public else ''}  (Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
