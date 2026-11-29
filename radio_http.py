import json
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


STATION_ORIGIN = 'stonebay'


class BusinessError(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.payload = {'error': code, **details}


def identifier(value, field):
    if not isinstance(value, str) or not value:
        raise BusinessError(400, 'invalid_identifier', field=field)
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise BusinessError(400, 'invalid_identifier', field=field) from error
    return value


def integer(value, field):
    if type(value) is not int:
        raise BusinessError(400, 'invalid_integer', field=field)
    return value


def positive_integer(value, field):
    if integer(value, field) < 1:
        raise BusinessError(400, 'not_positive', field=field)
    return value


def path_beat(value):
    if not value.isascii() or not value.isdecimal():
        raise BusinessError(400, 'invalid_beat')
    try:
        return positive_integer(int(value), 'beat')
    except ValueError as error:
        raise BusinessError(400, 'invalid_beat') from error


def loopback_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname != '127.0.0.1'
            or parsed.port is None or parsed.username is not None
            or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
        raise ValueError('expected an http://127.0.0.1:port endpoint')
    return f'http://127.0.0.1:{parsed.port}'


class JsonHandler(BaseHTTPRequestHandler):
    def read_object(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length < 1:
                raise ValueError('missing body')
            body = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError, OverflowError) as error:
            raise BusinessError(400, 'invalid_json') from error
        if not isinstance(body, dict):
            raise BusinessError(400, 'expected_object')
        return body

    def respond(self, status, body):
        data = json.dumps(body, ensure_ascii=True, allow_nan=False).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            # Handlers have already committed; an original request can recover the result.
            pass

    def handle_json(self):
        try:
            try:
                path = urlsplit(self.path).path
                parts = [unquote(part, errors='strict') for part in path.split('/')[1:]]
            except (ValueError, UnicodeError) as error:
                raise BusinessError(400, 'invalid_path') from error
            status, body = self.dispatch(self.command, parts)
        except BusinessError as error:
            status, body = error.status, error.payload
        self.respond(status, body)

    def do_GET(self):
        self.handle_json()

    def do_POST(self):
        self.handle_json()

    def do_PUT(self):
        self.handle_json()


def request_json(base_url, method, path, body=None):
    url = loopback_url(base_url) + path
    data = None if body is None else json.dumps(body, allow_nan=False).encode('ascii')
    request = Request(url, data=data, method=method, headers={'Content-Type': 'application/json'})
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=8)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)
