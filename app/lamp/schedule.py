import json

from app.lamp.receipts import list_lights
from app.protocol import Problem, canonical_json, document, integer, name
from app.score.tables import ScoreTable, ordered_beat_ids, table_reference


def install_initial_table(store, session, payload):
    table = ScoreTable.from_dict(payload)
    initial = table.to_dict()
    if initial != payload:
        raise Problem(400, 'invalid_initial_reference')
    with store.transaction(write=True) as db:
        existing = store.read_run(db, session, required=False)
        if existing is None:
            db.execute('INSERT INTO lamp_runs (session, clock, initial, active) VALUES (?, ?, ?, ?)',
                       (session, str(table.start), canonical_json(initial),
                        canonical_json(table.initial_schedule())))
        elif existing.initial != initial:
            raise Problem(409, 'lamp_initial_conflict', session)
    return {'session': session, 'initial_ref': initial['ref']}


def read_active_schedule(run):
    return run.active


def _accepted_schedule(run, request, ticks, lights):
    previous = read_active_schedule(run)
    version = previous['version'] + 1
    ref = table_reference({'session': run.session, 'request': request,
                           'version': version, 'previous': previous['ref'], 'ticks': ticks})
    slots = []
    for slot in previous['beats']:
        beat_id = slot['beat_id']
        observed = lights.get(beat_id)
        if observed is None:
            slots.append({**slot, 'tick': ticks[beat_id], 'table_ref': ref})
        else:
            slots.append({**slot, 'tick': observed.scheduled_tick, 'table_ref': observed.table_ref})
    return {**previous, 'ref': ref, 'version': version, 'beats': slots}


def find_tempo_ruling(db, session, request):
    row = db.execute('''SELECT payload FROM tempo_rulings WHERE session = ? AND request = ?''',
                     (session, request)).fetchone()
    return None if row is None else json.loads(row['payload'])


def apply_tempo(store, session, request, raw_ticks):
    request = name(request, 'request')
    with store.transaction(write=True) as db:
        run = store.read_run(db, session)
        ids = ordered_beat_ids(run.initial)
        raw = document(raw_ticks, 'ticks')
        if set(raw) != set(ids):
            raise Problem(400, 'tempo_beat_range')
        ticks = {beat_id: integer(raw[beat_id], beat_id) for beat_id in ids}
        previous = find_tempo_ruling(db, session, request)
        if previous is not None:
            if previous['ticks'] != ticks:
                raise Problem(409, 'tempo_parameters_conflict', request)
            return previous

        observed = list_lights(db, session)
        lights = {light.beat_id: light for light in observed}
        past_due = [beat_id for beat_id in ids if beat_id not in lights and ticks[beat_id] <= run.clock]
        if past_due:
            status = 'rejected'
            table = read_active_schedule(run)
        else:
            status = 'confirmed'
            table = _accepted_schedule(run, request, ticks, lights)
            db.execute('UPDATE lamp_runs SET active = ? WHERE session = ?', (canonical_json(table), session))

        ruling = {'session': session, 'request': request, 'ticks': ticks, 'status': status,
                  'clock': run.clock, 'past_due': past_due, 'table': table,
                  'lights': [light.to_dict() for light in observed]}
        db.execute('INSERT INTO tempo_rulings (session, request, payload) VALUES (?, ?, ?)',
                   (session, request, canonical_json(ruling)))
        return ruling
