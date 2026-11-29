from air.store import director_read
from tests.support import REVISION, RadioTests, print_scenario, samples


class PreparationTests(RadioTests):
    def preview(self, inputs, beat=1):
        return self.radio.director('POST', '/preview',
                                   {'revision': REVISION, 'beat': beat, 'inputs': inputs})

    def test_preview_mixes_without_advancing(self):
        self.response(self.radio.route('mic_a', 'A', 2))
        inputs = samples()['inputs']['opening']
        mixed = self.response(self.preview(inputs))
        self.assertEqual(mixed['sample'], 10)
        self.assertEqual(mixed['source_id'], 'station-id')
        self.assertEqual(mixed['routes'], [
            {'port': 'line_b', 'person': 'B', 'gain': 1, 'input_sample': 5, 'contribution': 5},
            {'port': 'mic_a', 'person': 'A', 'gain': 2, 'input_sample': 4, 'contribution': 8},
        ])
        self.response(self.radio.director('GET', '/shows/prepared'), 404)
        self.response(self.radio.director('GET', '/frames/prepared/1'), 404)
        frame = self.response(self.radio.broadcast('prepared', 1, inputs))
        self.assertEqual(frame['sample'], 10)
        self.assertEqual(frame['receipt']['source_id'], 'station-id')
        self.assertEqual(self.response(self.radio.director('GET', '/shows/prepared'))['next_beat'], 2)

    def test_unknown_source_leaves_revision_available(self):
        pending = {'program_id': 'ordered', 'source_ids': ['station-id', 'unknown'], 'limit': 10}
        rejected = self.response(self.radio.director('POST', '/programs', pending), 404)
        self.assertEqual(rejected, {'error': 'unknown_source', 'source_id': 'unknown', 'beat': 2})
        self.response(self.radio.director('GET', '/programs/ordered'), 404)
        with director_read(self.radio.director_db) as db:
            self.assertEqual(db.execute('SELECT beat FROM beat_slots WHERE revision_id = ?',
                                        ('ordered',)).fetchall(), [])
        valid = {**pending, 'source_ids': ['guest-id', 'station-id', 'guest-id']}
        frozen = self.response(self.radio.director('POST', '/programs', valid))
        self.assertEqual(frozen, {'revision': 'ordered', 'limit': 10, 'beats': [
            {'beat': 1, 'source_id': 'guest-id'}, {'beat': 2, 'source_id': 'station-id'},
            {'beat': 3, 'source_id': 'guest-id'},
        ]})
        self.assertEqual(self.response(self.radio.director('GET', '/programs/ordered')), frozen)

    def test_source_conflict_preserves_first_samples(self):
        source = {'source_id': 'field', 'samples': [7, -3, 0]}
        self.assertEqual(self.response(self.radio.director('POST', '/sources', source)), source)
        self.assertEqual(self.response(self.radio.director('POST', '/sources', source)), source)
        error = self.response(self.radio.director('POST', '/sources', {**source, 'samples': [7, 0, -3]}), 409)
        self.assertEqual(error['error'], 'source_conflict')
        self.assertEqual(self.response(self.radio.director('GET', '/sources/field')), source)
        program = self.response(self.radio.director('POST', '/programs',
                                                   {'program_id': 'field-ed', 'source_ids': ['field'], 'limit': 7}))
        self.assertEqual(program['beats'], [{'beat': 1, 'source_id': 'field'}])
        for value in ([], [True], [None], [1.5], ['1']):
            with self.subTest(value=value):
                self.response(self.radio.director('POST', '/sources', {'source_id': 'bad', 'samples': value}), 400)
        self.response(self.radio.director('GET', '/sources/bad'), 404)

    def test_invalid_program_does_not_freeze(self):
        for refs, limit in (([], 10), (['station-id'], 0), (['station-id'], True)):
            with self.subTest(source_ids=refs, limit=limit):
                self.response(self.radio.director('POST', '/programs',
                                                  {'program_id': 'invalid', 'source_ids': refs, 'limit': limit}), 400)
                self.response(self.radio.director('GET', '/programs/invalid'), 404)

    def test_seed_preserves_existing_business_state(self):
        self.response(self.radio.route('mic_a', 'A', 2))
        self.response(self.radio.director('POST', '/sources', {'source_id': 'field', 'samples': [4, -5]}))
        created = self.response(self.radio.director('POST', '/programs',
                                                   {'program_id': 'field-ed', 'source_ids': ['field'], 'limit': 4}))
        seeded = self.response(self.radio.director('GET', '/programs/evening'))
        inputs = {'mic_a': 4, 'line_b': -5}
        self.assertEqual(self.response(self.preview(inputs))['sample'], 3)
        self.radio.restart_director()
        self.radio.restart_director()
        self.assertEqual(self.response(self.preview(inputs))['sample'], 3)
        self.assertEqual(self.response(self.radio.director('GET', '/programs/field-ed')), created)
        self.assertEqual(self.response(self.radio.director('GET', '/programs/evening')), seeded)
        with director_read(self.radio.director_db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM sources').fetchone()[0], 3)
            self.assertEqual(db.execute('SELECT count(*) FROM revisions').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT count(*) FROM beat_slots').fetchone()[0], 3)
            self.assertEqual(db.execute('SELECT count(*) FROM routes').fetchone()[0], 3)

    def test_seed_uses_preexisting_material_when_filling_missing_program(self):
        from air.store import director_write
        from desk.service import initialize_director
        from program.sources import create_source_schema, register_source

        path = self.radio.director_db.with_name('prepared.sqlite3')
        with director_write(path) as db:
            create_source_schema(db)
            register_source(db, 'station-id', [-17, 0, 22])
        initialize_director(path)
        initialize_director(path)
        with director_read(path) as db:
            from program.lookup import get_revision
            from program.sources import find_source

            self.assertEqual(find_source(db, 'station-id').samples, (-17, 0, 22))
            self.assertEqual([slot.source_id for slot in get_revision(db, REVISION).beats],
                             ['station-id', 'guest-id'])

    def test_route_requires_registered_person_and_port(self):
        before = self.response(self.radio.director('GET', '/routes'))
        for port, person, gain, status, code in (
            ('absent', 'A', 1, 404, 'unknown_port'),
            ('mic_a', 'C', 1, 404, 'unknown_person'),
            ('mic_a', 'A', False, 400, 'invalid_integer'),
        ):
            with self.subTest(code=code):
                self.assertEqual(self.response(self.radio.route(port, person, gain), status)['error'], code)
        self.assertEqual(self.response(self.radio.director('GET', '/routes')), before)
        self.response(self.radio.route('spare', 'B', -2))
        result = self.response(self.preview({'spare': 4, 'unregistered': 6}))
        self.assertEqual(result['sample'], -8)
        self.assertEqual([route['port'] for route in result['routes']], ['spare'])

    def test_signed_cancellation_clips_only_after_sum(self):
        # backup_a sorts ahead of line_b. Its contribution exceeds the limit before cancellation.
        self.response(self.radio.route('backup_a', 'A', 2))
        inputs = {'backup_a': 8, 'line_b': -9}
        expected = {'sample': 7, 'contributions': [16, -9]}
        for mapping in (inputs, dict(reversed(list(inputs.items())))):
            result = self.response(self.preview(mapping))
            actual = {'sample': result['sample'], 'contributions': [r['contribution'] for r in result['routes']]}
            self.assertEqual(actual, expected)
        frame = self.response(self.radio.broadcast('signed', 1, inputs))
        self.response(self.radio.transfer('signed', 1))
        claim = self.response(self.radio.claim('signed-host', 'host', 'signed', 1))
        downstream_actual = {'sample': claim['sample'], 'receipt_id': claim['public_receipt']['receipt_id']}
        downstream_expected = {'sample': 7, 'receipt_id': 'air:signed:1'}
        self.assertEqual(frame['sample'], 7)
        self.assertEqual(claim['public_receipt'], frame['receipt'])
        self.assertEqual(downstream_actual, downstream_expected)
        print_scenario('preview.signed_cancellation', {'inputs': inputs, 'gain_a': 2, 'limit': 10},
                       expected, actual, downstream_expected, downstream_actual,
                       ['air/inputs.py', 'air/mix.py', 'desk/preview.py', 'air/frames.py',
                        'air/transfer.py', 'monitor/claims.py'], '16 + (-9) = 7 before the final limit.')

    def test_zero_counts_as_input_and_missing_effective_route_is_rejected(self):
        self.response(self.radio.route('mic_a', 'A', 0))
        result = self.response(self.preview({'mic_a': 7, 'line_b': 0, 'spare': 9}))
        self.assertEqual(result['sample'], 0)
        self.assertEqual([(route['port'], route['contribution']) for route in result['routes']],
                         [('line_b', 0), ('mic_a', 0)])
        for inputs in ({}, {'spare': 6}, {'unknown': 4}, {'mic_a': None}, {'mic_a': True},
                       {'line_b': 4, 'unknown': 2.5}, ['mic_a']):
            with self.subTest(inputs=inputs):
                self.response(self.preview(inputs), 400)
        self.assertEqual(self.response(self.preview({'mic_a': -7}))['sample'], 0)

    def test_invalid_beat_cannot_preview(self):
        inputs = {'mic_a': 4}
        self.assertEqual(self.response(self.preview(inputs, 3), 404)['error'], 'unknown_beat')
        self.response(self.preview(inputs, 0), 400)
        self.response(self.preview(inputs, True), 400)
