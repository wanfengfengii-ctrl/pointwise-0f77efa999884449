from tests.support import RadioTests, samples


REVISION = 'sample-show-edition'
WINDOW_INPUTS = ({"mic_a": 8, "line_b": 4}, {"mic_a": 4, "line_b": -3})


class GainTrialTests(RadioTests):
    def open_show(self, show='sample-show'):
        revision = f'{show}-edition'
        self.response(self.radio.route('mic_a', 'A', 1))
        self.response(self.radio.route('line_b', 'B', 1))
        self.response(self.radio.director('POST', '/programs', {
            'program_id': revision,
            'source_ids': ['station-id', 'guest-id', 'station-id'],
            'limit': 10,
        }))
        opening = self.response(self.radio.broadcast(show, 1, {'mic_a': 4, 'line_b': 0}, revision))
        return revision, show, opening

    def register(self, show='sample-show', trial_id='trial-1', gain_a=1, gain_b=2, port='mic_a'):
        return self.radio.director('POST', '/gain-trials', {
            'trial_id': trial_id, 'show': show, 'port': port,
            'gain_a': gain_a, 'gain_b': gain_b,
        })

    def test_reference_uses_last_aired_beat_and_replace_only_named_port(self):
        revision, show, opening = self.open_show()
        trial = self.response(self.register())
        self.assertEqual(trial['reference']['receipt'], opening['receipt'])
        self.assertEqual((trial['reference']['sample_a'], trial['reference']['sample_b']), (4, 8))
        self.assertEqual((trial['first_beat'], trial['last_beat'], trial['revision']), (2, 3, revision))
        self.request_against_other_port()
        duplicate = self.response(self.register())
        self.assertEqual(duplicate, trial)
        self.response(self.register(gain_a=2), 409)
        self.response(self.register(trial_id='trial-2'), 409)
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/trial-1')), {
            **trial, 'decision': None, 'common_beats': []})
        self.response(self.radio.director('GET', '/gain-trials/unknown'), 404)

    def request_against_other_port(self):
        self.response(self.radio.director('POST', '/gain-trials', {
            'trial_id': 'trial-1', 'show': 'sample-show', 'port': 'line_b',
            'gain_a': 1, 'gain_b': 2}), 409)

    def test_unavailable_window_is_rejected(self):
        revision = 'short-edition'
        self.response(self.radio.route('mic_a', 'A', 1))
        self.response(self.radio.director('POST', '/programs', {
            'program_id': revision, 'source_ids': ['station-id', 'guest-id'], 'limit': 10}))
        self.response(self.radio.broadcast('short', 1, {'mic_a': 4}, revision))
        self.response(self.radio.broadcast('short', 2, {'mic_a': 5}, revision))
        error = self.response(self.register(show='short'), 409)
        self.assertEqual(error['error'], 'insufficient_beats')

    def test_common_value_air_play_and_divergent_beat_need_verification(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', f'/gain-trials/trial-1/offer', {}))
        second = self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        self.assertEqual(second['sample'], 10)
        pending = self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision), 202)
        self.assertEqual(pending, {'status': 'pending', 'show': show, 'beat': 3})
        self.response(self.radio.director('GET', f'/frames/{show}/3'), 404)
        self.assertEqual(self.response(self.radio.director('GET', f'/shows/{show}'))['next_beat'], 3)
        query = self.response(self.radio.director('GET', '/gain-trials/trial-1'))
        self.assertEqual(query['common_beats'], [2])
        self.assertIsNone(query['decision'])
        self.assertEqual(self.response(self.radio.director('GET', f'/frames/{show}/2'))['sample'], 10)

    def test_monitor_choice_persists_offline_and_conflict_rules(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        self.radio.stop_director()
        visible = self.response(self.radio.monitor('GET', '/gain-trials/trial-1'))
        self.assertEqual(visible['reference']['sample_b'], 8)
        chosen = self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                                  {'request_id': 'monitor-1', 'choice': 'b'}))
        self.assertEqual(chosen, {'kind': 'choose', 'request_id': 'monitor-1', 'choice': 'b'})
        same = self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                                {'request_id': 'monitor-1', 'choice': 'b'}))
        self.assertEqual(same, chosen)
        self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                         {'request_id': 'monitor-1', 'choice': 'a'}), 409)
        self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                         {'request_id': 'monitor-2', 'choice': 'b'}), 409)
        self.response(self.radio.monitor('POST', '/gain-trials/unknown/choose',
                                         {'request_id': 'monitor-1', 'choice': 'b'}), 404)
        self.radio.restart_monitor()
        self.assertEqual(self.response(self.radio.monitor('GET', '/gain-trials/trial-1'))['decision'],
                         chosen)
        self.radio.restart_director()
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/trial-1'))['decision'],
                         chosen)

    def test_withdraw_cutoff_blocks_late_choice_and_air_plays_tier_a(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        withdrawn = self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}))
        self.assertEqual(withdrawn, {'kind': 'withdraw', 'choice': 'a'})
        self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}))
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}), 409)
        third = self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        self.assertEqual(third['sample'], 10)
        final = self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision))
        self.assertEqual(final['sample'], 1)
        self.assertEqual(self.response(self.radio.director('GET', f'/frames/{show}/3'))['sample'], 1)

    def test_withdrawn_trial_rejects_late_choice_and_keeps_tier_a(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        withdrawn = self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}))
        self.assertEqual(withdrawn, {'kind': 'withdraw', 'choice': 'a'})
        self.radio.restart_monitor()
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}), 409)
        self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        final = self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision))
        self.assertEqual(final['sample'], 1)
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/trial-1'))['decision'],
                         withdrawn)

    def test_offered_after_lost_reply_cannot_withdraw_but_can_choose(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        self.radio.stop_director()
        self.radio.restart_director()
        error = self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}), 409)
        self.assertEqual(error['error'], 'trial_offered')
        chosen = self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                                  {'request_id': 'monitor-1', 'choice': 'b'}))
        self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        final = self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision))
        self.assertEqual(final['sample'], 5)
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/trial-1'))['decision'],
                         chosen)

    def test_lost_choice_reply_survives_restart_and_blocks_withdraw(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        hold = self.radio.hold
        hold.arm('POST', '/gain-trials/trial-1/choose')
        from concurrent.futures import ThreadPoolExecutor
        from http.client import RemoteDisconnected

        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.radio.monitor, 'POST', '/gain-trials/trial-1/choose',
                                  {'request_id': 'monitor-1', 'choice': 'b'})
            try:
                self.assertTrue(hold.arrived.wait(5))
            finally:
                hold.release.set()
            with self.assertRaises(RemoteDisconnected):
                request.result(timeout=5)
        self.radio.restart_monitor()
        replayed = self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                                    {'request_id': 'monitor-1', 'choice': 'b'}))
        self.assertEqual(replayed, {'kind': 'choose', 'request_id': 'monitor-1', 'choice': 'b'})
        error = self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}), 409)
        self.assertEqual(error['error'], 'trial_decided')

    def test_reference_uses_frozen_routes_not_later_route_changes(self):
        revision, show, _ = self.open_show()
        self.response(self.radio.route('mic_a', 'A', 5))
        trial = self.response(self.register())
        self.assertEqual((trial['reference']['sample_a'], trial['reference']['sample_b']), (4, 8))

    def test_same_number_after_window_advance_replays_frozen_window(self):
        revision, show, _ = self.open_show()
        trial = self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}))
        self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision))
        self.assertEqual(self.response(self.register()), trial)
        self.response(self.radio.director('POST', '/gain-trials', {
            'trial_id': 'trial-2', 'show': show, 'port': 'mic_a',
            'gain_a': 1, 'gain_b': 3}), 409)

    def test_port_absent_from_window_beat_keeps_both_tiers_equal(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        second = self.response(self.radio.broadcast(show, 2, {'line_b': 4}, revision))
        self.assertEqual(second['sample'], 4)
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/trial-1'))['common_beats'],
                         [2])

    def test_negative_tier_gain_is_accepted(self):
        revision, show, _ = self.open_show()
        trial = self.response(self.register(gain_a=-1, gain_b=-2))
        self.assertEqual((trial['reference']['sample_a'], trial['reference']['sample_b']), (-4, -8))

    def test_common_window_can_close_out_after_both_seats_claim(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        self.response(self.radio.transfer(show, 1))
        for seat in ('host', 'line'):
            self.response(self.radio.claim(f'{show}-{seat}-1', seat, show, 1))
        for beat, inputs in ((2, {'line_b': 4}), (3, {'line_b': -3})):
            frame = self.response(self.radio.broadcast(show, beat, inputs, revision))
            self.response(self.radio.transfer(show, beat))
            for seat in ('host', 'line'):
                self.response(self.radio.claim(f'{show}-{seat}-{beat}', seat, show, beat))
        self.assertEqual(self.response(self.radio.director('GET', f'/frames/{show}/2'))['sample'], 4)
        report = self.response(self.radio.report('trial-close', show))
        self.assertEqual(report['status'], 'sealed')
        self.assertEqual([frame['sample'] for frame in report['frames']], [4, 4, -3])
        self.assertEqual(self.response(self.radio.director('GET', '/reports/trial-close')), report)

    def test_divergent_beat_keeps_report_pending(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision), 202)
        result = self.response(self.radio.report('stalled-close', show), 202)
        self.assertEqual(result['unbroadcast'], [3])
        self.response(self.radio.director('GET', '/reports/stalled-close'), 404)

    def test_offer_cutoff_rejects_withdraw_and_choice_wins(self):
        revision, show, _ = self.open_show()
        self.response(self.register())
        self.response(self.radio.director('POST', '/gain-trials/trial-1/offer', {}))
        error = self.response(self.radio.director('POST', '/gain-trials/trial-1/withdraw', {}), 409)
        self.assertEqual(error['error'], 'trial_offered')
        self.response(self.radio.monitor('POST', '/gain-trials/trial-1/choose',
                                         {'request_id': 'monitor-1', 'choice': 'b'}))
        self.response(self.radio.broadcast(show, 2, WINDOW_INPUTS[0], revision))
        final = self.response(self.radio.broadcast(show, 3, WINDOW_INPUTS[1], revision))
        self.assertEqual(final['sample'], 5)

    def test_out_of_window_beat_uses_ordinary_routes(self):
        self.response(self.radio.route('mic_a', 'A', 3))
        self.response(self.radio.director('POST', '/programs', {
            'program_id': 'four-edition', 'source_ids': ['station-id'] * 4, 'limit': 10}))
        self.response(self.radio.broadcast('four', 1, {'mic_a': 0}, 'four-edition'))
        self.response(self.radio.director('POST', '/gain-trials', {
            'trial_id': 'later', 'show': 'four', 'port': 'mic_a', 'gain_a': 1, 'gain_b': 2}))
        self.response(self.radio.broadcast('four', 2, {'mic_a': 0}, 'four-edition'))
        self.response(self.radio.broadcast('four', 3, {'mic_a': 0}, 'four-edition'))
        outside = self.response(self.radio.broadcast('four', 4, {'mic_a': 3}, 'four-edition'))
        self.assertEqual(outside['sample'], 9)
        self.assertEqual(self.response(self.radio.director('GET', '/gain-trials/later'))['common_beats'],
                         [2, 3])

    def test_registration_requires_connected_port_and_existing_show(self):
        revision, show, _ = self.open_show()
        self.response(self.register(port='unknown'), 404)
        self.response(self.radio.director('POST', '/gain-trials', {
            'trial_id': 'no-show', 'show': 'absent', 'port': 'mic_a', 'gain_a': 1, 'gain_b': 2}), 404)
        disconnected = self.response(self.register(port='spare'), 409)
        self.assertEqual(disconnected['error'], 'port_not_connected')
