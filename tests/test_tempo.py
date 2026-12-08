from tests.support import RehearsalTest, candidate


def ticks(lights):
    return [light['actual_tick'] for light in lights]


class TempoTests(RehearsalTest):
    def test_early(self):
        original = self.h.open()['initial']
        self.h.advance(15)
        changed = self.h.change(candidate(16, 22))
        self.assertEqual(changed['status'], 'confirmed')
        self.assertEqual(changed['ruling']['clock'], 15)
        self.assertEqual(self.h.status(), changed)
        self.assertEqual(ticks(self.h.advance(22)['lights']), [16, 22])
        self.assertEqual(self.h.advance(40)['lights'], [])
        lights = self.h.run()['lights']
        self.assertEqual(ticks(lights), [4, 8, 16, 22])
        self.assertEqual([light['table_ref'] for light in lights],
                         [original['ref']] * 2 + [changed['confirmed']['ref']] * 2)

    def test_late(self):
        original = self.h.open()['initial']
        self.h.advance(15)
        self.h.link.before_tempo = lambda: self.h.advance(18)
        changed = self.h.change(candidate(16, 22))
        self.assertEqual(changed['status'], 'rejected')
        self.assertEqual(changed['ruling']['clock'], 18)
        self.assertEqual(changed['ruling']['past_due'], ['3'])
        self.assertEqual(changed['confirmed']['ref'], original['ref'])
        self.assertEqual(ticks(self.h.advance(40)['lights']), [30, 40])
        self.assertEqual(self.h.status(), changed)

    def test_late_at_clock(self):
        original = self.h.open()['initial']
        self.h.advance(16)
        result = self.h.change(candidate(16, 22))
        self.assertEqual(result['status'], 'rejected')
        self.assertEqual(result['ruling']['clock'], 16)
        self.assertEqual(result['ruling']['past_due'], ['3'])
        self.assertEqual(result['confirmed']['ref'], original['ref'])
        self.assertEqual(ticks(self.h.advance(40)['lights']), [30, 40])

    def test_retry(self):
        original = self.h.open()['initial']
        self.h.advance(15)
        self.h.link.drop_advance = True
        self.assert_problem(503, 'link_unavailable', self.h.advance, 30, via_link=True)
        third = self.h.run()['lights'][2]
        self.h.advance(32)
        self.h.link.drop_change = True
        self.h.link.block_lookup = True
        pending = self.h.change(candidate(16, 36))
        self.assertEqual(pending['status'], 'pending')
        self.assertIsNone(pending['ruling'])
        self.assertEqual(pending['confirmed']['ref'], original['ref'])
        self.h.reopen()
        self.assertEqual(self.h.status(), pending)
        self.h.link.block_lookup = False
        resolved = self.h.status()
        self.assertEqual(resolved['status'], 'confirmed')
        self.assertEqual(resolved['ruling']['lights'][2], third)
        self.assertEqual(self.h.change(candidate(16, 36)), resolved)
        self.assert_problem(409, 'tempo_parameters_conflict', self.h.change, candidate(16, 37))
        self.assertEqual(resolved['confirmed']['beats'][2]['tick'], 30)
        self.assertEqual(resolved['confirmed']['beats'][2]['table_ref'], original['ref'])
        self.assertEqual(ticks(self.h.advance(36)['lights']), [36])
        self.assertEqual(self.h.advance(40)['lights'], [])
        self.assertEqual(self.h.delivery('4', 40, original['ref'])['status'], 'stale')
        self.assertEqual(self.h.run()['lights'][2], third)
        self.assertEqual(ticks(self.h.run()['lights'][2:]), [30, 36])
        closed = self.h.close()
        self.h.reopen()
        self.assertEqual(self.h.book(), closed['book'])
        self.assertEqual(closed['book']['review']['lights'][2:], self.h.run()['lights'][2:])

    def test_retry_missing_light_reply(self):
        original = self.h.open()['initial']
        self.h.advance(15)

        def deliver_after_old_beat():
            self.h.link.drop_advance = True
            self.assert_problem(503, 'link_unavailable', self.h.advance, 30, via_link=True)
            self.h.advance(32)

        self.h.link.before_tempo = deliver_after_old_beat
        outcome = self.h.change(candidate(16, 36))
        self.assertEqual(outcome['status'], 'confirmed')
        self.assertEqual(outcome['ruling']['clock'], 32)
        self.assertEqual(ticks(outcome['ruling']['lights']), [4, 8, 30])
        third = outcome['ruling']['lights'][2]
        self.assertEqual((third['beat_id'], third['actual_tick'], third['table_ref']),
                         ('3', 30, original['ref']))
        self.assertEqual(self.h.advance(40)['lights'][0]['actual_tick'], 36)
        self.assertEqual(self.h.run()['lights'][2], third)

    def test_retry_old_before_new(self):
        original = self.h.open()['initial']
        self.h.advance(30)
        outcome = self.h.change(candidate(16, 46))
        self.assertEqual(outcome['status'], 'confirmed')
        self.assertEqual(self.h.advance(40)['lights'], [])
        old = self.h.delivery('4', 40, original['ref'], delivery_id='held-old-four')
        self.assertEqual(old, {'status': 'stale', 'receipt': None})
        self.assertEqual(len(self.h.run()['lights']), 3)
        new = self.h.advance(46)['lights']
        self.assertEqual(ticks(new), [46])
        self.assertEqual(new[0]['table_ref'], outcome['confirmed']['ref'])
        self.assertEqual(len(self.h.run()['lights']), 4)

    def test_retry_lost_change_reply(self):
        initial = self.h.open()['initial']
        self.h.advance(15)
        self.h.link.drop_change = True
        self.h.link.block_lookup = True
        result = self.h.change(candidate(16, 22))
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(result['confirmed']['ref'], initial['ref'])
        self.assertEqual(ticks(self.h.advance(22)['lights']), [16, 22])
        active = self.h.run()['active']
        self.h.reopen()
        self.assertEqual(self.h.status(), result)
        self.h.link.block_lookup = False
        recovered = self.h.status()
        self.assertEqual(recovered['status'], 'confirmed')
        self.assertEqual(recovered['confirmed'], active)
        self.assertEqual(recovered['ruling']['clock'], 15)
        self.assertEqual(self.h.change(candidate(16, 22)), recovered)
        self.assertEqual(ticks(self.h.run()['lights']), [4, 8, 16, 22])

    def test_retry_changed_parameters(self):
        self.h.open()
        self.h.advance(15)
        self.assert_problem(404, 'tempo_not_found', self.h.status)
        self.assert_problem(400, 'tempo_beat_range', self.h.change, {'1': 4})
        self.assert_problem(404, 'tempo_not_found', self.h.status)
        self.assertEqual(self.h.change(candidate(16, 22))['status'], 'confirmed')
        self.h.reopen()
        self.assert_problem(409, 'tempo_parameters_conflict', self.h.change, candidate(16, 24))
        self.assertEqual(self.h.status()['ruling']['ticks'], candidate(16, 22))

    def test_pending_request_can_resume_after_unsent_attempt(self):
        self.h.open()
        self.h.advance(15)
        self.h.link.fail_submit = True
        pending = self.h.change(candidate(16, 36))
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(self.h.status(), pending)
        self.assertEqual(ticks(self.h.advance(30)['lights']), [30])
        self.h.reopen()
        self.assertEqual(self.h.change(candidate(16, 36))['status'], 'confirmed')
        self.assertEqual(ticks(self.h.advance(40)['lights']), [36])

    def test_late_historical_reply_does_not_revert_confirmation(self):
        self.h.open()
        self.h.advance(15)
        newer = []
        self.h.link.after_tempo = lambda: newer.append(self.h.change(candidate(19, 25), request='R2'))
        older = self.h.change(candidate(16, 22), request='R1')
        self.assertEqual(newer[0]['status'], 'confirmed')
        self.assertEqual(older['status'], 'confirmed')
        self.assertEqual(older['ruling']['table']['version'], 1)
        self.assertEqual(older['confirmed'], newer[0]['confirmed'])
        self.assertEqual(self.h.status('R1'), older)
        self.assertEqual(ticks(self.h.advance(40)['lights']), [19, 25])
