from dataclasses import dataclass
import json

from radio_http import BusinessError, identifier, integer


@dataclass(frozen=True)
class SourceRecord:
    source_id: str
    samples: tuple[int, ...]


def create_source_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sources (
        source_id TEXT PRIMARY KEY,
        samples TEXT NOT NULL
    )''')


def find_source(db, source_id):
    row = db.execute('SELECT samples FROM sources WHERE source_id = ?', (source_id,)).fetchone()
    if row is None:
        return None
    return SourceRecord(source_id, tuple(json.loads(row['samples'])))


def register_source(db, source_id, samples):
    source_id = identifier(source_id, 'source_id')
    if not isinstance(samples, list) or not samples:
        raise BusinessError(400, 'empty_or_invalid_samples')
    record = SourceRecord(source_id, tuple(integer(sample, 'samples') for sample in samples))
    prior = find_source(db, source_id)
    if prior is not None:
        if prior != record:
            raise BusinessError(409, 'source_conflict', source_id=source_id)
        return prior
    db.execute('INSERT INTO sources VALUES (?, ?)', (source_id, json.dumps(record.samples)))
    return record
