from dataclasses import dataclass

from radio_http import BusinessError


@dataclass(frozen=True)
class ShowState:
    show: str
    revision: str
    next_beat: int


def create_show_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS shows (
        show_id TEXT PRIMARY KEY,
        revision_id TEXT NOT NULL REFERENCES revisions(revision_id),
        next_beat INTEGER NOT NULL CHECK (next_beat > 0),
        UNIQUE (show_id, revision_id)
    )''')


def find_show(db, show):
    row = db.execute('SELECT revision_id, next_beat FROM shows WHERE show_id = ?', (show,)).fetchone()
    return None if row is None else ShowState(show, row['revision_id'], row['next_beat'])


def require_next_beat(state, revision, beat):
    if state is not None and state.revision != revision:
        raise BusinessError(409, 'show_revision_conflict', revision=state.revision)
    expected = 1 if state is None else state.next_beat
    if beat != expected:
        raise BusinessError(409, 'wrong_beat', expected=expected)


def open_show(db, show, revision):
    db.execute('INSERT INTO shows VALUES (?, ?, 1)', (show, revision))


def advance_show(db, show, beat):
    cursor = db.execute('UPDATE shows SET next_beat = ? WHERE show_id = ? AND next_beat = ?',
                        (beat + 1, show, beat))
    if cursor.rowcount != 1:
        raise BusinessError(409, 'show_position_changed', show=show)
