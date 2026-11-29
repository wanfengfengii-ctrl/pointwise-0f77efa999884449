import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
import unittest

from desk.service import build_director_server
from monitor.service import MonitorHandler, build_monitor_server
from radio_http import request_json


REVISION = 'evening'
SAMPLE_PATH = Path(__file__).resolve().parent.parent / 'samples' / 'weeknight.json'


def samples():
    with SAMPLE_PATH.open(encoding='utf-8') as sample_file:
        return json.load(sample_file)


class HeldResponse:
    def __init__(self):
        self._target = None
        self._lock = Lock()
        self.arrived = Event()
        self.release = Event()

    def arm(self, method, path):
        with self._lock:
            self.arrived.clear()
            self.release.clear()
            self._target = (method, path)

    def discard_if_held(self, method, path, status):
        with self._lock:
            if status != 200 or self._target != (method, path):
                return False
            self._target = None
            self.arrived.set()
        self.release.wait(10)
        return True


class _RunningServer:
    def __init__(self, server):
        self.server = server
        self.url = f'http://127.0.0.1:{server.server_port}'
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class RadioSession:
    def __init__(self):
        self.directory = TemporaryDirectory(prefix='stonebay-')
        self.director_db = Path(self.directory.name) / 'director.sqlite3'
        self.monitor_db = Path(self.directory.name) / 'monitor.sqlite3'
        self.director_server = None
        self.monitor_server = None
        self.monitor_port = 0
        self.hold = HeldResponse()

    def __enter__(self):
        try:
            self.start_monitor()
            self.start_director()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.hold.release.set()
        self.stop_director()
        self.stop_monitor()
        self.directory.cleanup()

    def start_director(self):
        server = build_director_server(self.director_db, self.monitor_db, self.monitor_url, port=0)
        self.director_server = _RunningServer(server)

    @property
    def monitor_url(self):
        return f'http://127.0.0.1:{self.monitor_port}'

    def stop_director(self):
        if self.director_server is not None:
            self.director_server.stop()
            self.director_server = None

    def restart_director(self):
        self.stop_director()
        self.start_director()

    def start_monitor(self):
        hold = self.hold

        class ControlledMonitor(MonitorHandler):
            def respond(self, status, body):
                if hold.discard_if_held(self.command, self.path, status):
                    self.close_connection = True
                    return
                super().respond(status, body)

        server = build_monitor_server(self.monitor_db, port=self.monitor_port)
        server.RequestHandlerClass = ControlledMonitor
        self.monitor_port = server.server_port
        self.monitor_server = _RunningServer(server)

    def stop_monitor(self):
        if self.monitor_server is not None:
            self.monitor_server.stop()
            self.monitor_server = None

    def restart_monitor(self):
        self.stop_monitor()
        self.start_monitor()

    def director(self, method, path, data=None):
        return request_json(self.director_server.url, method, path, data)

    def monitor(self, method, path, data=None):
        return request_json(self.monitor_server.url, method, path, data)

    def route(self, port, person, gain):
        return self.director('PUT', '/routes', {'port': port, 'person': person, 'gain': gain})

    def broadcast(self, show, beat, inputs, revision=REVISION):
        return self.director('POST', '/frames',
                             {'show': show, 'revision': revision, 'beat': beat, 'inputs': inputs})

    def transfer(self, show, beat):
        return self.director('POST', '/transfers', {'show': show, 'beat': beat})

    def claim(self, request_id, seat, show, beat):
        return self.monitor('POST', '/claims',
                            {'request_id': request_id, 'seat': seat, 'show': show, 'beat': beat})

    def report(self, report_id, show):
        return self.director('POST', '/reports', {'report_id': report_id, 'show': show})


class RadioTests(unittest.TestCase):
    def setUp(self):
        self.radio = self.enterContext(RadioSession())

    def response(self, pair, status=200):
        actual_status, body = pair
        self.assertEqual(actual_status, status, body)
        return body


def print_scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    record = {
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(record, ensure_ascii=False, sort_keys=True), flush=True)


def _expect(pair, status=200):
    actual_status, data = pair
    if actual_status != status:
        raise RuntimeError(f'expected HTTP {status}, received {actual_status}: {data}')
    return data


def main():
    examples = samples()
    show = 'demo-show'
    revision = 'demo-edition'
    with RadioSession() as radio:
        source_ids = []
        for source in examples['sources']:
            source = {**source, 'source_id': 'demo-' + source['source_id']}
            registered = _expect(radio.director('POST', '/sources', source))
            source_ids.append(registered['source_id'])
        program = _expect(radio.director('POST', '/programs',
                                        {'program_id': revision, 'source_ids': source_ids, 'limit': 10}))
        _expect(radio.route('mic_a', 'A', 2))
        opening = examples['inputs']['opening']
        signed = examples['inputs']['signed']
        preview = _expect(radio.director('POST', '/preview',
                                        {'revision': revision, 'beat': 1, 'inputs': opening}))
        _expect(radio.director('GET', f'/shows/{show}'), 404)
        first = _expect(radio.broadcast(show, 1, opening, revision))
        _expect(radio.transfer(show, 1))
        pending_report = _expect(radio.report('demo-close', show), 202)
        if pending_report['unbroadcast'] != [2] or pending_report['unclaimed'] != [
                {'beat': 1, 'seat': 'host'}, {'beat': 1, 'seat': 'line'}]:
            raise RuntimeError(f'incorrect closeout obligations: {pending_report}')
        second = _expect(radio.broadcast(show, 2, signed, revision))
        accepted = _expect(radio.transfer(show, 2))
        radio.stop_director()
        claims = [_expect(radio.claim(f'{seat}-{beat}', seat, show, beat))
                  for beat in (1, 2) for seat in ('host', 'line')]
        radio.restart_monitor()
        retry = _expect(radio.claim('host-2', 'host', show, 2))
        radio.start_director()
        sealed = _expect(radio.report('demo-close', show))
        history = _expect(radio.director('GET', '/reports/demo-close'))

        expected_samples = [10, 7, 7]
        actual_samples = [preview['sample'], second['sample'], retry['sample']]
        expected_report = {'frame_samples': [10, 7], 'claim_samples': [10, 10, 7, 7],
                           'second_receipt_id': 'air:demo-show:2'}
        actual_report = {'frame_samples': [frame['sample'] for frame in history['frames']],
                         'claim_samples': [claim['sample'] for claim in history['claims']],
                         'second_receipt_id': history['frames'][1]['receipt']['receipt_id']}
        if (actual_samples != expected_samples or actual_report != expected_report
                or first['sample'] != 10 or retry != claims[2] or history != sealed
                or history['program'] != program or history['claims'] != claims
                or retry['public_receipt'] != second['receipt']
                or accepted['receipt_id'] != second['receipt']['receipt_id']):
            raise RuntimeError(f'incorrect broadcast, claim or report: {actual_samples}, {actual_report}')
        print_scenario('offline', {'opening': opening, 'next': signed, 'mic_gain': 2, 'limit': 10},
                       expected_samples, actual_samples, expected_report, actual_report,
                       ['desk/preview.py', 'air/mix.py', 'air/frames.py', 'air/transfer.py',
                        'monitor/intake.py', 'monitor/claims.py', 'closeout/seal.py'],
                       '4×2+5=13, clipped to 10. 8×2−9=7. Both seats receive the frozen public sample.')
        print(json.dumps(history, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
