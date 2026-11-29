from dataclasses import dataclass

from program.rundown import BeatSlot
from radio_http import BusinessError


@dataclass(frozen=True)
class FrozenRevision:
    revision: str
    limit: int
    beats: tuple[BeatSlot, ...]


def list_beat_slots(db, revision):
    rows = db.execute('SELECT beat, source_id FROM beat_slots WHERE revision_id = ? ORDER BY beat',
                      (revision,))
    return tuple(BeatSlot(row['beat'], row['source_id']) for row in rows)


def get_revision(db, revision):
    row = db.execute('SELECT sample_limit FROM revisions WHERE revision_id = ?', (revision,)).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_revision', revision=revision)
    return FrozenRevision(revision, int(row['sample_limit']), list_beat_slots(db, revision))


def get_beat_slot(db, revision, beat):
    row = db.execute('SELECT source_id FROM beat_slots WHERE revision_id = ? AND beat = ?',
                     (revision, str(beat))).fetchone()
    if row is None:
        raise BusinessError(404, 'unknown_beat', revision=revision, beat=beat)
    return BeatSlot(beat, row['source_id'])
