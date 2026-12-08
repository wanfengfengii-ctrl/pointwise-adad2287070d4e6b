from dataclasses import dataclass

from app.review.timing import BeatTiming


@dataclass(frozen=True)
class SegmentSummary:
    segment: str
    beats: tuple[BeatTiming, ...]
    missing: tuple[str, ...]
    lit_count: int
    deviation_total: int | None


def summarize_segments(timings):
    grouped = {}
    for timing in timings:
        grouped.setdefault(timing.segment, []).append(timing)
    summaries = []
    for segment, beats in grouped.items():
        observed = [beat.deviation for beat in beats if beat.deviation is not None]
        missing = tuple(beat.beat_id for beat in beats if beat.status == 'missing')
        summaries.append(SegmentSummary(segment, tuple(beats), missing, len(observed),
                                        sum(observed) if observed else None))
    return tuple(summaries)
