import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass

from app.protocol import Problem, canonical_json


@dataclass(frozen=True)
class SessionRecord:
    session: str
    initial: dict
    confirmed: dict | None

    def require_confirmed(self):
        if self.confirmed is None:
            raise Problem(409, 'opening_pending', self.session)
        return self.confirmed


class SessionStore:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def transaction(self, *, write=False):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA foreign_keys = ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self):
        with self.transaction(write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS sessions (
                session TEXT PRIMARY KEY,
                initial TEXT NOT NULL,
                confirmed TEXT,
                confirmed_version INTEGER NOT NULL DEFAULT -1
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS tempo_requests (
                session TEXT NOT NULL REFERENCES sessions(session),
                request TEXT NOT NULL,
                ticks TEXT NOT NULL,
                ruling TEXT,
                PRIMARY KEY (session, request)
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY,
                session TEXT NOT NULL REFERENCES sessions(session),
                payload TEXT NOT NULL
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS close_receipts (
                session TEXT PRIMARY KEY REFERENCES sessions(session),
                seal TEXT NOT NULL UNIQUE,
                book_id TEXT NOT NULL UNIQUE REFERENCES books(book_id)
            )''')

    def read_session(self, db, session, *, required=True):
        row = db.execute('SELECT initial, confirmed FROM sessions WHERE session = ?',
                         (session,)).fetchone()
        if row is None:
            if required:
                raise Problem(404, 'session_not_found', session)
            return None
        confirmed = None if row['confirmed'] is None else json.loads(row['confirmed'])
        return SessionRecord(session, json.loads(row['initial']), confirmed)

    def save_initial(self, db, session, initial):
        db.execute('INSERT INTO sessions (session, initial) VALUES (?, ?)',
                   (session, canonical_json(initial)))

    def confirm_table(self, db, session, table):
        version = table['version']
        db.execute('''UPDATE sessions SET confirmed = ?, confirmed_version = ?
                      WHERE session = ? AND confirmed_version < ?''',
                   (canonical_json(table), version, session, version))
