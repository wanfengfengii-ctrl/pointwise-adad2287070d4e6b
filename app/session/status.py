from app.protocol import Problem
from app.session.cutover import apply_verified_ruling, tempo_view


def read_tempo_status(store, lamp, session, request):
    view = tempo_view(store, session, request)
    if view['status'] != 'pending':
        return view

    try:
        ruling = lamp.read_tempo(session, request)
    except Problem as error:
        if error.status != 404 and error.status < 500:
            raise
    else:
        apply_verified_ruling(store, session, request, ruling)
    return tempo_view(store, session, request)
