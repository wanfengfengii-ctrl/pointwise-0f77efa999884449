"""Explicit two-beat gain trial walkthrough on the ordinary radio entry points."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json

from tests.support import RadioSession


REVISION = 'sample-show-edition'
WINDOW_INPUTS = ({'mic_a': 8, 'line_b': 4}, {'mic_a': 4, 'line_b': -3})
OPENING_INPUTS = {'mic_a': 4, 'line_b': 0}
EXPECTED_REFERENCE = {'sample_a': 4, 'sample_b': 8}


def ok(response):
    status, body = response
    if status != 200:
        raise RuntimeError(f'expected HTTP 200, got {status}: {body}')
    return body


def pending(response):
    status, body = response
    if status != 202:
        raise RuntimeError(f'expected HTTP 202, got {status}: {body}')
    return body


def start(radio, show):
    ok(radio.route('mic_a', 'A', 1))
    ok(radio.route('line_b', 'B', 1))
    ok(radio.director('POST', '/programs', {
        'program_id': REVISION,
        'source_ids': ['station-id', 'guest-id', 'station-id'],
        'limit': 10}))
    return ok(radio.broadcast(show, 1, OPENING_INPUTS, REVISION))


def register(radio, show):
    return ok(radio.director('POST', '/gain-trials', {
        'trial_id': 'trial-1', 'show': show, 'port': 'mic_a', 'gain_a': 1, 'gain_b': 2}))


def lost_offer(radio):
    """Offer the trial; the monitor commits receipt but the reply never reaches the director."""
    hold = radio.hold
    hold.arm('PUT', '/monitor/gain-trials/trial-1')
    with ThreadPoolExecutor(max_workers=1) as pool:
        request = pool.submit(radio.director, 'POST', '/gain-trials/trial-1/offer', {})
        if not hold.arrived.wait(5):
            raise RuntimeError('monitor never reached the committed trial receipt')
        hold.release.set()
        return request.result(timeout=5)


def offline_choice(radio):
    status, _ = lost_offer(radio)
    radio.stop_director()
    visible = ok(radio.monitor('GET', '/gain-trials/trial-1'))
    chosen = ok(radio.monitor('POST', '/gain-trials/trial-1/choose',
                              {'request_id': 'monitor-1', 'choice': 'b'}))
    radio.stop_monitor()
    radio.start_director()
    return status, visible, chosen


def drive(radio, show):
    first = start(radio, show)
    trial = register(radio, show)
    offered_status, visible, chosen = offline_choice(radio)
    second = ok(radio.broadcast(show, 2, WINDOW_INPUTS[0], REVISION))
    stalled = pending(radio.broadcast(show, 3, WINDOW_INPUTS[1], REVISION))
    framed = radio.director('GET', f'/frames/{show}/3')
    position = ok(radio.director('GET', f'/shows/{show}'))
    radio.restart_monitor()
    verified = ok(radio.director('GET', '/gain-trials/trial-1'))
    final = ok(radio.broadcast(show, 3, WINDOW_INPUTS[1], REVISION))
    replay = ok(radio.broadcast(show, 2, WINDOW_INPUTS[0], REVISION))
    inspector = ok(radio.director('GET', '/gain-trials/trial-1'))
    replay_choice = ok(radio.monitor('POST', '/gain-trials/trial-1/choose',
                                     {'request_id': 'monitor-1', 'choice': 'b'}))
    changed = radio.monitor('POST', '/gain-trials/trial-1/choose',
                            {'request_id': 'monitor-1', 'choice': 'a'})
    return {
        'reference': trial['reference'],
        'first': first['sample'],
        'offer_status': offered_status,
        'offline_reference': visible['reference'],
        'offline_choice': chosen,
        'second': second['sample'],
        'stalled': stalled,
        'stalled_frame_status': framed[0],
        'stalled_next_beat': position['next_beat'],
        'verified_decision': verified['decision'],
        'final': final['sample'],
        'replay_same': replay == second,
        'common_beats': inspector['common_beats'],
        'replay_choice': replay_choice,
        'changed_status': changed[0],
    }


def main():
    with RadioSession() as radio:
        actual = drive(radio, 'sample-show')
    expected = {
        'reference': {**EXPECTED_REFERENCE,
                      'receipt': {'receipt_id': 'air:sample-show:1', 'show': 'sample-show',
                                  'revision': REVISION, 'beat': 1, 'source_id': 'station-id'}},
        'first': 4,
        'offer_status': 503,
        'offline_reference': {**EXPECTED_REFERENCE,
                              'receipt': {'receipt_id': 'air:sample-show:1', 'show': 'sample-show',
                                          'revision': REVISION, 'beat': 1, 'source_id': 'station-id'}},
        'offline_choice': {'kind': 'choose', 'request_id': 'monitor-1', 'choice': 'b'},
        'second': 10,
        'stalled': {'status': 'pending', 'show': 'sample-show', 'beat': 3},
        'stalled_frame_status': 404,
        'stalled_next_beat': 3,
        'verified_decision': {'kind': 'choose', 'request_id': 'monitor-1', 'choice': 'b'},
        'final': 5,
        'replay_same': True,
        'common_beats': [2],
        'replay_choice': {'kind': 'choose', 'request_id': 'monitor-1', 'choice': 'b'},
        'changed_status': 409,
    }
    reference = actual.pop('reference')
    offline_reference = actual.pop('offline_reference')
    if reference != expected['reference'] or offline_reference != expected['offline_reference']:
        raise RuntimeError(f'unexpected reference values: {reference}, {offline_reference}')
    if actual != {key: value for key, value in expected.items()
                  if key not in ('reference', 'offline_reference')}:
        raise RuntimeError(f'unexpected trial walkthrough: {actual}')
    print(json.dumps({'trial': 'sample-show', 'result': {
        'reference': expected['reference'], **actual}}, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
