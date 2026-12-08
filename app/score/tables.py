import hashlib
from dataclasses import asdict, dataclass

from app.protocol import Problem, canonical_json, document, integer, name


def table_reference(content):
    digest = hashlib.sha256(canonical_json(content).encode()).hexdigest()
    return 'table-' + digest


@dataclass(frozen=True)
class TimedBeat:
    beat_id: str
    segment: str
    tick: int


@dataclass(frozen=True)
class ScoreTable:
    revision: str
    start: int
    beats: tuple[TimedBeat, ...]

    def to_dict(self):
        result = {'revision': self.revision, 'start': self.start,
                  'beats': [asdict(beat) for beat in self.beats]}
        return {'ref': table_reference(result), **result}

    def initial_schedule(self):
        initial = self.to_dict()
        ref = initial['ref']
        return {**initial, 'version': 0,
                'beats': [{**beat, 'table_ref': ref} for beat in initial['beats']]}

    @classmethod
    def from_dict(cls, raw_table):
        raw = document(raw_table, 'table')
        revision = name(raw.get('revision'), 'table.revision')
        start = integer(raw.get('start'), 'table.start')
        name(raw.get('ref'), 'table.ref')
        raw_beats = raw.get('beats')
        if not isinstance(raw_beats, list) or not raw_beats:
            raise Problem(400, 'empty_or_invalid_table')

        beats = []
        seen = set()
        last_tick = start
        for value in raw_beats:
            row = document(value, 'table.beat')
            beat_id = name(row.get('beat_id'), 'beat_id')
            segment = name(row.get('segment'), 'segment')
            tick = integer(row.get('tick'), 'tick')
            if beat_id in seen:
                raise Problem(400, 'duplicate_beat', beat_id)
            if tick <= last_tick:
                raise Problem(400, 'initial_ticks_not_increasing', beat_id)
            seen.add(beat_id)
            beats.append(TimedBeat(beat_id, segment, tick))
            last_tick = tick
        return cls(revision, start, tuple(beats))


def ordered_beat_ids(table):
    return tuple(beat['beat_id'] for beat in table['beats'])
