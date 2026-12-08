from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class LightReceipt:
    session: str
    beat_id: str
    sequence: int
    light_id: str
    actual_tick: int
    scheduled_tick: int
    table_ref: str

    def to_dict(self):
        return asdict(self)


def _receipt(row):
    return LightReceipt(row['session'], row['beat_id'], row['sequence'], row['light_id'],
                        int(row['actual_tick']), int(row['scheduled_tick']), row['table_ref'])


def record_light(db, session, slot, actual_tick):
    row = db.execute('SELECT MAX(sequence) AS last FROM lights WHERE session = ?', (session,)).fetchone()
    sequence = (row['last'] or 0) + 1
    receipt = LightReceipt(session, slot['beat_id'], sequence, f'{session}:{sequence}',
                           actual_tick, slot['tick'], slot['table_ref'])
    db.execute('''INSERT INTO lights
        (session, beat_id, sequence, light_id, actual_tick, scheduled_tick, table_ref)
        VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (receipt.session, receipt.beat_id, receipt.sequence, receipt.light_id,
         str(receipt.actual_tick), str(receipt.scheduled_tick), receipt.table_ref))
    return receipt


def read_light(db, session, beat_id):
    row = db.execute('SELECT * FROM lights WHERE session = ? AND beat_id = ?',
                     (session, beat_id)).fetchone()
    return None if row is None else _receipt(row)


def list_lights(db, session):
    rows = db.execute('SELECT * FROM lights WHERE session = ? ORDER BY sequence', (session,))
    return tuple(_receipt(row) for row in rows)
