"""Director-side registration, offer, withdrawal and verification of gain trials."""
from dataclasses import asdict
from http.client import HTTPException
from urllib.parse import quote

from air.frames import find_frame
from air.shows import find_show
from air.trials import (
    GainTrial, find_show_trial, find_trial, find_trial_for_beat, insert_trial,
    save_decision, save_offered, tier_value)
from desk.people import has_port
from desk.routes import list_active_routes
from program.lookup import get_revision
from radio_http import BusinessError, identifier, integer, request_json


def _trial_exists(trial_id):
    return BusinessError(409, 'trial_conflict', trial_id=trial_id)


def register_trial(db, trial_id, show, port, gain_a, gain_b):
    trial_id = identifier(trial_id, 'trial_id')
    show = identifier(show, 'show')
    port = identifier(port, 'port')
    gain_a = integer(gain_a, 'gain_a')
    gain_b = integer(gain_b, 'gain_b')

    prior = find_trial(db, trial_id)
    if prior is not None:
        if (prior.show, prior.port, prior.gain_a, prior.gain_b) == (show, port, gain_a, gain_b):
            return prior
        raise _trial_exists(trial_id)

    state = find_show(db, show)
    if state is None:
        raise BusinessError(404, 'unknown_show', show=show)
    if not has_port(db, port):
        raise BusinessError(404, 'unknown_port', port=port)
    if not any(route.port == port for route in list_active_routes(db)):
        raise BusinessError(409, 'port_not_connected', port=port)
    if find_show_trial(db, show) is not None:
        raise BusinessError(409, 'show_trial_exists', show=show)

    reference_beat = state.next_beat - 1
    frame = find_frame(db, show, reference_beat)
    if frame is None:
        raise BusinessError(409, 'missing_reference', show=show)
    program = get_revision(db, state.revision)
    first_beat = reference_beat + 1
    last_beat = reference_beat + 2
    if last_beat > len(program.beats):
        raise BusinessError(409, 'insufficient_beats', show=show, available=len(program.beats))

    reference_routes = frame.routes
    reference = {
        'receipt': asdict(frame.receipt),
        'sample_a': tier_value(reference_routes, port, gain_a, program.limit),
        'sample_b': tier_value(reference_routes, port, gain_b, program.limit),
    }
    trial = GainTrial(trial_id, show, state.revision, port, gain_a, gain_b,
                      first_beat, last_beat, reference, False, None, ())
    insert_trial(db, trial)
    return trial


def fetch_decision(monitor_url, trial_id):
    try:
        status, body = request_json(
            monitor_url, 'GET', f'/gain-trials/{quote(trial_id, safe="")}')
    except (OSError, HTTPException, ValueError):
        return None
    if status != 200 or not isinstance(body, dict) or body.get('trial_id') != trial_id:
        return None
    return body.get('decision')


def _verified_decision(path, monitor_url, trial_id):
    from air.store import director_read, director_write

    with director_read(path) as db:
        trial = find_trial(db, trial_id)
    if trial is None:
        raise BusinessError(404, 'unknown_trial', trial_id=trial_id)
    decision = trial.decision
    if decision is None:
        decision = fetch_decision(monitor_url, trial_id)
        if decision is not None:
            with director_write(path) as db:
                save_decision(db, trial_id, decision)
    return trial, decision


def read_trial(path, monitor_url, trial_id):
    trial_id = identifier(trial_id, 'trial_id')
    trial, decision = _verified_decision(path, monitor_url, trial_id)
    payload = trial.frozen()
    payload['decision'] = decision
    payload['common_beats'] = list(trial.common_beats)
    return payload


def verify_window(path, monitor_url, show, beat):
    """Pick up a terminal choice the monitor already holds before mixing a window beat."""
    from air.store import director_read, director_write

    with director_read(path) as db:
        trial = find_trial_for_beat(db, show, beat)
    if trial is None or trial.decision is not None:
        return
    decision = fetch_decision(monitor_url, trial.trial_id)
    if decision is not None:
        with director_write(path) as db:
            save_decision(db, trial.trial_id, decision)


def offer_trial(path, monitor_url, trial_id):
    from air.store import director_write

    trial_id = identifier(trial_id, 'trial_id')
    trial, decision = _verified_decision(path, monitor_url, trial_id)
    if decision is not None:
        raise BusinessError(409, 'trial_decided', trial_id=trial_id)
    with director_write(path) as db:
        save_offered(db, trial_id)
        payload = trial.frozen()
    try:
        status, result = request_json(
            monitor_url, 'PUT', f'/monitor/gain-trials/{quote(trial_id, safe="")}', payload)
    except (OSError, HTTPException) as error:
        if isinstance(error, ValueError):
            raise BusinessError(502, 'invalid_acceptance') from error
        raise BusinessError(503, 'monitor_unavailable') from error
    if status == 200:
        expected = {'trial_id': trial_id, 'status': 'accepted'}
        if result != expected:
            raise BusinessError(502, 'invalid_acceptance')
    return status, result


def withdraw_trial(path, monitor_url, trial_id):
    from air.store import director_write

    trial_id = identifier(trial_id, 'trial_id')
    trial, decision = _verified_decision(path, monitor_url, trial_id)
    if decision is not None:
        if decision.get('kind') == 'withdraw':
            return decision
        raise BusinessError(409, 'trial_decided', trial_id=trial_id)
    if trial.offered:
        raise BusinessError(409, 'trial_offered', trial_id=trial_id)
    decision = {'kind': 'withdraw', 'choice': 'a'}
    with director_write(path) as db:
        save_decision(db, trial_id, decision)
    return decision
