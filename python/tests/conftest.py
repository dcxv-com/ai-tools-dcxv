import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

KEY = 'test-key-123'


class Fake:
    """Fake api-my: answers by the first field of the operation; every request recorded."""

    def __init__(self):
        self.calls = []
        self.answers = {}

    def names(self):
        return [c['name'] for c in self.calls]


@pytest.fixture(scope='session')
def server():
    fake = Fake()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=b'', headers=None):
            self.send_response(code)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
            if self.path == '/redirect/api/graphql':
                return self._send(302, headers={'Location': f'http://127.0.0.1:{srv.server_port}/api/graphql'})
            if self.path == '/http500/api/graphql':
                return self._send(500, b'boom')
            if self.path == '/empty/api/graphql':
                return self._send(200)
            req = json.loads(body)
            name = req['query'].split('{', 1)[1].split()[0].split('(')[0]
            fake.calls.append({'name': name, 'auth': self.headers.get('Authorization'), 'body': req})
            a = fake.answers.get(name)
            out = a(req.get('variables')) if callable(a) else a
            payload = out['__raw'] if isinstance(out, dict) and '__raw' in out else {'data': {name: out}}
            self._send(200, json.dumps(payload).encode(), {'Content-Type': 'application/json'})

    srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    fake.base = f'http://127.0.0.1:{srv.server_port}'
    yield fake
    srv.shutdown()


@pytest.fixture
def api(server):
    server.calls.clear()
    server.answers.clear()
    return server


OS = [{'id': 26, 'name': 'Ubuntu 26.04'}, {'id': 7, 'name': 'CentOS 7 EOL'}, {'id': 40, 'name': 'Windows Server 2025'}]
