from dataclasses import dataclass


@dataclass(frozen=True)
class BeatTiming:
    beat_id: str
    segment: str
    status: str
    scheduled_tick: int
    actual_tick: int | None
    deviation: int | None
    table_ref: str
    light_id: str | None
    sequence: int | None


def compute_timing(slot, receipt):
    beat_id, segment = slot['beat_id'], slot['segment']
    if receipt is None:
        return BeatTiming(beat_id, segment, 'missing', slot['tick'], None, None,
                          slot['table_ref'], None, None)
    actual, scheduled = receipt['actual_tick'], receipt['scheduled_tick']
    return BeatTiming(beat_id, segment, 'lit', scheduled, actual, actual - scheduled,
                      receipt['table_ref'], receipt['light_id'], receipt['sequence'])
