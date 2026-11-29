"""The HTTP API, and a small test page at /.

Every request body is JSON. The Content-Type does not matter, so a web page
can post plain text and avoid a CORS preflight.

  GET  /api/state                     what the lights are doing now
  POST /api/focus  {"pixels": [3]}    brighten these, dim the rest
                   optional: "ttl": seconds, "scene": {...}
  POST /api/clear                     back to the resting glow
  POST /api/off                       everything dark
  POST /api/scene  {...}              change colours, levels, fade time
  POST /api/test   {"pattern": "sweep" | "rgb"}
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .engine import SceneError

MAX_BODY = 65536


def make_server(engine, host, port, cors="*"):
    page = Path(__file__).with_name("preview.html").read_bytes()
    commands = [0]     # POSTs carried out since the service started

    class Handler(BaseHTTPRequestHandler):
        server_version = "spotglow/" + __version__
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):   # the journal does not need every poll
            pass

        def _send(self, status, body, content_type="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if cors:
                self.send_header("Access-Control-Allow-Origin", cors)
            self.end_headers()
            self.wfile.write(body)

        def _state(self):
            state = engine.state()
            state["commands"] = commands[0]   # lets you see whether a caller is getting through
            return state

        def do_OPTIONS(self):
            self.send_response(204)
            if cors:
                self.send_header("Access-Control-Allow-Origin", cors)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, page, "text/html; charset=utf-8")
            elif path == "/api/state":
                self._send(200, self._state())
            else:
                self._send(404, {"error": "no such address"})

        def _body(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise SceneError("bad Content-Length") from None
            if length > MAX_BODY:
                self.close_connection = True     # the unread body would confuse the next request
                raise SceneError("request too large")
            raw = self.rfile.read(length) if length > 0 else b""
            if not raw.strip():
                return {}
            try:
                body = json.loads(raw)
            except ValueError:
                raise SceneError("the request body is not JSON") from None
            if not isinstance(body, dict):
                raise SceneError("the request body must be a JSON object")
            return body

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            try:
                body = self._body()
                if path == "/api/scene":
                    engine.set_scene(body)
                elif path in ("/api/focus", "/api/clear", "/api/off"):
                    if "scene" in body:
                        engine.set_scene(body["scene"])
                    if path == "/api/focus":
                        pixels = body.get("pixels", [body["pixel"]] if "pixel" in body else None)
                        if pixels is None:
                            raise SceneError('say which: {"pixels": [3]}')
                        engine.focus(pixels, body.get("ttl"))
                    elif path == "/api/clear":
                        engine.clear()
                    else:
                        engine.off()
                elif path == "/api/test":
                    engine.test(body.get("pattern", "sweep"))
                else:
                    self._send(404, {"error": "no such address"})
                    return
            except SceneError as e:
                self._send(400, {"error": str(e)})
                return
            commands[0] += 1
            self._send(200, self._state())

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server
