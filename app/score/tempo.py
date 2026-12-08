from app.score.tables import TimedBeat


def build_timed_beats(segments, start):
    tick = start
    timed = []
    for segment in segments:
        for beat in segment.beats:
            tick += segment.gap
            timed.append(TimedBeat(beat.beat_id, segment.name, tick))
    return tuple(timed)
