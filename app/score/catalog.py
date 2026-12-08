import hashlib
import json
from dataclasses import dataclass

from app.protocol import canonical_json
from app.score.beats import ScoreSegment, normalize_segments


@dataclass(frozen=True)
class ScoreRevision:
    reference: str
    segments: tuple[ScoreSegment, ...]


class ScoreCatalog:
    def __init__(self, store):
        self.store = store

    def initialize(self):
        with self.store.transaction(write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS score_revisions (
                reference TEXT PRIMARY KEY,
                segments TEXT NOT NULL
            )''')

    def register_revision(self, segments):
        encoded = canonical_json([segment.to_dict() for segment in segments])
        reference = 'score-' + hashlib.sha256(encoded.encode()).hexdigest()
        with self.store.transaction(write=True) as db:
            db.execute('''INSERT INTO score_revisions (reference, segments) VALUES (?, ?)
                          ON CONFLICT(reference) DO NOTHING''', (reference, encoded))
        return ScoreRevision(reference, segments)

    def read_revision(self, reference, db=None):
        if db is None:
            with self.store.transaction() as connection:
                return self.read_revision(reference, connection)
        row = db.execute('SELECT segments FROM score_revisions WHERE reference = ?',
                         (reference,)).fetchone()
        if row is None:
            return None
        return ScoreRevision(reference, normalize_segments(json.loads(row['segments'])))
