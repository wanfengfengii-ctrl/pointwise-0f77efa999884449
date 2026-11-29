from contextlib import contextmanager
from pathlib import Path
import sqlite3


def open_store(path, *, readonly=False):
    target = str(path)
    if readonly:
        target = f'{Path(path).resolve().as_uri()}?mode=ro'
    db = sqlite3.connect(target, uri=readonly, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def transaction(opener, path, *, write):
    db = opener(path, readonly=not write)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
    finally:
        db.close()
