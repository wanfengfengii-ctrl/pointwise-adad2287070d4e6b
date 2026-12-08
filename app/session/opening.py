from app.protocol import Problem, name
from app.score.tables import ScoreTable
from app.score.tempo import build_timed_beats


def open_session(store, catalog, lamp, session, payload):
    session = name(session, 'session')
    table = ScoreTable.from_dict(payload)
    initial = table.to_dict()
    reference_matches = initial['ref'] == payload['ref']
    with store.transaction(write=True) as db:
        current = store.read_session(db, session, required=False)
        if current is not None:
            if current.initial != initial or not reference_matches:
                raise Problem(409, 'initial_parameters_conflict', session)
            if current.confirmed is not None:
                return {'session': session, 'initial': current.initial}
        else:
            revision = catalog.read_revision(table.revision, db)
            if (not reference_matches or revision is None
                    or build_timed_beats(revision.segments, table.start) != table.beats):
                raise Problem(400, 'initial_not_from_preview')
            store.save_initial(db, session, initial)

    installed = lamp.install(session, initial)
    if installed != {'session': session, 'initial_ref': initial['ref']}:
        raise Problem(503, 'opening_unverified', session)
    with store.transaction(write=True) as db:
        store.confirm_table(db, session, table.initial_schedule())
    return {'session': session, 'initial': initial}
