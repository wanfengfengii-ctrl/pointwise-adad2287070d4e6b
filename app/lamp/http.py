import argparse
from functools import partial

from app.lamp.clock import advance_clock
from app.lamp.dispatch import dispatch_delivery
from app.lamp.receipts import list_lights
from app.lamp.schedule import apply_tempo, find_tempo_ruling, install_initial_table, read_active_schedule
from app.lamp.store import LampStore
from app.protocol import JsonHandler, Problem, http_server, integer, name


class LampRequestHandler(JsonHandler):
    def __init__(self, *args, store, **kwargs):
        self.store = store
        super().__init__(*args, **kwargs)

    def _run(self, session):
        with self.store.transaction() as db:
            run = self.store.read_run(db, session)
            return {'session': session, 'clock': run.clock, 'initial_ref': run.initial['ref'],
                    'active': read_active_schedule(run),
                    'lights': [light.to_dict() for light in list_lights(db, session)]}

    def _delivery(self, session, body):
        delivery = {'beat_id': name(body.get('beat_id'), 'beat_id'),
                    'tick': integer(body.get('tick'), 'tick'),
                    'table_ref': name(body.get('table_ref'), 'table_ref')}
        if 'delivery_id' in body:
            name(body['delivery_id'], 'delivery_id')
        with self.store.transaction(write=True) as db:
            run = self.store.read_run(db, session)
            eligible = next((slot for slot in read_active_schedule(run)['beats']
                             if slot['beat_id'] == delivery['beat_id']), None)
            return dispatch_delivery(db, session, eligible, delivery,
                                     after=run.clock - 1, through=run.clock).to_dict()

    def route(self, method, parts, body):
        match method, parts:
            case 'PUT', ('lamps', session, 'initial'):
                return install_initial_table(self.store, name(session, 'session'), body.get('table'))
            case 'GET', ('lamps', session, 'run'):
                return self._run(session)
            case 'POST', ('lamps', session, 'advance'):
                return advance_clock(self.store, session, body.get('target'))
            case 'POST', ('lamps', session, 'deliveries'):
                return self._delivery(session, body)
            case 'POST', ('lamps', session, 'tempo'):
                return apply_tempo(self.store, session, body.get('request'), body.get('ticks'))
            case 'GET', ('lamps', session, 'tempo', request):
                with self.store.transaction() as db:
                    self.store.read_run(db, session)
                    ruling = find_tempo_ruling(db, session, request)
                if ruling is None:
                    raise Problem(404, 'tempo_not_found', request)
                return ruling
        raise Problem(404, 'route_not_found')


def run_lamp_http(database, host='127.0.0.1', port=8761):
    store = LampStore(database)
    store.initialize()
    return http_server(host, port, partial(LampRequestHandler, store=store))


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal lamp HTTP service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', default=8761, type=int)
    args = parser.parse_args()
    with run_lamp_http(args.db, args.host, args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
