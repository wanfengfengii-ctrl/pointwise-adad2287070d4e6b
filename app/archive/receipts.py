from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class CloseReceipt:
    session: str
    seal: str
    book_id: str

    def to_dict(self):
        return asdict(self)


def record_seal_receipt(db, session, seal, book_id):
    db.execute('INSERT INTO close_receipts (session, seal, book_id) VALUES (?, ?, ?)',
               (session, seal, book_id))
    return CloseReceipt(session, seal, book_id)


def find_seal_receipt(db, session):
    row = db.execute('SELECT seal, book_id FROM close_receipts WHERE session = ?', (session,)).fetchone()
    if row is None:
        return None
    return CloseReceipt(session, row['seal'], row['book_id'])
