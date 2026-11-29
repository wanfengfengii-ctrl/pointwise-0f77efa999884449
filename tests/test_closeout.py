from tests.support import RadioTests


class CloseoutTests(RadioTests):
    def finish_beat(self, show, beat, sample):
        frame = self.response(self.radio.broadcast(show, beat, {'mic_a': sample}))
        self.response(self.radio.transfer(show, beat))
        claims = [self.response(self.radio.claim(f'{show}-{seat}-{beat}', seat, show, beat))
                  for seat in ('host', 'line')]
        return frame, claims

    def test_report_separates_unbroadcast_and_unclaimed(self):
        self.response(self.radio.broadcast('workday', 1, {'mic_a': 4}))
        result = self.response(self.radio.report('shift', 'workday'), 202)
        self.assertEqual(result, {'status': 'unsettled', 'report_id': 'shift', 'show': 'workday',
                                  'unbroadcast': [2], 'unclaimed': [
                                      {'beat': 1, 'seat': 'host'}, {'beat': 1, 'seat': 'line'}]})
        self.response(self.radio.director('GET', '/reports/shift'), 404)

    def test_one_seat_does_not_cover_other_seat_and_report_number_can_retry(self):
        self.response(self.radio.broadcast('two-seats', 1, {'mic_a': 4}))
        self.response(self.radio.transfer('two-seats', 1))
        self.response(self.radio.claim('one-host', 'host', 'two-seats', 1))
        remaining = self.response(self.radio.report('shift', 'two-seats'), 202)
        self.assertEqual(remaining['unbroadcast'], [2])
        self.assertEqual(remaining['unclaimed'], [{'beat': 1, 'seat': 'line'}])
        self.finish_beat('two-seats', 2, -5)
        remaining = self.response(self.radio.report('shift', 'two-seats'), 202)
        self.assertEqual(remaining['unbroadcast'], [])
        self.assertEqual(remaining['unclaimed'], [{'beat': 1, 'seat': 'line'}])
        self.response(self.radio.director('GET', '/reports/shift'), 404)
        last = self.response(self.radio.claim('one-line', 'line', 'two-seats', 1))
        report = self.response(self.radio.report('shift', 'two-seats'))
        self.assertEqual(report['status'], 'sealed')
        self.assertEqual(report['claims'][1], last)
        self.assertEqual([(claim['beat'], claim['seat']) for claim in report['claims']],
                         [(1, 'host'), (1, 'line'), (2, 'host'), (2, 'line')])

    def test_sealed_report_preserves_broadcast_and_claims(self):
        first, claims1 = self.finish_beat('night', 1, -13)
        second, claims2 = self.finish_beat('night', 2, 6)
        spare = self.response(self.radio.claim('another-host', 'host', 'night', 1))
        self.assertNotEqual(spare['receipt_id'], claims1[0]['receipt_id'])
        sealed = self.response(self.radio.report('book', 'night'))
        self.assertEqual(sealed['program'], {'revision': 'evening', 'limit': 10, 'beats': [
            {'beat': 1, 'source_id': 'station-id'}, {'beat': 2, 'source_id': 'guest-id'}]})
        self.assertEqual(sealed['frames'], [
            {'sample': -10, 'origin': 'stonebay', 'receipt': first['receipt']},
            {'sample': 6, 'origin': 'stonebay', 'receipt': second['receipt']},
        ])
        self.assertEqual(sealed['claims'], claims1 + claims2)
        self.radio.restart_monitor()
        self.radio.restart_director()
        self.response(self.radio.route('mic_a', 'B', 9))
        newer = self.response(self.radio.claim('later-host', 'host', 'night', 1))
        self.assertEqual(newer['sample'], -10)
        self.assertGreater(newer['sequence'], spare['sequence'])
        self.assertEqual(self.response(self.radio.monitor('GET', '/claims/night-host-1')), claims1[0])
        self.assertEqual(self.response(self.radio.director('GET', '/frames/night/1')), first)
        self.assertEqual(self.response(self.radio.director('GET', '/reports/book')), sealed)
        self.assertEqual(self.response(self.radio.report('book', 'night')), sealed)
        error = self.response(self.radio.report('book', 'different'), 409)
        self.assertEqual(error['error'], 'report_show_conflict')
        self.assertEqual(self.response(self.radio.director('GET', '/reports/book')), sealed)

    def test_report_does_not_use_claims_for_different_public_evidence(self):
        frame = self.response(self.radio.broadcast('mismatch', 1, {'mic_a': 4}))
        received = {'origin': 'stonebay', 'sample': 4,
                    'receipt': {**frame['receipt'], 'source_id': 'guest-id'}}
        self.response(self.radio.monitor('PUT', '/monitor/frames/mismatch/1', received))
        for seat in ('host', 'line'):
            claim = self.response(self.radio.claim(f'bad-{seat}', seat, 'mismatch', 1))
            self.assertEqual(claim['public_receipt']['source_id'], 'guest-id')
        self.finish_beat('mismatch', 2, 3)
        report = self.response(self.radio.report('unmatched', 'mismatch'), 202)
        self.assertEqual(report['unbroadcast'], [])
        self.assertEqual(report['unclaimed'], [{'beat': 1, 'seat': 'host'}, {'beat': 1, 'seat': 'line'}])
        self.response(self.radio.director('GET', '/reports/unmatched'), 404)

    def test_unknown_history_and_show(self):
        error = self.response(self.radio.director('GET', '/reports/never-sealed'), 404)
        self.assertEqual(error['error'], 'unknown_report')
        error = self.response(self.radio.report('reuse', 'unknown'), 404)
        self.assertEqual(error['error'], 'unknown_show')
        for beat in (1, 2):
            self.finish_beat('known', beat, beat)
        self.assertEqual(self.response(self.radio.report('reuse', 'known'))['status'], 'sealed')
