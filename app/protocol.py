import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


class Problem(Exception):
    def __init__(self, status, code, detail=None):
        super().__init__(f'{status} {code}')
        self.status = status
        self.code = code
        self.detail = detail

    def payload(self):
        value = {'error': self.code}
        if self.detail is not None:
            value['detail'] = self.detail
        return value


def document(value, field='body'):
    if not isinstance(value, dict):
        raise Problem(400, 'expected_object', field)
    return value


def name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'expected_name', field)
    return value


def integer(value, field):
    if type(value) is not int:
        raise Problem(400, 'expected_integer', field)
    return value


def canonical_json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def route_path(*parts):
    return '/' + '/'.join(quote(part, safe='') for part in parts)


@dataclass(frozen=True)
class JsonBytes:
    data: bytes


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle_json('GET')

    def do_POST(self):
        self._handle_json('POST')

    def do_PUT(self):
        self._handle_json('PUT')

    def _body(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0:
                raise ValueError('missing body')
            return document(json.loads(self.rfile.read(size)))
        except (ValueError, UnicodeError) as error:
            raise Problem(400, 'invalid_json') from error

    def _handle_json(self, method):
        try:
            parts = tuple(unquote(part) for part in urlsplit(self.path).path[1:].split('/'))
            try:
                body = {} if method == 'GET' else self._body()
                value = self.route(method, parts, body)
                status = 200
            except Problem as problem:
                value, status = problem.payload(), problem.status
            raw = value.data if isinstance(value, JsonBytes) else canonical_json(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def log_message(self, format, *args):
        pass


def request_json(base, method, path, body=None):
    data = None if body is None else canonical_json(body).encode()
    request = Request(base.rstrip('/') + path, data=data, method=method,
                      headers={'Content-Type': 'application/json'})
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=5) as reply:
            return json.load(reply)
    except HTTPError as error:
        try:
            with error:
                payload = json.load(error)
        except (OSError, HTTPException, ValueError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        raise Problem(error.code, payload.get('error', 'http_error'), payload.get('detail')) from error
    except (OSError, HTTPException, ValueError) as error:
        raise Problem(503, 'link_unavailable') from error


def http_server(host, port, handler):
    return ThreadingHTTPServer((host, port), handler)


@contextmanager
def running_http(server):
    worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
    worker.start()
    try:
        host, port = server.server_address
        yield f'http://{host}:{port}'
    finally:
        server.shutdown()
        server.server_close()
        worker.join()
