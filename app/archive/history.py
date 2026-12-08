from app.archive.book import read_frozen_payload
from app.protocol import Problem


def get_book(store, book_id):
    with store.transaction() as db:
        book = read_frozen_payload(db, book_id)
    if book is None:
        raise Problem(404, 'book_not_found', book_id)
    return book
