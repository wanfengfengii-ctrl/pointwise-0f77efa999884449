"""Two-beat gain trial data shared by the director broadcast path."""
from dataclasses import dataclass
import json

from air.inputs import CapturedInput
from air.mix import clip_sample
from desk.gain import apply_gain


@dataclass(frozen=True)
class GainTrial:
    trial_id: str
    show: str
    revision: str
    port: str
    gain_a: int
    gain_b: int
    first_beat: int
    last_beat: int
    reference: dict
    offered: bool
    decision: dict | None
    common_beats: tuple[int, ...]

    def frozen(self):
        return {
            'trial_id': self.trial_id,
            'show': self.show,
            'port': self.port,
            'gain_a': self.gain_a,
            'gain_b': self.gain_b,
            'revision': self.revision,
            'first_beat': self.first_beat,
            'last_beat': self.last_beat,
            'reference': self.reference,
        }


@dataclass(frozen=True)
class PendingVerification:
    """A window beat whose two tiers differ and no terminal choice is verified."""

    show: str
    beat: int
    trial_id: str

    def payload(self):
        return {'status': 'pending', 'show': self.show, 'beat': self.beat}


def create_trial_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS gain_trials (
        trial_id TEXT PRIMARY KEY,
        show_id TEXT NOT NULL UNIQUE,
        revision_id TEXT NOT NULL,
        port TEXT NOT NULL,
        gain_a TEXT NOT NULL,
        gain_b TEXT NOT NULL,
        first_beat INTEGER NOT NULL,
        last_beat INTEGER NOT NULL,
        reference TEXT NOT NULL,
        offered TEXT NOT NULL,
        decision TEXT,
        common_beats TEXT NOT NULL
    )''')


def _load_trial(row):
    return GainTrial(
        row['trial_id'], row['show_id'], row['revision_id'], row['port'],
        int(row['gain_a']), int(row['gain_b']), int(row['first_beat']), int(row['last_beat']),
        json.loads(row['reference']), row['offered'] == '1',
        None if row['decision'] is None else json.loads(row['decision']),
        tuple(json.loads(row['common_beats'])))


def find_trial(db, trial_id):
    row = db.execute('SELECT * FROM gain_trials WHERE trial_id = ?', (trial_id,)).fetchone()
    return None if row is None else _load_trial(row)


def find_show_trial(db, show):
    row = db.execute('SELECT * FROM gain_trials WHERE show_id = ?', (show,)).fetchone()
    return None if row is None else _load_trial(row)


def find_trial_for_beat(db, show, beat):
    row = db.execute('''SELECT * FROM gain_trials
        WHERE show_id = ? AND first_beat <= ? AND last_beat >= ?''', (show, beat, beat)).fetchone()
    return None if row is None else _load_trial(row)


def insert_trial(db, trial):
    db.execute('''INSERT INTO gain_trials
        (trial_id, show_id, revision_id, port, gain_a, gain_b, first_beat, last_beat,
         reference, offered, decision, common_beats)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (trial.trial_id, trial.show, trial.revision, trial.port, str(trial.gain_a),
         str(trial.gain_b), trial.first_beat, trial.last_beat, json.dumps(trial.reference),
         '1' if trial.offered else '0',
         None if trial.decision is None else json.dumps(trial.decision),
         json.dumps(list(trial.common_beats))))


def save_offered(db, trial_id):
    db.execute('UPDATE gain_trials SET offered = ? WHERE trial_id = ?', ('1', trial_id))


def save_decision(db, trial_id, decision):
    db.execute('UPDATE gain_trials SET decision = ? WHERE trial_id = ?',
               (json.dumps(decision), trial_id))


def record_common_beat(db, trial_id, beat):
    trial = find_trial(db, trial_id)
    if trial is None or beat in trial.common_beats:
        return
    beats = sorted((*trial.common_beats, beat))
    db.execute('UPDATE gain_trials SET common_beats = ? WHERE trial_id = ?',
               (json.dumps(beats), trial_id))


def tier_value(routes, port, gain, limit):
    """Mix one tier using the same captured routes, replacing only ``port``'s gain."""
    total = sum(
        route.input_sample * gain if route.port == port else route.contribution
        for route in routes)
    return clip_sample(total, limit)


def retuned_routes(routes, port, gain):
    return tuple(
        CapturedInput(route.port, route.person, gain, route.input_sample,
                      apply_gain(route.input_sample, gain))
        if route.port == port else route
        for route in routes)


def decision_gain(trial, decision):
    choice = decision.get('choice') if isinstance(decision, dict) else None
    return trial.gain_a if choice == 'a' else trial.gain_b
