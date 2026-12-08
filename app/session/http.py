import argparse
from functools import partial

from app.archive.closing import close_session
from app.archive.history import get_book
from app.protocol import JsonBytes, JsonHandler, Problem, http_server, name, request_json, route_path
from app.review.reconcile import reconcile_session
from app.score.catalog import ScoreCatalog
from app.score.preview import preview_score
from app.session.cutover import submit_tempo_change
from app.session.opening import open_session
from app.session.status import read_tempo_status
from app.session.store import SessionStore


class LampClient:
    def __init__(self, url):
        self.url = url

    def install(self, session, table):
        return request_json(self.url, 'PUT', route_path('lamps', session, 'initial'),
                            {'table': table})

    def submit_tempo(self, session, request, ticks):
        return request_json(self.url, 'POST', route_path('lamps', session, 'tempo'),
                            {'request': request, 'ticks': ticks})

    def read_tempo(self, session, request):
        return request_json(self.url, 'GET', route_path('lamps', session, 'tempo', request))

    def read_run(self, session):
        return request_json(self.url, 'GET', route_path('lamps', session, 'run'))


class SessionRequestHandler(JsonHandler):
    def __init__(self, *args, store, catalog, lamp, **kwargs):
        self.store, self.catalog, self.lamp = store, catalog, lamp
        super().__init__(*args, **kwargs)

    def route(self, method, parts, body):
        if method == 'POST' and parts == ('scores', 'preview'):
            preview = preview_score(self.catalog, body.get('segments'), body.get('start'))
            return {'table': preview.to_dict()}
        if method == 'POST' and parts == ('sessions',):
            return open_session(self.store, self.catalog, self.lamp, body.get('session'), body.get('table'))

        match method, parts:
            case 'POST', ('sessions', session, 'tempo'):
                return submit_tempo_change(self.store, self.lamp, session,
                                           body.get('request'), body.get('ticks'))
            case 'GET', ('sessions', session, 'tempo', request):
                return read_tempo_status(self.store, self.lamp, session, request)
            case 'GET', ('sessions', session, 'review'):
                return reconcile_session(self.store, self.lamp, session).to_dict()
            case 'POST', ('sessions', session, 'close'):
                return close_session(self.store, self.lamp, session, name(body.get('seal'), 'seal'))
            case 'GET', ('books', book_id):
                return JsonBytes(get_book(self.store, book_id).payload.encode())
        raise Problem(404, 'route_not_found')


def run_session_http(database, lamp_url, host='127.0.0.1', port=8760):
    store = SessionStore(database)
    store.initialize()
    catalog = ScoreCatalog(store)
    catalog.initialize()
    handler = partial(SessionRequestHandler, store=store, catalog=catalog, lamp=LampClient(lamp_url))
    return http_server(host, port, handler)


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal desk HTTP service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--lamp', default='http://127.0.0.1:8761')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', default=8760, type=int)
    args = parser.parse_args()
    with run_session_http(args.db, args.lamp, args.host, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
