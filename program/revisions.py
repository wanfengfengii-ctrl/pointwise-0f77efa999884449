from radio_http import BusinessError


def create_revision_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS revisions (
        revision_id TEXT PRIMARY KEY,
        sample_limit TEXT NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS beat_slots (
        revision_id TEXT NOT NULL REFERENCES revisions(revision_id),
        beat INTEGER NOT NULL CHECK (beat > 0),
        source_id TEXT NOT NULL REFERENCES sources(source_id),
        PRIMARY KEY (revision_id, beat)
    )''')


def find_revision_id(db, program_id):
    row = db.execute('SELECT revision_id FROM revisions WHERE revision_id = ?', (program_id,)).fetchone()
    return None if row is None else row['revision_id']


def freeze_revision(db, draft):
    revision = draft.program_id
    if find_revision_id(db, revision) is not None:
        raise BusinessError(409, 'revision_exists', revision=revision)
    db.execute('INSERT INTO revisions VALUES (?, ?)', (revision, str(draft.limit)))
    db.executemany('INSERT INTO beat_slots VALUES (?, ?, ?)',
                   ((revision, slot.beat, slot.source_id) for slot in draft.beats))
    return revision
