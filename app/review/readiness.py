from dataclasses import dataclass


@dataclass(frozen=True)
class CloseReadiness:
    missing: tuple[str, ...]
    pending_requests: tuple[str, ...]

    @property
    def ready(self):
        return not (self.missing or self.pending_requests)


def assess_readiness(report):
    missing = tuple(beat.beat_id for beat in report.beats if beat.status == 'missing')
    return CloseReadiness(missing, report.pending_requests)
