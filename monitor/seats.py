from radio_http import BusinessError


def create_seat_schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS ordinary_seats (seat TEXT PRIMARY KEY)')


def seed_ordinary_seats(db):
    db.executemany('INSERT INTO ordinary_seats VALUES (?) ON CONFLICT(seat) DO NOTHING',
                   [('host',), ('line',)])


def require_ordinary_seat(db, seat):
    if db.execute('SELECT 1 FROM ordinary_seats WHERE seat = ?', (seat,)).fetchone() is None:
        raise BusinessError(404, 'unknown_seat', seat=seat)


def list_ordinary_seats(db):
    return tuple(row['seat'] for row in db.execute('SELECT seat FROM ordinary_seats ORDER BY seat'))
