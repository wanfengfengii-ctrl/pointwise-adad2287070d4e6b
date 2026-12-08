from dataclasses import dataclass

from app.protocol import Problem, document, integer, name


@dataclass(frozen=True)
class Beat:
    beat_id: str


@dataclass(frozen=True)
class ScoreSegment:
    name: str
    gap: int
    beats: tuple[Beat, ...]

    def to_dict(self):
        return {'name': self.name, 'gap': self.gap,
                'beats': [beat.beat_id for beat in self.beats]}


def normalize_segments(raw_segments):
    if not isinstance(raw_segments, list) or not raw_segments:
        raise Problem(400, 'empty_or_invalid_score')

    segments = []
    seen = set()
    for raw_segment in raw_segments:
        segment = document(raw_segment, 'segment')
        label = name(segment.get('name'), 'segment.name')
        gap = integer(segment.get('gap'), 'segment.gap')
        if gap <= 0:
            raise Problem(400, 'nonpositive_gap', label)
        beat_ids = segment.get('beats')
        if not isinstance(beat_ids, list) or not beat_ids:
            raise Problem(400, 'empty_or_invalid_segment', label)

        beats = []
        for value in beat_ids:
            beat_id = name(value, 'beat_id')
            if beat_id in seen:
                raise Problem(400, 'duplicate_beat', beat_id)
            seen.add(beat_id)
            beats.append(Beat(beat_id))
        segments.append(ScoreSegment(label, gap, tuple(beats)))
    return tuple(segments)
