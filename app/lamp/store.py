import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass

from app.protocol import Problem


@dataclass(frozen=True)
class LampRun:
    session: str
    clock: int
    initial: dict
    active: dict


class LampStore:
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
            db.execute('''CREATE TABLE IF NOT EXISTS lamp_runs (
                session TEXT PRIMARY KEY,
                clock TEXT NOT NULL,
                initial TEXT NOT NULL,
                active TEXT NOT NULL
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS lights (
                session TEXT NOT NULL REFERENCES lamp_runs(session),
                beat_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                light_id TEXT NOT NULL UNIQUE,
                actual_tick TEXT NOT NULL,
                scheduled_tick TEXT NOT NULL,
                table_ref TEXT NOT NULL,
                PRIMARY KEY (session, beat_id),
                UNIQUE (session, sequence)
            )''')
            db.execute('''CREATE TABLE IF NOT EXISTS tempo_rulings (
                session TEXT NOT NULL REFERENCES lamp_runs(session),
                request TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (session, request)
            )''')

    def read_run(self, db, session, *, required=True):
        row = db.execute('SELECT clock, initial, active FROM lamp_runs WHERE session = ?',
                         (session,)).fetchone()
        if row is None:
            if required:
                raise Problem(404, 'lamp_run_not_found', session)
            return None
        return LampRun(session, int(row['clock']), json.loads(row['initial']), json.loads(row['active']))

    def write_clock(self, db, session, target):
        db.execute('UPDATE lamp_runs SET clock = ? WHERE session = ?', (str(target), session))
