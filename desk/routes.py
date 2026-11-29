from dataclasses import dataclass

from desk.gain import validate_gain
from desk.people import has_person, has_port
from radio_http import BusinessError, identifier


@dataclass(frozen=True)
class DeskRoute:
    port: str
    person: str
    gain: int


def create_route_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS routes (
        port TEXT PRIMARY KEY REFERENCES ports(port),
        person TEXT NOT NULL REFERENCES people(person),
        gain TEXT NOT NULL
    )''')


def set_route(db, port, person, gain):
    port = identifier(port, 'port')
    person = identifier(person, 'person')
    gain = validate_gain(gain)
    if not has_port(db, port):
        raise BusinessError(404, 'unknown_port', port=port)
    if not has_person(db, person):
        raise BusinessError(404, 'unknown_person', person=person)
    db.execute('''INSERT INTO routes VALUES (?, ?, ?)
        ON CONFLICT(port) DO UPDATE SET person = excluded.person, gain = excluded.gain''',
        (port, person, str(gain)))
    return DeskRoute(port, person, gain)


def list_active_routes(db):
    return tuple(DeskRoute(row['port'], row['person'], int(row['gain']))
                 for row in db.execute('SELECT port, person, gain FROM routes ORDER BY port'))


def seed_routes(db, examples):
    configured = {route.port for route in list_active_routes(db)}
    for route in examples:
        if route['port'] not in configured:
            set_route(db, route['port'], route['person'], route['gain'])
