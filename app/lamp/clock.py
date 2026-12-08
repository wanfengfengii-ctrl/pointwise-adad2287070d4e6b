from app.lamp.dispatch import dispatch_due_beats
from app.protocol import Problem, integer


def advance_clock(store, session, target):
    target = integer(target, 'target')
    with store.transaction(write=True) as db:
        run = store.read_run(db, session)
        if target < run.clock:
            raise Problem(409, 'clock_rewind', {'clock': run.clock, 'target': target})
        if target == run.clock:
            return {'session': session, 'clock': run.clock, 'lights': []}
        lights = dispatch_due_beats(db, run, target)
        store.write_clock(db, session, target)
        return {'session': session, 'clock': target, 'lights': [light.to_dict() for light in lights]}
