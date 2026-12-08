from pathlib import Path
from tempfile import TemporaryDirectory

from app.lamp.http import run_lamp_http
from app.protocol import canonical_json, request_json, running_http
from app.session.http import run_session_http


SCORE = {'start': 0, 'segments': [
    {'name': '热身', 'gap': 4, 'beats': ['1', '2']},
    {'name': '转身', 'gap': 22, 'beats': ['3']},
    {'name': '收尾', 'gap': 10, 'beats': ['4']},
]}
TEMPO = {'1': 4, '2': 8, '3': 16, '4': 36}


def rehearse(desk, lamp):
    table = request_json(desk, 'POST', '/scores/preview', SCORE)['table']
    opening = request_json(desk, 'POST', '/sessions', {'session': 'evening', 'table': table})
    warmup = request_json(lamp, 'POST', '/lamps/evening/advance', {'target': 8})['lights']
    turn = request_json(lamp, 'POST', '/lamps/evening/advance', {'target': 30})['lights']
    request_json(lamp, 'POST', '/lamps/evening/advance', {'target': 32})
    changed = request_json(desk, 'POST', '/sessions/evening/tempo', {'request': 'R', 'ticks': TEMPO})
    queried = request_json(desk, 'GET', '/sessions/evening/tempo/R')
    before_end = request_json(desk, 'GET', '/sessions/evening/review')
    end = request_json(lamp, 'POST', '/lamps/evening/advance', {'target': 36})['lights']
    report = request_json(desk, 'GET', '/sessions/evening/review')
    close = request_json(desk, 'POST', '/sessions/evening/close', {'seal': 'evening-book'})
    book = request_json(desk, 'GET', '/books/evening-book')

    assert [beat['tick'] for beat in opening['initial']['beats']] == [4, 8, 30, 40]
    assert [light['actual_tick'] for light in warmup + turn + end] == [4, 8, 30, 36]
    assert changed == queried and changed['status'] == 'confirmed'
    assert before_end['beats'][3]['status'] == 'missing' and before_end['beats'][3]['deviation'] is None
    assert close['book'] == book and book['review'] == report
    assert book['review']['beats'][2]['light_id'] == turn[0]['light_id']
    assert book['review']['beats'][2]['table_ref'] == opening['initial']['ref']
    assert book['review']['beats'][3]['table_ref'] == changed['confirmed']['ref']
    assert [beat['deviation'] for beat in book['review']['beats']] == [0, 0, 0, 0]

    print('POINTWISE_SCENARIO ' + canonical_json({
        'case_id': 'frozen.mixed_source',
        'input': {'score': SCORE, 'change_at': 32, 'tempo': TEMPO},
        'expected': {'initial': [4, 8, 30, 40], 'lights': [4, 8, 30, 36]},
        'actual': {'initial': [beat['tick'] for beat in opening['initial']['beats']],
                   'lights': [light['actual_tick'] for light in report['lights']]},
        'downstream_expected': {'deviations': [0, 0, 0, 0], 'last_two_sources': ['initial', 'R']},
        'downstream_actual': {'deviations': [beat['deviation'] for beat in book['review']['beats']],
                              'last_two_sources': [
                                  {opening['initial']['ref']: 'initial', changed['confirmed']['ref']: 'R'}[beat['table_ref']]
                                  for beat in book['review']['beats'][-2:]]},
        'code_paths': ['app/score/tempo.py', 'app/lamp/schedule.py', 'app/lamp/clock.py',
                       'app/review/timing.py', 'app/archive/closing.py'],
        'oracle': '手加 4、4、22、10 得首表。32 时第 3 拍原执已成立，第 4 拍改在 36。分别按 30 和 36 的原约定相减。',
    }))


def main():
    with TemporaryDirectory(prefix='rehearsal-demo-') as directory:
        root = Path(directory)
        with running_http(run_lamp_http(root / 'lamp.sqlite3', port=0)) as lamp:
            with running_http(run_session_http(root / 'desk.sqlite3', lamp, port=0)) as desk:
                rehearse(desk, lamp)


if __name__ == '__main__':
    main()
