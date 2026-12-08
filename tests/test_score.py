from app.lamp.store import LampStore
from app.score.catalog import ScoreCatalog
from app.session.store import SessionStore
from tests.support import RehearsalTest


TWO_SEGMENTS = [
    {'name': 'intro', 'gap': 10, 'beats': ['a', 'b']},
    {'name': 'outro', 'gap': 6, 'beats': ['c', 'd']},
]


class ScoreTests(RehearsalTest):
    def test_preview_ok(self):
        table = self.h.preview(TWO_SEGMENTS)
        beats = table['beats']
        self.assertEqual([beat['beat_id'] for beat in beats], ['a', 'b', 'c', 'd'])
        self.assertEqual([beat['tick'] for beat in beats], [10, 20, 26, 32])
        self.assertEqual([beat['segment'] for beat in beats], ['intro', 'intro', 'outro', 'outro'])
        self.assertEqual(self.h.preview(TWO_SEGMENTS), table)
        shifted = self.h.preview(TWO_SEGMENTS, start=-3)
        self.assertEqual(shifted['revision'], table['revision'])
        self.assertNotEqual(shifted['ref'], table['ref'])
        self.assertEqual([beat['tick'] for beat in shifted['beats']], [7, 17, 23, 29])
        self.assertEqual(self.h.open(table=table)['initial'], table)
        run = self.h.run()
        self.assertEqual(run['initial_ref'], table['ref'])
        self.assertEqual([beat['tick'] for beat in run['active']['beats']], [10, 20, 26, 32])
        self.assertEqual([light['actual_tick'] for light in self.h.advance(32)['lights']], [10, 20, 26, 32])

    def test_bad_preview(self):
        invalid = [TWO_SEGMENTS[0], {**TWO_SEGMENTS[1], 'gap': 0}]
        self.assert_problem(400, 'nonpositive_gap', self.h.preview, invalid)
        with SessionStore(self.h.desk_db).transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM score_revisions').fetchone()[0], 0)

    def test_bad_preview_invalid_input(self):
        segment = TWO_SEGMENTS[0]
        cases = [([], 0, 'empty_or_invalid_score'), ([segment, segment], 0, 'duplicate_beat'),
                 ([{**segment, 'gap': -1}], 0, 'nonpositive_gap'),
                 ([{**segment, 'gap': True}], 0, 'expected_integer'),
                 ([{**segment, 'gap': 1.5}], 0, 'expected_integer'),
                 ([segment], '0', 'expected_integer'), ([segment], False, 'expected_integer'),
                 ([{**segment, 'beats': []}], 0, 'empty_or_invalid_segment')]
        for segments, start, error in cases:
            with self.subTest(segments=segments, start=start):
                self.assert_problem(400, error, self.h.preview, segments, start=start)
        with SessionStore(self.h.desk_db).transaction() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM score_revisions').fetchone()[0], 0)

    def test_preview_open_same_and_conflict(self):
        table = self.h.preview(TWO_SEGMENTS)
        result = self.h.open(table=table)
        self.h.advance(10)
        self.h.reopen()
        self.assertEqual(self.h.open(table=table), result)
        shifted = self.h.preview(TWO_SEGMENTS, start=1)
        renamed = self.h.preview([{**TWO_SEGMENTS[0], 'name': 'entry'}, TWO_SEGMENTS[1]])
        for alternative in (shifted, renamed):
            self.assert_problem(409, 'initial_parameters_conflict', self.h.open, table=alternative)
        self.assertEqual(self.h.run()['initial_ref'], table['ref'])
        self.assertEqual(self.h.run()['clock'], 10)
        self.assertEqual([light['actual_tick'] for light in self.h.run()['lights']], [10])

    def test_open_recovers_when_install_reply_was_lost(self):
        table = self.h.preview(TWO_SEGMENTS)
        self.h.link.drop_install = True
        self.assert_problem(503, 'link_unavailable', self.h.open, table=table)
        first = self.h.advance(10)['lights'][0]
        self.h.reopen()
        self.assertEqual(self.h.open(table=table)['initial'], table)
        self.assertEqual(self.h.run()['lights'], [first])
        self.assertEqual(self.h.run()['clock'], 10)

    def test_preview_initialize_twice(self):
        old_table = self.h.preview(TWO_SEGMENTS)
        self.h.open(table=old_table)
        self.h.advance(20)
        old_run = self.h.run()
        user_table = self.h.preview([{'name': 'user entry', 'gap': 3, 'beats': ['x', 'y']}], start=7)
        desk = SessionStore(self.h.desk_db)
        catalog = ScoreCatalog(desk)
        lamp = LampStore(self.h.lamp_db)
        for _ in range(2):
            desk.initialize()
            catalog.initialize()
            lamp.initialize()
        self.h.reopen()
        old_revision = catalog.read_revision(old_table['revision'])
        user_revision = catalog.read_revision(user_table['revision'])
        self.assertEqual([segment.to_dict() for segment in old_revision.segments], TWO_SEGMENTS)
        self.assertEqual([segment.to_dict() for segment in user_revision.segments],
                         [{'name': 'user entry', 'gap': 3, 'beats': ['x', 'y']}])
        self.assertEqual(self.h.open(table=old_table)['initial'], old_table)
        self.assertEqual(self.h.run(), old_run)
        self.assertEqual(self.h.open('user', user_table)['initial'], user_table)
        self.assertEqual([row['actual_tick'] for row in self.h.advance(13, 'user')['lights']], [10, 13])
