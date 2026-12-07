"""A tiny local web page for unsaid, using only the standard library.

    unsaid serve            # then open http://127.0.0.1:8765
    unsaid serve --claude   # also let the page ask Claude for feedback

GET  /            the page
GET  /api/config  {"claude": bool, "model": str|null}
POST /api/analyze {"message", "setting", "shared", "context"} -> rule-based report
POST /api/clarify {..., "answers"} -> {"clarified", "before", "after"}
POST /api/claude  {..., "background", "spoken"} -> Claude's read (only with --claude)
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files

from .api import Api, ApiError  # noqa: F401  (re-exported)

MAX_BODY = 64 * 1024
STATIC = {"/index.html": "text/html; charset=utf-8", "/logo.svg": "image/svg+xml",
          "/favicon.svg": "image/svg+xml"}


def handle_api(path: str, data: dict) -> dict:
    """Rule-based endpoints only (kept for backwards compatibility)."""
    return Api().handle(path, data)


def make_handler(api: Api) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "unsaid"

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            path = "/index.html" if self.path == "/" else self.path
            if path in STATIC:
                body = files("unsaid").joinpath("web" + path).read_bytes()
                self._send(200, body, STATIC[path])
            elif self.path == "/api/config":
                self._json(200, api.config())
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            # Only accept JSON from this page: a form on another site can't set this header.
            if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                self._json(415, {"error": "send JSON"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self._json(413, {"error": "message too long"})
                return
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
                self._json(200, api.handle(self.path, data))
            except ApiError as e:
                self._json(e.status, {"error": str(e)})
            except (ValueError, TypeError) as e:
                self._json(400, {"error": str(e)})

        def log_message(self, fmt: str, *args) -> None:  # keep the terminal quiet
            pass

    return Handler


Handler = make_handler(Api())


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False,
          claude: bool = False) -> None:
    httpd = ThreadingHTTPServer((host, port), make_handler(Api(claude=claude)))
    url = f"http://{host}:{port}"
    print(f"unsaid is running at {url}  (Ctrl+C to stop)")
    if claude:
        print("Claude feedback is on: each request from the page is billed to your Claude API account.")
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        httpd.server_close()
