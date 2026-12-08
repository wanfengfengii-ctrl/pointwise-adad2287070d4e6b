from app.protocol import Problem, canonical_json
from app.review.timing import compute_timing
from tests.support import RehearsalTest, candidate


class ArchiveTests(RehearsalTest):
    def test_incomplete(self):
        initial = self.h.open()['initial']
        self.h.advance(32)
        report = self.h.review()
        self.assertEqual([beat['status'] for beat in report['beats']], ['lit', 'lit', 'lit', 'missing'])
        missing = report['beats'][3]
        self.assertEqual((missing['beat_id'], missing['scheduled_tick'], missing['table_ref']),
                         ('4', 40, initial['ref']))
        self.assertIsNone(missing['actual_tick'])
        self.assertIsNone(missing['deviation'])
        self.assertEqual(report['segments'][-1]['missing'], ['4'])
        self.assertIsNone(report['segments'][-1]['deviation_total'])
        refusal = self.assert_problem(409, 'close_not_ready', self.h.close)
        self.assertEqual(refusal.detail, {'missing': ['4'], 'pending_requests': []})
        self.assert_problem(404, 'book_not_found', self.h.book)
        self.assert_problem(404, 'session_not_found', self.h.review, 'unknown')
        self.h.advance(40)
        self.assertEqual(self.h.close()['book']['review']['beats'][3]['deviation'], 0)

    def test_incomplete_pending_after_all_lit(self):
        self.h.open()
        self.h.advance(30)
        self.h.link.drop_change = True
        self.h.link.block_lookup = True
        self.assertEqual(self.h.change(candidate(16, 36))['status'], 'pending')
        self.h.advance(40)
        report = self.h.review()
        self.assertTrue(all(beat['status'] == 'lit' for beat in report['beats']))
        self.assertEqual(report['pending_requests'], ['R'])
        refusal = self.assert_problem(409, 'close_not_ready', self.h.close)
        self.assertEqual(refusal.detail, {'missing': [], 'pending_requests': ['R']})
        self.assert_problem(404, 'book_not_found', self.h.book)
        self.h.link.block_lookup = False
        outcome = self.h.status()
        self.assertEqual(outcome['status'], 'confirmed')
        archived = self.h.close()['book']
        self.assertEqual(archived['review']['pending_requests'], [])
        self.assertEqual(archived['review']['beats'][3]['table_ref'], outcome['confirmed']['ref'])

    def test_frozen(self):
        initial = self.h.open()['initial']
        actual = self.h.advance(40)['lights']
        closed = self.h.close()
        book = closed['book']
        self.assertEqual(book['review']['lights'], actual)
        self.assertEqual(book['format'], 1)
        self.assertEqual([beat['deviation'] for beat in book['review']['beats']], [0, 0, 0, 0])
        self.assertEqual([beat['table_ref'] for beat in book['review']['beats']], [initial['ref']] * 4)
        self.assertEqual(self.h.book_bytes(), canonical_json(book).encode())
        self.h.reopen()
        self.h.advance(100)
        self.assertEqual(self.h.book(), book)
        self.assertEqual(self.h.book_bytes(), canonical_json(book).encode())
        self.assertEqual(self.h.close(), closed)

    def test_frozen_mixed_source(self):
        initial = self.h.open()['initial']
        self.h.advance(30)
        original_third = self.h.run()['lights'][2]
        self.h.advance(32)
        result = self.h.change(candidate(16, 36))
        self.assertEqual(result['status'], 'confirmed')
        when_missing = self.h.review()
        self.assertEqual(when_missing['beats'][3]['table_ref'], result['confirmed']['ref'])
        self.assertIsNone(when_missing['beats'][3]['deviation'])
        self.h.advance(36)
        report = self.h.review()
        third, fourth = report['beats'][2:]
        self.assertEqual((third['scheduled_tick'], third['actual_tick'], third['deviation']), (30, 30, 0))
        self.assertEqual((fourth['scheduled_tick'], fourth['actual_tick'], fourth['deviation']), (36, 36, 0))
        self.assertEqual(third['light_id'], original_third['light_id'])
        self.assertEqual(third['table_ref'], initial['ref'])
        self.assertEqual(fourth['table_ref'], result['confirmed']['ref'])
        self.assertEqual(report['segments'][1]['beats'], [third])
        self.assertEqual(report['segments'][2]['beats'], [fourth])
        self.assertEqual(report['segments'][2]['deviation_total'], 0)
        self.assertEqual(self.h.close()['book']['review'], report)
        self.h.reopen()
        self.assertEqual(self.h.book()['review'], report)

    def test_frozen_two_sessions(self):
        table = self.h.preview()
        self.h.open('first', table)
        self.h.advance(40, 'first')
        first = self.h.close('first-book', 'first')['book']
        first_bytes = self.h.book_bytes('first-book')
        self.h.open('second', table)
        self.h.advance(30, 'second')
        self.h.change(candidate(16, 36), session='second')
        self.h.advance(40, 'second')
        second = self.h.close('second-book', 'second')['book']
        self.h.reopen()
        for seal, book in [('first-book', first), ('second-book', second), ('first-book', first)]:
            self.assertEqual(self.h.book(seal), book)
        self.assertEqual(self.h.book_bytes('first-book'), first_bytes)
        self.assertEqual(first['review']['lights'][-1]['actual_tick'], 40)
        self.assertEqual(second['review']['lights'][-1]['actual_tick'], 36)
        self.assertNotEqual(first['review']['lights'][-1]['table_ref'], second['review']['lights'][-1]['table_ref'])
        self.assert_problem(404, 'book_not_found', self.h.book, 'never-sealed')

    def test_frozen_close_retry(self):
        self.h.open()
        self.h.advance(40)
        from functools import partial

        from app.protocol import JsonHandler, http_server, request_json, route_path, running_http

        class LoseReply(JsonHandler):
            def __init__(self, *args, desk, **kwargs):
                self.desk = desk
                super().__init__(*args, **kwargs)

            def route(self, method, parts, body):
                request_json(self.desk, method, route_path(*parts), body)
                raise ConnectionAbortedError('close response dropped after commit')

        with running_http(http_server('127.0.0.1', 0, partial(LoseReply, desk=self.h.desk))) as proxy:
            self.assert_problem(503, 'link_unavailable', request_json,
                                proxy, 'POST', '/sessions/S/close', {'seal': 'B'})
        initial_book = self.h.book()
        self.h.reopen()
        retry = self.h.close()
        self.assertEqual(retry['receipt'], {'session': 'S', 'seal': 'B', 'book_id': 'B'})
        self.assertEqual(retry['book'], initial_book)
        self.assert_problem(409, 'session_already_sealed', self.h.close, 'another')
        self.assert_problem(409, 'session_sealed', self.h.change, candidate(16, 36))

    def test_timing_uses_signed_difference_from_original(self):
        slot = {'beat_id': 'turn', 'segment': 'step', 'tick': 16, 'table_ref': 'candidate'}
        receipt = {'actual_tick': 29, 'scheduled_tick': 30, 'table_ref': 'original',
                   'light_id': 'pulse', 'sequence': 3}
        timing = compute_timing(slot, receipt)
        self.assertEqual((timing.scheduled_tick, timing.deviation, timing.table_ref), (30, -1, 'original'))
        later = compute_timing(slot, {**receipt, 'actual_tick': 32})
        self.assertEqual(later.deviation, 2)
