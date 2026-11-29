import json
import threading
import unittest
import urllib.error
import urllib.request

from spotglow.server import make_server

from helpers import make


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.eng, self.sim, self.clock = make(count=10)
        self.server = make_server(self.eng, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path, body=None, method=None, raw=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path),
                                     data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "text/plain")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def json(self, *a, **kw):
        status, headers, body = self.request(*a, **kw)
        return status, headers, json.loads(body)

    def test_get_state(self):
        status, headers, st = self.json("/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(st["count"], 10)
        self.assertEqual(st["mode"], "rest")
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")

    def test_focus_plain_text_body(self):
        status, _, st = self.json("/api/focus", {"pixels": [3, 5]})
        self.assertEqual(status, 200)
        self.assertEqual(st["mode"], "focus")
        self.assertEqual(st["focus"], [3, 5])

    def test_focus_single_pixel_form(self):
        _, _, st = self.json("/api/focus", {"pixel": 7})
        self.assertEqual(st["focus"], [7])

    def test_focus_with_scene(self):
        _, _, st = self.json("/api/focus", {"pixels": [2], "scene": {"rest": {"color": "#00ff00"}}})
        self.assertEqual(st["focus"], [2])
        self.assertEqual(st["scene"]["rest"]["color"], "#00ff00")

    def test_focus_with_ttl(self):
        status, _, _ = self.json("/api/focus", {"pixels": [2], "ttl": 30})
        self.assertEqual(status, 200)
        self.assertIsNotNone(self.eng.deadline)

    def test_clear_and_off(self):
        self.json("/api/focus", {"pixels": [1]})
        _, _, st = self.json("/api/clear", {})
        self.assertEqual(st["mode"], "rest")
        _, _, st = self.json("/api/off", {})
        self.assertEqual(st["mode"], "off")

    def test_clear_with_no_body(self):
        status, _, st = self.json("/api/clear", raw=b"")
        self.assertEqual(status, 200)

    def test_scene_endpoint(self):
        _, _, st = self.json("/api/scene", {"fade_ms": 100})
        self.assertEqual(st["scene"]["fade_ms"], 100)

    def test_test_pattern(self):
        _, _, st = self.json("/api/test", {"pattern": "rgb"})
        self.assertEqual(st["mode"], "test")
        status, _, err = self.json("/api/test", {"pattern": "disco"})
        self.assertEqual(status, 400)

    def test_bad_pixel_is_400(self):
        for body in ({"pixels": [0]}, {"pixels": [99]}, {}):
            status, headers, err = self.json("/api/focus", body)
            self.assertEqual(status, 400)
            self.assertIsInstance(err["error"], str)
            self.assertTrue(err["error"])
            self.assertEqual(headers["Access-Control-Allow-Origin"], "*")

    def test_non_json_is_400(self):
        status, headers, err = self.json("/api/focus", raw=b"pixel three please")
        self.assertEqual(status, 400)
        self.assertIn("JSON", err["error"])
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")

    def test_json_but_not_object_is_400(self):
        status, _, err = self.json("/api/focus", raw=b"[1, 2]")
        self.assertEqual(status, 400)

    def test_unknown_path_is_404(self):
        self.assertEqual(self.json("/api/nothing")[0], 404)
        self.assertEqual(self.json("/api/nothing", {})[0], 404)

    def test_options_preflight(self):
        status, h, _ = self.request("/api/focus", method="OPTIONS")
        self.assertEqual(status, 204)
        self.assertEqual(h["Access-Control-Allow-Origin"], "*")
        self.assertIn("POST", h["Access-Control-Allow-Methods"])
        self.assertIn("Content-Type", h["Access-Control-Allow-Headers"])
        self.assertEqual(h["Access-Control-Allow-Private-Network"], "true")

    def test_root_is_html(self):
        status, h, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", h["Content-Type"])
        self.assertIn(b"<html", body)

    def test_no_cors_header_when_disabled(self):
        server = make_server(self.eng, "127.0.0.1", 0, cors="")
        t = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        t.start()
        try:
            url = "http://127.0.0.1:%d/api/state" % server.server_address[1]
            with urllib.request.urlopen(url, timeout=5) as r:
                self.assertIsNone(r.headers["Access-Control-Allow-Origin"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
