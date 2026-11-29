from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected
from urllib.error import URLError

from monitor.store import monitor_read_snapshot
from radio_http import request_json
from tests.support import RadioTests, samples


class BroadcastTests(RadioTests):
    def test_skipped_beat_does_not_advance(self):
        values = {'mic_a': 4}
        error = self.response(self.radio.broadcast('show', 2, values), 409)
        self.assertEqual(error, {'error': 'wrong_beat', 'expected': 1})
        self.response(self.radio.director('GET', '/shows/show'), 404)
        self.response(self.radio.director('GET', '/frames/show/2'), 404)
        first = self.response(self.radio.broadcast('show', 1, values))
        self.assertEqual(first['receipt']['beat'], 1)
        self.assertEqual(first['receipt']['receipt_id'], 'air:show:1')
        self.assertEqual(self.response(self.radio.broadcast('show', 2, values))['receipt']['beat'], 2)

    def test_new_show_requires_effective_first_frame(self):
        self.response(self.radio.broadcast('bad-start', 1, {'spare': 7}), 400)
        self.response(self.radio.director('GET', '/shows/bad-start'), 404)
        self.response(self.radio.director('GET', '/frames/bad-start/1'), 404)
        first = self.response(self.radio.broadcast('bad-start', 1, {'mic_a': 0}))
        self.assertEqual(first['sample'], 0)
        self.assertEqual(first['receipt']['beat'], 1)

    def test_later_beat_requires_original_revision(self):
        self.response(self.radio.director('POST', '/programs',
                                         {'program_id': 'other', 'source_ids': ['guest-id'] * 2, 'limit': 10}))
        first = self.response(self.radio.broadcast('binding', 1, {'mic_a': 4}))
        error = self.response(self.radio.broadcast('binding', 2, {'mic_a': 5}, 'other'), 409)
        self.assertEqual(error['error'], 'show_revision_conflict')
        self.assertEqual(self.response(self.radio.director('GET', '/shows/binding'))['next_beat'], 2)
        self.assertEqual(self.response(self.radio.director('GET', '/frames/binding/1')), first)
        next_frame = self.response(self.radio.broadcast('binding', 2, {'mic_a': 5}))
        self.assertEqual(next_frame['receipt']['source_id'], 'guest-id')

    def test_same_beat_changed_inputs_conflict_even_when_clipped_output_matches(self):
        values = {'mic_a': 8, 'line_b': 5}
        frame = self.response(self.radio.broadcast('clipped', 1, values))
        self.assertEqual(frame['sample'], 10)
        reordered = self.response(self.radio.broadcast('clipped', 1, {'line_b': 5, 'mic_a': 8}))
        self.assertEqual(reordered, frame)
        error = self.response(self.radio.broadcast('clipped', 1, {'mic_a': 8, 'line_b': 6}), 409)
        self.assertEqual(error['error'], 'frame_request_conflict')
        self.assertEqual(self.response(self.radio.director('GET', '/frames/clipped/1')), frame)
        self.response(self.radio.transfer('clipped', 1))
        claim = self.response(self.radio.claim('clipped-host', 'host', 'clipped', 1))
        self.assertEqual(claim['sample'], 10)
        self.assertEqual(claim['public_receipt'], frame['receipt'])

    def test_transferred_public_mix_survives_disconnect(self):
        inputs = samples()['inputs']['three_routes']
        frame = self.response(self.radio.broadcast('live', 1, inputs))
        ack = self.response(self.radio.transfer('live', 1))
        self.assertEqual(ack, {'status': 'accepted', 'origin': 'stonebay', 'show': 'live', 'beat': 1,
                               'receipt_id': 'air:live:1'})
        self.response(self.radio.route('mic_a', 'B', -5))
        self.assertEqual(self.response(self.radio.broadcast('live', 1, inputs)), frame)
        self.assertEqual(self.response(self.radio.transfer('live', 1)), ack)
        director_url = self.radio.director_server.url
        self.radio.stop_director()
        with self.assertRaises(URLError):
            request_json(director_url, 'GET', '/frames/live/1')
        first = self.response(self.radio.claim('live-host', 'host', 'live', 1))
        self.assertEqual((frame['sample'], first['sample']), (10, 10))
        self.assertEqual(first['public_receipt'], frame['receipt'])
        self.assertEqual(first['receipt_id'], 'listen:1')
        self.radio.restart_monitor()
        self.assertEqual(self.response(self.radio.claim('live-host', 'host', 'live', 1)), first)
        self.assertEqual(self.response(self.radio.monitor('GET', '/claims/live-host')), first)
        second = self.response(self.radio.claim('live-line', 'line', 'live', 1))
        self.assertEqual((second['sequence'], second['sample']), (2, 10))

    def test_transfer_conflict_cannot_replace_frozen_sample(self):
        frame = self.response(self.radio.broadcast('fixed', 1, {'mic_a': 4}))
        first_ack = self.response(self.radio.transfer('fixed', 1))
        self.assertEqual(self.response(self.radio.transfer('fixed', 1)), first_ack)
        altered = {'origin': 'stonebay', 'receipt': frame['receipt'], 'sample': -3}
        result = self.response(self.radio.monitor('PUT', '/monitor/frames/fixed/1', altered), 409)
        self.assertEqual(result['error'], 'received_frame_conflict')
        self.radio.stop_director()
        self.radio.restart_monitor()
        claim = self.response(self.radio.claim('fixed-host', 'host', 'fixed', 1))
        self.assertEqual(claim['sample'], 4)
        self.assertEqual(claim['public_receipt'], frame['receipt'])

    def test_missing_transfer_cannot_issue_receipt(self):
        frame = self.response(self.radio.broadcast('late', 1, {'line_b': -5}))
        self.response(self.radio.claim('wait', 'absent', 'late', 1), 404)
        pending = self.response(self.radio.claim('wait', 'host', 'late', 1), 202)
        self.assertEqual(pending, {'status': 'pending', 'show': 'late', 'beat': 1})
        self.response(self.radio.monitor('GET', '/claims/wait'), 404)
        with monitor_read_snapshot(self.radio.monitor_db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM claim_receipts').fetchone()[0], 0)
        self.response(self.radio.transfer('late', 1))
        first = self.response(self.radio.claim('wait', 'host', 'late', 1))
        self.assertEqual((first['receipt_id'], first['sequence'], first['sample']), ('listen:1', 1, -5))
        self.assertEqual(first['public_receipt'], frame['receipt'])
        error = self.response(self.radio.claim('wait', 'line', 'late', 1), 409)
        self.assertEqual(error['error'], 'claim_request_conflict')
        self.assertEqual(self.response(self.radio.monitor('GET', '/claims/wait')), first)

    def test_unregistered_origin_and_wrong_receipt_path_leave_frame_pending(self):
        frame = self.response(self.radio.broadcast('local', 1, {'mic_a': 3}))
        payload = {'origin': 'other', 'sample': 3, 'receipt': frame['receipt']}
        denied = self.response(self.radio.monitor('PUT', '/monitor/frames/local/1', payload), 404)
        self.assertEqual(denied['error'], 'unknown_origin')
        mismatch = self.response(self.radio.monitor('PUT', '/monitor/frames/local/2',
                                                   {**payload, 'origin': 'stonebay'}), 400)
        self.assertEqual(mismatch['error'], 'receipt_path_mismatch')
        self.response(self.radio.claim('unreceived', 'host', 'local', 1), 202)
        self.response(self.radio.claim('wrong-beat', 'host', 'local', 2), 202)
        self.response(self.radio.transfer('local', 1))
        self.assertEqual(self.response(self.radio.claim('unreceived', 'host', 'local', 1))['sample'], 3)

    def test_transfer_reply_lost_after_acceptance_can_be_retried(self):
        frame = self.response(self.radio.broadcast('handoff', 1, {'mic_a': -6}))
        hold = self.radio.hold
        hold.arm('PUT', '/monitor/frames/handoff/1')
        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.radio.transfer, 'handoff', 1)
            try:
                self.assertTrue(hold.arrived.wait(5), 'monitor never reached the committed response')
                claimed = self.response(self.radio.claim('early', 'host', 'handoff', 1))
                self.assertEqual(claimed['sample'], -6)
                self.assertEqual(claimed['public_receipt'], frame['receipt'])
            finally:
                hold.release.set()
            self.assertEqual(self.response(request.result(timeout=5), 503)['error'], 'monitor_unavailable')
        ack = self.response(self.radio.transfer('handoff', 1))
        self.assertEqual(ack['receipt_id'], frame['receipt']['receipt_id'])
        self.assertEqual(self.response(self.radio.claim('early', 'host', 'handoff', 1)), claimed)

    def test_lost_claim_reply_is_read_only_on_replay_after_restart(self):
        self.response(self.radio.broadcast('return', 1, {'mic_a': 8}))
        self.response(self.radio.transfer('return', 1))
        self.radio.stop_director()
        hold = self.radio.hold
        hold.arm('POST', '/claims')
        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.radio.claim, 'kept', 'host', 'return', 1)
            try:
                self.assertTrue(hold.arrived.wait(5), 'claim never reached the committed response')
                original = self.response(self.radio.monitor('GET', '/claims/kept'))
                self.assertEqual((original['sequence'], original['sample']), (1, 8))
            finally:
                hold.release.set()
            with self.assertRaises(RemoteDisconnected):
                request.result(timeout=5)
        self.radio.restart_monitor()
        self.assertEqual(self.response(self.radio.claim('kept', 'host', 'return', 1)), original)
        self.assertEqual(self.response(self.radio.monitor('GET', '/claims/kept')), original)
        with monitor_read_snapshot(self.radio.monitor_db) as db:
            self.assertEqual([tuple(row) for row in db.execute('SELECT sequence, request_id FROM claim_receipts')],
                             [(1, 'kept')])
        later = self.response(self.radio.claim('next', 'line', 'return', 1))
        self.assertEqual(later['receipt_id'], 'listen:2')
