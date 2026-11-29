from dataclasses import asdict, dataclass
import json

from air.inputs import CapturedInput, capture_inputs, normalize_inputs
from air.mix import mix_contributions
from air.shows import advance_show, find_show, open_show, require_next_beat
from air.trials import (
    PendingVerification, decision_gain, find_trial_for_beat, record_common_beat,
    retuned_routes, tier_value)
from program.lookup import get_beat_slot, get_revision
from radio_http import BusinessError


@dataclass(frozen=True)
class PublicReceipt:
    receipt_id: str
    show: str
    revision: str
    beat: int
    source_id: str


@dataclass(frozen=True)
class AirFrame:
    receipt: PublicReceipt
    inputs: dict[str, int]
    routes: tuple[CapturedInput, ...]
    sample: int


def create_frame_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS air_frames (
        show_id TEXT NOT NULL,
        revision_id TEXT NOT NULL,
        beat INTEGER NOT NULL,
        contents TEXT NOT NULL,
        PRIMARY KEY (show_id, beat),
        FOREIGN KEY (show_id, revision_id) REFERENCES shows(show_id, revision_id),
        FOREIGN KEY (revision_id, beat) REFERENCES beat_slots(revision_id, beat)
    )''')


def _load_frame(row):
    data = json.loads(row['contents'])
    return AirFrame(PublicReceipt(**data['receipt']), data['inputs'],
                    tuple(CapturedInput(**route) for route in data['routes']), data['sample'])


def find_frame(db, show, beat):
    row = db.execute('SELECT contents FROM air_frames WHERE show_id = ? AND beat = ?',
                     (show, str(beat))).fetchone()
    return None if row is None else _load_frame(row)


def list_show_frames(db, show):
    rows = db.execute('SELECT contents FROM air_frames WHERE show_id = ? ORDER BY beat', (show,))
    return tuple(_load_frame(row) for row in rows)


def accept_frame(db, show, revision, beat, inputs):
    inputs = normalize_inputs(inputs)
    prior = find_frame(db, show, beat)
    if prior is not None:
        if prior.receipt.revision != revision or prior.inputs != inputs:
            raise BusinessError(409, 'frame_request_conflict', show=show, beat=beat)
        return prior

    state = find_show(db, show)
    require_next_beat(state, revision, beat)
    program = get_revision(db, revision)
    slot = get_beat_slot(db, revision, beat)
    routes = capture_inputs(db, inputs)
    trial = find_trial_for_beat(db, show, beat)
    common = False
    if trial is not None and trial.revision == revision:
        if trial.decision is not None:
            gain = decision_gain(trial, trial.decision)
            routes = retuned_routes(routes, trial.port, gain)
        else:
            sample_a = tier_value(routes, trial.port, trial.gain_a, program.limit)
            sample_b = tier_value(routes, trial.port, trial.gain_b, program.limit)
            if sample_a != sample_b:
                return PendingVerification(show, beat, trial.trial_id)
            routes = retuned_routes(routes, trial.port, trial.gain_a)
            common = True
    sample = mix_contributions((route.contribution for route in routes), program.limit)
    receipt = PublicReceipt(f'air:{show}:{beat}', show, revision, beat, slot.source_id)
    frame = AirFrame(receipt, inputs, routes, sample)

    if state is None:
        open_show(db, show, revision)
    db.execute('INSERT INTO air_frames VALUES (?, ?, ?, ?)',
               (show, revision, beat, json.dumps(asdict(frame))))
    if common:
        record_common_beat(db, trial.trial_id, beat)
    advance_show(db, show, beat)
    return frame
