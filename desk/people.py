def create_registry_schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS people (person TEXT PRIMARY KEY)')
    db.execute('CREATE TABLE IF NOT EXISTS ports (port TEXT PRIMARY KEY)')


def seed_people(db, people):
    db.executemany('INSERT INTO people VALUES (?) ON CONFLICT(person) DO NOTHING',
                   ((person,) for person in people))


def seed_ports(db, ports):
    db.executemany('INSERT INTO ports VALUES (?) ON CONFLICT(port) DO NOTHING',
                   ((port,) for port in ports))


def has_person(db, person):
    return db.execute('SELECT 1 FROM people WHERE person = ?', (person,)).fetchone() is not None


def has_port(db, port):
    return db.execute('SELECT 1 FROM ports WHERE port = ?', (port,)).fetchone() is not None
