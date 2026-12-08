import unittest
from contextlib import ExitStack
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

from app.lamp.http import run_lamp_http
from app.protocol import JsonHandler, Problem, http_server, request_json, route_path, running_http
from app.session.http import run_session_http


SCORE = [
    {'name': 'warmup', 'gap': 4, 'beats': ['1', '2']},
    {'name': 'turn', 'gap': 22, 'beats': ['3']},
    {'name': 'finish', 'gap': 10, 'beats': ['4']},
]


def candidate(third, fourth):
    return {'1': 4, '2': 8, '3': third, '4': fourth}


class Link:
    target = None
    before_tempo = None
    after_tempo = None
    drop_change = False
    drop_advance = False
    block_lookup = False
    fail_submit = False
    drop_install = False

    def take(self, key):
        value = getattr(self, key)
        setattr(self, key, None)
        return value


class LinkHandler(JsonHandler):
    def __init__(self, *args, link, **kwargs):
        self.link = link
        super().__init__(*args, **kwargs)

    def route(self, method, parts, body):
        is_tempo_submit = method == 'POST' and len(parts) == 3 and parts[2] == 'tempo'
        if method == 'GET' and len(parts) == 4 and parts[2] == 'tempo' and self.link.block_lookup:
            raise Problem(503, 'link_unavailable')
        if is_tempo_submit:
            if self.link.take('fail_submit'):
                raise Problem(503, 'link_unavailable')
            before = self.link.take('before_tempo')
            if before:
                before()

        result = request_json(self.link.target, method, route_path(*parts), None if method == 'GET' else body)
        if is_tempo_submit:
            after = self.link.take('after_tempo')
            if after:
                after()
            if self.link.take('drop_change'):
                raise ConnectionAbortedError('tempo response dropped after lamp commit')
        if method == 'POST' and parts[-1] == 'advance' and self.link.take('drop_advance'):
            raise ConnectionAbortedError('advance response dropped after lamp commit')
        if method == 'PUT' and parts[-1] == 'initial' and self.link.take('drop_install'):
            raise ConnectionAbortedError('install response dropped after lamp commit')
        return result


class Harness:
    def __init__(self, directory):
        self.root = Path(directory)
        self.desk_db = self.root / 'desk.sqlite3'
        self.lamp_db = self.root / 'lamp.sqlite3'
        self.link = Link()
        self.resources = ExitStack()
        self.services = ExitStack()

    def start(self):
        self.proxy = self.resources.enter_context(running_http(http_server(
            '127.0.0.1', 0, partial(LinkHandler, link=self.link))))
        self.reopen()

    def stop(self):
        try:
            self.services.close()
        finally:
            self.resources.close()

    def reopen(self):
        self.services.close()
        self.lamp = self.services.enter_context(running_http(run_lamp_http(self.lamp_db, port=0)))
        self.link.target = self.lamp
        self.desk = self.services.enter_context(running_http(run_session_http(self.desk_db, self.proxy, port=0)))

    def preview(self, segments=None, start=0):
        return request_json(self.desk, 'POST', '/scores/preview',
                            {'segments': SCORE if segments is None else segments, 'start': start})['table']

    def open(self, session='S', table=None):
        if table is None:
            table = self.preview()
        return request_json(self.desk, 'POST', '/sessions', {'session': session, 'table': table})

    def advance(self, target, session='S', *, via_link=False):
        return request_json(self.proxy if via_link else self.lamp, 'POST',
                            route_path('lamps', session, 'advance'), {'target': target})

    def run(self, session='S'):
        return request_json(self.lamp, 'GET', route_path('lamps', session, 'run'))

    def delivery(self, beat, tick, table_ref, session='S', delivery_id='duplicate-wire'):
        return request_json(self.lamp, 'POST', route_path('lamps', session, 'deliveries'),
                            {'beat_id': beat, 'tick': tick, 'table_ref': table_ref,
                             'delivery_id': delivery_id})

    def change(self, ticks, request='R', session='S'):
        return request_json(self.desk, 'POST', route_path('sessions', session, 'tempo'),
                            {'request': request, 'ticks': ticks})

    def status(self, request='R', session='S'):
        return request_json(self.desk, 'GET', route_path('sessions', session, 'tempo', request))

    def review(self, session='S'):
        return request_json(self.desk, 'GET', route_path('sessions', session, 'review'))

    def close(self, seal='B', session='S'):
        return request_json(self.desk, 'POST', route_path('sessions', session, 'close'), {'seal': seal})

    def book(self, seal='B'):
        return request_json(self.desk, 'GET', route_path('books', seal))

    def book_bytes(self, seal='B'):
        with build_opener(ProxyHandler({})).open(self.desk + route_path('books', seal), timeout=5) as reply:
            return reply.read()


class RehearsalTest(unittest.TestCase):
    def setUp(self):
        self.h = Harness(self.enterContext(TemporaryDirectory(prefix='rehearsal-test-')))
        self.addCleanup(self.h.stop)
        self.h.start()

    def assert_problem(self, status, code, operation, *args, **kwargs):
        with self.assertRaises(Problem) as raised:
            operation(*args, **kwargs)
        self.assertEqual((raised.exception.status, raised.exception.code), (status, code))
        return raised.exception
