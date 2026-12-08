from dataclasses import asdict

from app.archive.book import freeze_book, read_frozen_payload
from app.archive.receipts import find_seal_receipt, record_seal_receipt
from app.protocol import Problem
from app.review.readiness import assess_readiness
from app.review.reconcile import reconcile_session, reconciliation_basis
from app.session.requests import list_pending_requests


def _seal_result(receipt, book):
    return {'receipt': receipt.to_dict(), 'book': book.decoded()}


def _previous_result(db, session, seal):
    receipt = find_seal_receipt(db, session)
    if receipt is None:
        return None
    if receipt.seal != seal:
        raise Problem(409, 'session_already_sealed', receipt.seal)
    return _seal_result(receipt, read_frozen_payload(db, receipt.book_id))


def close_session(store, lamp, session, seal):
    while True:
        with store.transaction() as db:
            store.read_session(db, session).require_confirmed()
            previous = _previous_result(db, session, seal)
            if previous is not None:
                return previous

        report = reconcile_session(store, lamp, session)
        with store.transaction(write=True) as db:
            previous = _previous_result(db, session, seal)
            if previous is not None:
                return previous
            table = store.read_session(db, session).require_confirmed()
            pending = list_pending_requests(db, session)
            if reconciliation_basis(table, pending) != report.basis:
                continue

            readiness = assess_readiness(report)
            if not readiness.ready:
                raise Problem(409, 'close_not_ready', asdict(readiness))
            if read_frozen_payload(db, seal) is not None:
                raise Problem(409, 'book_number_conflict', seal)
            book = freeze_book(db, session, seal, report)
            receipt = record_seal_receipt(db, session, seal, book.book_id)
            return _seal_result(receipt, book)
