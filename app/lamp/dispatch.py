from dataclasses import dataclass

from app.lamp.receipts import LightReceipt, read_light, record_light
from app.lamp.schedule import read_active_schedule


@dataclass(frozen=True)
class DeliveryResult:
    status: str
    receipt: LightReceipt | None = None

    def to_dict(self):
        return {'status': self.status,
                'receipt': None if self.receipt is None else self.receipt.to_dict()}


def dispatch_delivery(db, session, eligible, delivery, *, after, through):
    if eligible is None or any(delivery[key] != eligible[key] for key in ('beat_id', 'tick', 'table_ref')):
        return DeliveryResult('stale')

    previous = read_light(db, session, eligible['beat_id'])
    if previous is not None:
        return DeliveryResult('duplicate', previous)
    tick = eligible['tick']
    if not after < tick <= through:
        return DeliveryResult('outside_window')
    return DeliveryResult('lit', record_light(db, session, eligible, tick))


def dispatch_due_beats(db, run, target):
    slots = sorted(read_active_schedule(run)['beats'], key=lambda slot: slot['tick'])
    new_lights = []
    for slot in slots:
        if run.clock < slot['tick'] <= target:
            result = dispatch_delivery(db, run.session, slot, slot, after=run.clock, through=target)
            if result.status == 'lit':
                new_lights.append(result.receipt)
    return new_lights
