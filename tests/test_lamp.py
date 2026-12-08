from tests.support import RehearsalTest


TWO_BEATS = [{'name': 'steps', 'gap': 10, 'beats': ['1', '2']}]


class LampTests(RehearsalTest):
    def test_regular(self):
        table = self.h.preview(TWO_BEATS)
        self.h.open(table=table)
        first = self.h.advance(10)['lights']
        second = self.h.advance(20)['lights']
        self.assertEqual(self.h.advance(20)['lights'], [])
        self.assertEqual(self.h.run()['lights'], first + second)
        self.assertEqual([row['beat_id'] for row in first + second], ['1', '2'])
        self.assertEqual([row['actual_tick'] for row in first + second], [10, 20])
        self.assertEqual([row['sequence'] for row in first + second], [1, 2])
        self.assertEqual([row['table_ref'] for row in first + second], [table['ref'], table['ref']])
        self.assertNotEqual(first[0]['light_id'], second[0]['light_id'])

    def test_regular_jump_and_replay(self):
        table = self.h.preview(TWO_BEATS)
        self.h.open(table=table)
        self.h.link.drop_advance = True
        self.assert_problem(503, 'link_unavailable', self.h.advance, 10, via_link=True)
        original = self.h.run()['lights'][0]
        self.h.reopen()
        replay = self.h.delivery('1', 10, table['ref'], delivery_id='another-wire-id')
        self.assertEqual(replay, {'status': 'duplicate', 'receipt': original})
        self.assertEqual(self.h.advance(10)['lights'], [])
        self.assertEqual([light['actual_tick'] for light in self.h.advance(100)['lights']], [20])
        self.assertEqual(self.h.run()['lights'][0], original)
        self.assertEqual(len(self.h.run()['lights']), 2)

        self.h.open('jump')
        lights = self.h.advance(40, 'jump')['lights']
        self.assertEqual([(light['actual_tick'], light['sequence']) for light in lights],
                         [(4, 1), (8, 2), (30, 3), (40, 4)])

    def test_regular_rewind(self):
        self.h.open(table=self.h.preview(TWO_BEATS))
        self.h.advance(10)
        before = self.h.run()
        self.assert_problem(409, 'clock_rewind', self.h.advance, 9)
        self.assertEqual(self.h.run(), before)
        self.assert_problem(400, 'expected_integer', self.h.advance, True)
        self.assertEqual(self.h.run(), before)
