from app.protocol import integer
from app.score.beats import normalize_segments
from app.score.tables import ScoreTable
from app.score.tempo import build_timed_beats


def preview_score(catalog, raw_segments, start):
    segments = normalize_segments(raw_segments)
    start = integer(start, 'start')
    beats = build_timed_beats(segments, start)
    revision = catalog.register_revision(segments)
    return ScoreTable(revision.reference, start, beats)
