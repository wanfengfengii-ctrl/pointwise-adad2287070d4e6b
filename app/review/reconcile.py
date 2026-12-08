from dataclasses import asdict, dataclass

from app.protocol import Problem
from app.review.segments import SegmentSummary, summarize_segments
from app.review.timing import BeatTiming, compute_timing
from app.session.requests import list_pending_requests


@dataclass(frozen=True)
class Reconciliation:
    session: str
    confirmed_ref: str
    confirmed_version: int
    pending_requests: tuple[str, ...]
    lamp_clock: int
    beats: tuple[BeatTiming, ...]
    lights: tuple[dict, ...]
    segments: tuple[SegmentSummary, ...]

    @property
    def basis(self):
        return self.confirmed_ref, self.confirmed_version, self.pending_requests

    def to_dict(self):
        return asdict(self)


def reconciliation_basis(table, pending):
    return table['ref'], table['version'], pending


def _confirmation(store, session):
    with store.transaction() as db:
        table = store.read_session(db, session).require_confirmed()
        pending = list_pending_requests(db, session)
    return table, pending


def reconcile_session(store, lamp, session):
    while True:
        table, pending = _confirmation(store, session)
        observation = lamp.read_run(session)
        if observation.get('session') != session:
            raise Problem(503, 'lamp_snapshot_unverified', session)
        current, current_pending = _confirmation(store, session)
        if reconciliation_basis(table, pending) == reconciliation_basis(current, current_pending):
            break

    lights = tuple(observation['lights'])
    by_beat = {light['beat_id']: light for light in lights}
    timings = tuple(compute_timing(slot, by_beat.get(slot['beat_id'])) for slot in table['beats'])
    return Reconciliation(session, table['ref'], table['version'], pending, observation['clock'],
                          timings, lights, summarize_segments(timings))
