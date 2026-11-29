import argparse
from dataclasses import asdict
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit

from air.frames import accept_frame, create_frame_schema, find_frame
from air.shows import create_show_schema, find_show
from air.store import director_read, director_write
from air.transfer import send_public_frame
from air.trials import PendingVerification, create_trial_schema
from closeout.history import find_report
from closeout.seal import create_report_schema, seal_report
from desk.people import create_registry_schema, seed_people, seed_ports
from desk.preview import preview_frame
from desk.routes import create_route_schema, list_active_routes, seed_routes, set_route
from desk.trials import offer_trial, read_trial, register_trial, verify_window, withdraw_trial
from program.initialize import seed_program_examples
from program.lookup import get_revision
from program.revisions import create_revision_schema, freeze_revision
from program.rundown import build_rundown
from program.sources import create_source_schema, find_source, register_source
from radio_http import BusinessError, JsonHandler, identifier, loopback_url, path_beat, positive_integer


SAMPLES_PATH = Path(__file__).resolve().parent.parent / 'samples' / 'weeknight.json'


def initialize_director(path):
    with SAMPLES_PATH.open(encoding='utf-8') as sample_file:
        examples = json.load(sample_file)
    with director_write(path) as db:
        create_source_schema(db)
        create_revision_schema(db)
        create_registry_schema(db)
        create_route_schema(db)
        create_show_schema(db)
        create_frame_schema(db)
        create_report_schema(db)
        create_trial_schema(db)
        seed_program_examples(db, examples)
        seed_people(db, examples['people'])
        seed_ports(db, examples['ports'])
        seed_routes(db, examples['routes'])


class DirectorHandler(JsonHandler):
    def dispatch(self, method, parts):
        if method == 'GET':
            return self.read_director(parts)
        if method == 'PUT' and parts == ['routes']:
            data = self.read_object()
            with director_write(self.server.database) as db:
                result = set_route(db, data.get('port'), data.get('person'), data.get('gain'))
            return 200, asdict(result)
        if method == 'POST' and parts and parts[0] == 'gain-trials':
            return self.post_director('gain-trials')
        if method == 'POST' and len(parts) == 1:
            return self.post_director(parts[0])
        raise BusinessError(404, 'unknown_endpoint')

    def read_director(self, parts):
        with director_read(self.server.database) as db:
            match parts:
                case ['sources', source_id]:
                    source = find_source(db, source_id)
                    if source is None:
                        raise BusinessError(404, 'unknown_source', source_id=source_id)
                    return 200, asdict(source)
                case ['programs', revision]:
                    return 200, asdict(get_revision(db, revision))
                case ['routes']:
                    return 200, {'routes': [asdict(route) for route in list_active_routes(db)]}
                case ['shows', show]:
                    state = find_show(db, show)
                    if state is None:
                        raise BusinessError(404, 'unknown_show', show=show)
                    return 200, asdict(state)
                case ['frames', show, beat_text]:
                    beat = path_beat(beat_text)
                    frame = find_frame(db, show, beat)
                    if frame is None:
                        raise BusinessError(404, 'unknown_frame', show=show, beat=beat)
                    return 200, asdict(frame)
                case ['reports', report_id]:
                    report = find_report(db, report_id)
                    if report is None:
                        raise BusinessError(404, 'unknown_report', report_id=report_id)
                    return 200, report.contents
        if parts[:1] == ['gain-trials'] and len(parts) == 2:
            return 200, read_trial(self.server.database, self.server.monitor_url, parts[1])
        raise BusinessError(404, 'unknown_endpoint')

    def post_director(self, resource):
        if resource == 'gain-trials':
            return self.post_trial()
        if resource not in ('sources', 'programs', 'preview', 'frames', 'transfers', 'reports'):
            raise BusinessError(404, 'unknown_endpoint')
        data = self.read_object()
        path = self.server.database
        if resource == 'transfers':
            show = identifier(data.get('show'), 'show')
            beat = positive_integer(data.get('beat'), 'beat')
            return send_public_frame(path, self.server.monitor_url, show, beat)
        if resource == 'preview':
            revision = identifier(data.get('revision'), 'revision')
            beat = positive_integer(data.get('beat'), 'beat')
            with director_read(path) as db:
                return 200, asdict(preview_frame(db, revision, beat, data.get('inputs')))
        if resource == 'frames':
            show = identifier(data.get('show'), 'show')
            beat = positive_integer(data.get('beat'), 'beat')
            verify_window(path, self.server.monitor_url, show, beat)
        with director_write(path) as db:
            if resource == 'sources':
                return 200, asdict(register_source(db, data.get('source_id'), data.get('samples')))
            if resource == 'programs':
                draft = build_rundown(db, data.get('program_id'), data.get('source_ids'), data.get('limit'))
                revision = freeze_revision(db, draft)
                return 200, asdict(get_revision(db, revision))
            show = identifier(data.get('show'), 'show')
            if resource == 'frames':
                revision = identifier(data.get('revision'), 'revision')
                beat = positive_integer(data.get('beat'), 'beat')
                result = accept_frame(db, show, revision, beat, data.get('inputs'))
                if isinstance(result, PendingVerification):
                    return 202, result.payload()
                return 200, asdict(result)
            report_id = identifier(data.get('report_id'), 'report_id')
            result = seal_report(db, self.server.monitor_database, report_id, show)
            return (200 if result['status'] == 'sealed' else 202), result

    def post_trial(self):
        parts = self._trial_parts()
        if parts is None:
            data = self.read_object()
            with director_write(self.server.database) as db:
                trial = register_trial(db, data.get('trial_id'), data.get('show'),
                                       data.get('port'), data.get('gain_a'), data.get('gain_b'))
            return 200, trial.frozen()
        trial_id, action = parts
        if action == 'offer':
            self.read_object()
            return offer_trial(self.server.database, self.server.monitor_url, trial_id)
        if action == 'withdraw':
            self.read_object()
            return 200, withdraw_trial(self.server.database, self.server.monitor_url, trial_id)
        raise BusinessError(404, 'unknown_endpoint')

    def _trial_parts(self):
        raw = urlsplit(self.path).path.split('/')[1:]
        if len(raw) == 1:
            return None
        if len(raw) != 3:
            raise BusinessError(404, 'unknown_endpoint')
        parts = [unquote(part, errors='strict') for part in raw]
        return parts[1], parts[2]


def build_director_server(database, monitor_database, monitor_url, port=8765):
    monitor_url = loopback_url(monitor_url)
    if Path(database).resolve() == Path(monitor_database).resolve():
        raise ValueError('director and monitor require separate database paths')
    initialize_director(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), DirectorHandler)
    server.database = database
    server.monitor_database = monitor_database
    server.monitor_url = monitor_url
    return server


def main():
    parser = argparse.ArgumentParser(description='石湾电台导播服务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--monitor-db', required=True)
    parser.add_argument('--monitor-url', required=True)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with build_director_server(args.db, args.monitor_db, args.monitor_url, args.port) as server:
        print(f'Director listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
