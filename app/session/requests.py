import json
from dataclasses import dataclass

from app.protocol import Problem, canonical_json, document, integer


@dataclass(frozen=True)
class TempoRequest:
    session: str
    request: str
    ticks: dict[str, int]
    ruling: dict | None

    @property
    def status(self):
        return 'pending' if self.ruling is None else self.ruling['status']


def normalize_ticks(raw_ticks, beat_ids):
    raw = document(raw_ticks, 'ticks')
    if set(raw) != set(beat_ids):
        raise Problem(400, 'tempo_beat_range', {
            'missing': sorted(set(beat_ids) - set(raw)),
            'extra': sorted(set(raw) - set(beat_ids)),
        })
    return {beat_id: integer(raw[beat_id], beat_id) for beat_id in beat_ids}


def record_request(db, session, request, ticks):
    existing = get_request(db, session, request, required=False)
    if existing is not None:
        if existing.ticks != ticks:
            raise Problem(409, 'tempo_parameters_conflict', request)
        return existing
    db.execute('INSERT INTO tempo_requests (session, request, ticks) VALUES (?, ?, ?)',
               (session, request, canonical_json(ticks)))
    return TempoRequest(session, request, ticks, None)


def get_request(db, session, request, *, required=True):
    row = db.execute('''SELECT ticks, ruling FROM tempo_requests
                       WHERE session = ? AND request = ?''', (session, request)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'tempo_not_found', request)
        return None
    ruling = None if row['ruling'] is None else json.loads(row['ruling'])
    return TempoRequest(session, request, json.loads(row['ticks']), ruling)


def save_ruling(db, request, ruling):
    db.execute('''UPDATE tempo_requests SET ruling = ?
                  WHERE session = ? AND request = ? AND ruling IS NULL''',
               (canonical_json(ruling), request.session, request.request))


def list_pending_requests(db, session):
    return tuple(row['request'] for row in db.execute('''
        SELECT request FROM tempo_requests
        WHERE session = ? AND ruling IS NULL ORDER BY request
    ''', (session,)))
