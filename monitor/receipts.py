from dataclasses import dataclass
import json


@dataclass(frozen=True)
class ClaimReceipt:
    receipt_id: str
    sequence: int
    request_id: str
    seat: str
    show: str
    beat: int
    origin: str
    sample: int
    public_receipt: dict


def create_receipt_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS claim_receipts (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id TEXT NOT NULL UNIQUE,
        seat TEXT NOT NULL REFERENCES ordinary_seats(seat),
        show_id TEXT NOT NULL,
        beat TEXT NOT NULL,
        origin TEXT NOT NULL REFERENCES origins(origin),
        sample TEXT NOT NULL,
        public_receipt TEXT NOT NULL,
        FOREIGN KEY (show_id, beat) REFERENCES received_frames(show_id, beat)
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS show_claim_order ON claim_receipts (show_id, sequence)')


def _load_receipt(row):
    sequence = row['sequence']
    return ClaimReceipt(f'listen:{sequence}', sequence, row['request_id'], row['seat'],
                        row['show_id'], int(row['beat']), row['origin'], int(row['sample']),
                        json.loads(row['public_receipt']))


def find_receipt(db, request_id):
    row = db.execute('SELECT * FROM claim_receipts WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else _load_receipt(row)


def record_first_delivery(db, request_id, seat, frame):
    original = frame.receipt
    db.execute('''INSERT INTO claim_receipts
        (request_id, seat, show_id, beat, origin, sample, public_receipt)
        VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (request_id, seat, original['show'], str(original['beat']), frame.origin,
         str(frame.sample), json.dumps(original)))
    return find_receipt(db, request_id)


def list_show_receipts(db, show):
    rows = db.execute('SELECT * FROM claim_receipts WHERE show_id = ? ORDER BY sequence', (show,))
    return tuple(_load_receipt(row) for row in rows)
