"""Monitor-side receipt of gain trials and offline tier choice."""
from dataclasses import dataclass
import json

from radio_http import BusinessError, identifier, integer, positive_integer


@dataclass(frozen=True)
class TrialOffer:
    trial_id: str
    show: str
    port: str
    gain_a: int
    gain_b: int
    revision: str
    first_beat: int
    last_beat: int
    reference: dict

    def frozen(self):
        return {
            'trial_id': self.trial_id, 'show': self.show, 'port': self.port,
            'gain_a': self.gain_a, 'gain_b': self.gain_b, 'revision': self.revision,
            'first_beat': self.first_beat, 'last_beat': self.last_beat,
            'reference': self.reference,
        }


def create_trial_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS gain_trial_offers (
        trial_id TEXT PRIMARY KEY,
        contents TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS gain_trial_decisions (
        trial_id TEXT PRIMARY KEY,
        decision TEXT NOT NULL
    )''')


def _receipt(data):
    if not isinstance(data, dict):
        raise BusinessError(400, 'invalid_reference')
    receipt = {field: identifier(data.get(field), field)
               for field in ('receipt_id', 'show', 'revision', 'source_id')}
    receipt['beat'] = positive_integer(data.get('beat'), 'beat')
    return receipt


def _reference(data):
    if not isinstance(data, dict):
        raise BusinessError(400, 'invalid_reference')
    return {
        'receipt': _receipt(data.get('receipt')),
        'sample_a': integer(data.get('sample_a'), 'sample_a'),
        'sample_b': integer(data.get('sample_b'), 'sample_b'),
    }


def normalize_offer(payload):
    if not isinstance(payload, dict):
        raise BusinessError(400, 'expected_object')
    trial_id = identifier(payload.get('trial_id'), 'trial_id')
    offer = TrialOffer(
        trial_id,
        identifier(payload.get('show'), 'show'),
        identifier(payload.get('port'), 'port'),
        integer(payload.get('gain_a'), 'gain_a'),
        integer(payload.get('gain_b'), 'gain_b'),
        identifier(payload.get('revision'), 'revision'),
        positive_integer(payload.get('first_beat'), 'first_beat'),
        positive_integer(payload.get('last_beat'), 'last_beat'),
        _reference(payload.get('reference')))
    if offer.last_beat != offer.first_beat + 1:
        raise BusinessError(400, 'invalid_window')
    return offer


def find_offer(db, trial_id):
    row = db.execute('SELECT contents FROM gain_trial_offers WHERE trial_id = ?',
                     (trial_id,)).fetchone()
    return None if row is None else TrialOffer(**json.loads(row['contents']))


def find_decision(db, trial_id):
    row = db.execute('SELECT decision FROM gain_trial_decisions WHERE trial_id = ?',
                     (trial_id,)).fetchone()
    return None if row is None else json.loads(row['decision'])


def accept_offer(db, trial_id, payload):
    offer = normalize_offer({**payload, 'trial_id': payload.get('trial_id', trial_id)})
    if offer.trial_id != trial_id:
        raise BusinessError(400, 'trial_path_mismatch', trial_id=trial_id)
    contents = json.dumps(offer.__dict__, sort_keys=True)
    row = db.execute('SELECT contents FROM gain_trial_offers WHERE trial_id = ?',
                     (trial_id,)).fetchone()
    if row is not None:
        if row['contents'] != contents:
            raise BusinessError(409, 'trial_offer_conflict', trial_id=trial_id)
        return offer
    db.execute('INSERT INTO gain_trial_offers VALUES (?, ?)', (trial_id, contents))
    return offer


def _record_decision(db, trial_id, decision):
    db.execute('INSERT INTO gain_trial_decisions VALUES (?, ?)',
               (trial_id, json.dumps(decision, sort_keys=True)))
    return decision


def choose_tier(db, trial_id, request_id, choice):
    trial_id = identifier(trial_id, 'trial_id')
    request_id = identifier(request_id, 'request_id')
    if choice not in ('a', 'b'):
        raise BusinessError(400, 'invalid_choice', choice=choice)

    prior = find_decision(db, trial_id)
    if prior is not None:
        if prior.get('kind') == 'choose':
            if prior.get('request_id') == request_id and prior.get('choice') == choice:
                return prior
            raise BusinessError(409, 'trial_already_decided', trial_id=trial_id)
        raise BusinessError(409, 'trial_already_decided', trial_id=trial_id)

    if find_offer(db, trial_id) is None:
        raise BusinessError(404, 'unknown_trial', trial_id=trial_id)
    decision = {'kind': 'choose', 'request_id': request_id, 'choice': choice}
    return _record_decision(db, trial_id, decision)


def read_trial(db, trial_id):
    offer = find_offer(db, trial_id)
    if offer is None:
        raise BusinessError(404, 'unknown_trial', trial_id=trial_id)
    payload = offer.frozen()
    payload['decision'] = find_decision(db, trial_id)
    return payload
