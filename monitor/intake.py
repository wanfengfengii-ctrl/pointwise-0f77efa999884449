from dataclasses import dataclass
import json

from radio_http import BusinessError, identifier, integer, positive_integer


@dataclass(frozen=True)
class ReceivedPublicFrame:
    origin: str
    sample: int
    receipt: dict

    def acceptance(self):
        return {
            'status': 'accepted',
            'origin': self.origin,
            'show': self.receipt['show'],
            'beat': self.receipt['beat'],
            'receipt_id': self.receipt['receipt_id'],
        }


def create_intake_schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS origins (origin TEXT PRIMARY KEY)')
    db.execute('''CREATE TABLE IF NOT EXISTS received_frames (
        show_id TEXT NOT NULL,
        beat TEXT NOT NULL,
        origin TEXT NOT NULL REFERENCES origins(origin),
        sample TEXT NOT NULL,
        public_receipt TEXT NOT NULL,
        PRIMARY KEY (show_id, beat)
    )''')


def register_origin(db, origin):
    db.execute('INSERT INTO origins VALUES (?) ON CONFLICT(origin) DO NOTHING',
               (identifier(origin, 'origin'),))


def find_received_frame(db, show, beat):
    row = db.execute('''SELECT origin, sample, public_receipt FROM received_frames
        WHERE show_id = ? AND beat = ?''', (show, str(beat))).fetchone()
    if row is None:
        return None
    return ReceivedPublicFrame(row['origin'], int(row['sample']), json.loads(row['public_receipt']))


def _public_receipt(data):
    if not isinstance(data, dict):
        raise BusinessError(400, 'invalid_public_receipt')
    receipt = {field: identifier(data.get(field), field)
               for field in ('receipt_id', 'show', 'revision', 'source_id')}
    receipt['beat'] = positive_integer(data.get('beat'), 'beat')
    return receipt


def accept_public_frame(db, show, beat, payload):
    origin = identifier(payload.get('origin'), 'origin')
    receipt = _public_receipt(payload.get('receipt'))
    sample = integer(payload.get('sample'), 'sample')
    if receipt['show'] != show or receipt['beat'] != beat:
        raise BusinessError(400, 'receipt_path_mismatch', show=show, beat=beat)
    if db.execute('SELECT 1 FROM origins WHERE origin = ?', (origin,)).fetchone() is None:
        raise BusinessError(404, 'unknown_origin', origin=origin)

    frame = ReceivedPublicFrame(origin, sample, receipt)
    prior = find_received_frame(db, show, beat)
    if prior is not None:
        if prior != frame:
            raise BusinessError(409, 'received_frame_conflict', show=show, beat=beat)
        return prior
    db.execute('INSERT INTO received_frames VALUES (?, ?, ?, ?, ?)',
               (show, str(beat), origin, str(sample), json.dumps(receipt)))
    return frame
