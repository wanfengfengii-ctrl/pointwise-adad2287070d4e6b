from app.archive.receipts import find_seal_receipt
from app.protocol import Problem, name
from app.score.tables import ordered_beat_ids
from app.session.requests import get_request, normalize_ticks, record_request, save_ruling


def tempo_view(store, session, request):
    with store.transaction() as db:
        current = store.read_session(db, session)
        change = get_request(db, session, request)
        return {'session': session, 'request': request, 'status': change.status,
                'confirmed': current.require_confirmed(), 'ruling': change.ruling}


def apply_verified_ruling(store, session, request, ruling):
    if not isinstance(ruling, dict):
        return
    table = ruling.get('table')
    if (ruling.get('session') != session or ruling.get('request') != request
            or ruling.get('status') not in ('confirmed', 'rejected')
            or not isinstance(table, dict) or type(table.get('version')) is not int):
        return
    with store.transaction(write=True) as db:
        original = get_request(db, session, request)
        if original.ruling is not None or ruling.get('ticks') != original.ticks:
            return
        save_ruling(db, original, ruling)
        if ruling['status'] == 'confirmed':
            store.confirm_table(db, session, table)


def submit_tempo_change(store, lamp, session, request, raw_ticks):
    request = name(request, 'request')
    with store.transaction(write=True) as db:
        current = store.read_session(db, session)
        current.require_confirmed()
        existing = get_request(db, session, request, required=False)
        ticks = normalize_ticks(raw_ticks, ordered_beat_ids(current.initial))
        if existing is None and find_seal_receipt(db, session) is not None:
            raise Problem(409, 'session_sealed', session)
        change = record_request(db, session, request, ticks)

    if change.ruling is None:
        try:
            ruling = lamp.submit_tempo(session, request, ticks)
        except Problem as error:
            if error.status < 500:
                raise
        else:
            apply_verified_ruling(store, session, request, ruling)
    return tempo_view(store, session, request)
