"""Two independent lamps and a controllable HTTP link for each endpoint."""
import json
import unittest
from contextlib import ExitStack, contextmanager
from functools import partial
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit

from app.lamp.http import run_lamp_http
from app.protocol import canonical_json, http_server, route_path, running_http
from app.session.http import run_session_http


def exchange(base, method, path, data=None):
    endpoint = urlsplit(base)
    client = HTTPConnection(endpoint.hostname, endpoint.port, timeout=5)
    try:
        client.request(method, path, body=data, headers={"Content-Type": "application/json"})
        with client.getresponse() as reply:
            return reply.status, reply.read()
    finally:
        client.close()


def call(base, method, path, body=None):
    data = None if body is None else canonical_json(body).encode()
    status, raw = exchange(base, method, path, data)
    return status, json.loads(raw)


class Wire:
    def __init__(self, select=None):
        self.select = select
        self.target = None
        self.offline = False
        self.before = None
        self.drop_reply = None

    def forward(self, method, path, data):
        if self.before is not None:
            self.before(method, path, data)
        if not self.offline:
            try:
                target = self.target if self.select is None else self.select(path)
                return exchange(target, method, path, data)
            except (OSError, HTTPException):
                pass
        return 503, b"{\"error\":\"link_unavailable\"}"


class WireHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, wire, **kwargs):
        self.wire = wire
        super().__init__(*args, **kwargs)

    def relay(self):
        size = int(self.headers.get("Content-Length", "0"))
        data = self.rfile.read(size) if size else None
        status, raw = self.wire.forward(self.command, self.path, data)
        drop = self.wire.drop_reply
        if drop is not None and drop(self.command, self.path, status, raw):
            self.close_connection = True
            return
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_GET = do_POST = do_PUT = relay

    def log_message(self, format, *args):
        pass


class DualLamps:
    def __init__(self, directory, network):
        self.root = Path(directory)
        self.services = ExitStack()
        self.lead_wire = Wire()
        self.follow_wire = Wire()
        self.desk_wire = Wire()

        def listen(wire):
            handler = partial(WireHandler, wire=wire)
            return network.enter_context(running_http(http_server("127.0.0.1", 0, handler)))

        self.lead_url = listen(self.lead_wire)
        self.follow_url = listen(self.follow_wire)
        self.desk_url = listen(self.desk_wire)
        self.lamp_url = listen(Wire(self._select))

    def _select(self, path):
        parts = urlsplit(path).path.split("/")
        if len(parts) >= 3 and parts[1] == "lamps" and unquote(parts[2]) == "follow":
            return self.follow_url
        return self.lead_url

    def reopen(self):
        self.services.close()
        self.lead = self.services.enter_context(running_http(run_lamp_http(self.root / "lead.sqlite3", port=0)))
        self.follow = self.services.enter_context(running_http(run_lamp_http(self.root / "follow.sqlite3", port=0)))
        self.lead_wire.target = self.lead
        self.follow_wire.target = self.follow
        self.desk = self.services.enter_context(running_http(run_session_http(
            self.root / "desk.sqlite3", self.lamp_url, port=0)))
        self.desk_wire.target = self.desk


@contextmanager
def dual_lamps(directory):
    with ExitStack() as network:
        rig = DualLamps(directory, network)
        with rig.services:
            rig.reopen()
            yield rig


def seed(rig):
    scores = {"lead": [("a", 20)], "follow": [("ordinary", 10), ("b", 14)]}
    tables = {}
    for session, beats in scores.items():
        score = {"start": 0, "segments": [
            {"name": beat, "gap": gap, "beats": [beat]} for beat, gap in beats]}
        status, preview = call(rig.desk, "POST", "/scores/preview", score)
        if status != 200:
            raise AssertionError((status, preview))
        table = preview["table"]
        result = call(rig.desk, "POST", "/sessions", {"session": session, "table": table})
        if result != (200, {"session": session, "initial": table}):
            raise AssertionError(result)
        tables[session] = table
    return tables


def lamp_call(base, session, operation, body=None):
    return call(base, "GET" if body is None else "POST", route_path("lamps", session, operation), body)


class RelayTopologyTest(unittest.TestCase):
    def test_independent_lamps_and_wire_loss(self):
        with TemporaryDirectory(prefix="rehearsal-dual-") as directory, dual_lamps(directory) as rig:
            tables = seed(rig)
            self.assertEqual([slot["tick"] for slot in tables["lead"]["beats"]], [20])
            self.assertEqual([slot["tick"] for slot in tables["follow"]["beats"]], [10, 24])
            self.assertEqual(lamp_call(rig.lead, "follow", "run")[0], 404)
            self.assertEqual(lamp_call(rig.follow, "lead", "run")[0], 404)
            rig.follow_wire.drop_reply = lambda method, path, status, raw: (
                method == "POST" and path == "/lamps/follow/advance" and status == 200)
            with self.assertRaises(RemoteDisconnected):
                lamp_call(rig.follow_url, "follow", "advance", {"target": 19})
            rig.follow_wire.drop_reply = None
            rig.follow_wire.offline = True
            self.assertEqual(lamp_call(rig.follow_url, "follow", "run")[0], 503)
            self.assertEqual(lamp_call(rig.follow, "follow", "advance", {"target": 22}),
                             (200, {"session": "follow", "clock": 22, "lights": []}))
            rig.follow_wire.offline = False
            rig.reopen()
            status, lead = lamp_call(rig.lead_url, "lead", "run")
            self.assertEqual((status, lead["clock"], lead["lights"]), (200, 0, []))
            status, follow = lamp_call(rig.follow_url, "follow", "run")
            self.assertEqual((status, follow["clock"]), (200, 22))
            self.assertEqual([(r["beat_id"], r["actual_tick"]) for r in follow["lights"]], [("ordinary", 10)])


if __name__ == "__main__":
    unittest.main()
