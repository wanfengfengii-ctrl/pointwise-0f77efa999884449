import argparse
from dataclasses import asdict
from http.server import ThreadingHTTPServer

from monitor.claims import ClaimRequest, claim_public_frame
from monitor.intake import accept_public_frame, create_intake_schema, register_origin
from monitor.receipts import create_receipt_schema, find_receipt
from monitor.seats import create_seat_schema, seed_ordinary_seats
from monitor.store import monitor_read_snapshot, monitor_write
from monitor.trials import (
    accept_offer, choose_tier, create_trial_schema, read_trial)
from radio_http import BusinessError, JsonHandler, STATION_ORIGIN, identifier, path_beat


def initialize_monitor(database):
    with monitor_write(database) as db:
        create_intake_schema(db)
        create_seat_schema(db)
        create_receipt_schema(db)
        create_trial_schema(db)
        register_origin(db, STATION_ORIGIN)
        seed_ordinary_seats(db)


class MonitorHandler(JsonHandler):
    def dispatch(self, method, parts):
        match method, parts:
            case 'PUT', ['monitor', 'frames', show, beat_text]:
                show = identifier(show, 'show')
                beat = path_beat(beat_text)
                payload = self.read_object()
                with monitor_write(self.server.database) as db:
                    frame = accept_public_frame(db, show, beat, payload)
                return 200, frame.acceptance()
            case 'POST', ['claims']:
                request = ClaimRequest.from_payload(self.read_object())
                with monitor_write(self.server.database) as db:
                    receipt = claim_public_frame(db, request)
                if receipt is None:
                    return 202, {'status': 'pending', 'show': request.show, 'beat': request.beat}
                return 200, asdict(receipt)
            case 'GET', ['claims', request_id]:
                with monitor_read_snapshot(self.server.database) as db:
                    receipt = find_receipt(db, request_id)
                if receipt is None:
                    raise BusinessError(404, 'unknown_claim', request_id=request_id)
                return 200, asdict(receipt)
            case 'PUT', ['monitor', 'gain-trials', trial_id]:
                trial_id = identifier(trial_id, 'trial_id')
                payload = self.read_object()
                with monitor_write(self.server.database) as db:
                    accept_offer(db, trial_id, payload)
                return 200, {'trial_id': trial_id, 'status': 'accepted'}
            case 'POST', ['gain-trials', trial_id, 'choose']:
                trial_id = identifier(trial_id, 'trial_id')
                data = self.read_object()
                with monitor_write(self.server.database) as db:
                    decision = choose_tier(
                        db, trial_id, data.get('request_id'), data.get('choice'))
                return 200, decision
            case 'GET', ['gain-trials', trial_id]:
                trial_id = identifier(trial_id, 'trial_id')
                with monitor_read_snapshot(self.server.database) as db:
                    return 200, read_trial(db, trial_id)
        raise BusinessError(404, 'unknown_endpoint')


def build_monitor_server(database, port=8766):
    initialize_monitor(database)
    server = ThreadingHTTPServer(('127.0.0.1', port), MonitorHandler)
    server.database = database
    return server


def main():
    parser = argparse.ArgumentParser(description='石湾电台普通返听服务')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    with build_monitor_server(args.db, args.port) as server:
        print(f'Monitor listening on http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
