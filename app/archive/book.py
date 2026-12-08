import json
from dataclasses import dataclass

from app.protocol import canonical_json


@dataclass(frozen=True)
class BookRecord:
    book_id: str
    session: str
    payload: str

    def decoded(self):
        return json.loads(self.payload)


def freeze_book(db, session, seal, report):
    payload = canonical_json({'format': 1, 'book_id': seal, 'session': session,
                              'seal': seal, 'review': report.to_dict()})
    db.execute('INSERT INTO books (book_id, session, payload) VALUES (?, ?, ?)',
               (seal, session, payload))
    return BookRecord(seal, session, payload)


def read_frozen_payload(db, book_id):
    row = db.execute('SELECT session, payload FROM books WHERE book_id = ?', (book_id,)).fetchone()
    if row is None:
        return None
    return BookRecord(book_id, row['session'], row['payload'])
