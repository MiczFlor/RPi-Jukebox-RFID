import http.server
import json
import shutil
import subprocess
import threading

import pytest

COMPILER = shutil.which('gcc') or shutil.which('cc')


class RecordingRpcHandler(http.server.BaseHTTPRequestHandler):
    status = 200
    response_body = b'{"result": "ok", "id": 123}'
    received = []

    def do_POST(self):
        length = int(self.headers['Content-Length'])
        self.received.append({
            'path': self.path,
            'content_type': self.headers['Content-Type'],
            'body': json.loads(self.rfile.read(length)),
        })
        self.send_response(self.status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(self.response_body)))
        self.end_headers()
        self.wfile.write(self.response_body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope='module')
def pbc(tmp_path_factory):
    if COMPILER is None:
        pytest.skip('a C compiler is required')
    executable = tmp_path_factory.mktemp('pbc') / 'pbc'
    subprocess.run(
        [COMPILER, 'src/cli_client/pbc.c', '-o', str(executable), '-Wall', '-Werror'],
        check=True,
        capture_output=True,
        text=True,
    )
    return executable


@pytest.fixture
def rpc_server():
    RecordingRpcHandler.received = []
    server = http.server.HTTPServer(('127.0.0.1', 0), RecordingRpcHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_c_client_http_wire_format(pbc, rpc_server):
    port = rpc_server.server_address[1]
    result = subprocess.run(
        [
            pbc,
            '-a',
            f'http://127.0.0.1:{port}/api/v1/rpc',
            '-p',
            'player',
            '-o',
            'ctrl',
            '-m',
            'status',
            'verbose:1',
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert RecordingRpcHandler.received == [{
        'path': '/api/v1/rpc',
        'content_type': 'application/json',
        'body': {
            'package': 'player',
            'plugin': 'ctrl',
            'method': 'status',
            'kwargs': {'verbose': 1},
            'id': 123,
        },
    }]
    assert 'Received {"result": "ok", "id": 123} (27 Bytes)' in result.stdout


def test_c_client_reports_http_errors(pbc, rpc_server, monkeypatch):
    monkeypatch.setattr(RecordingRpcHandler, 'status', 413)
    monkeypatch.setattr(RecordingRpcHandler, 'response_body', b'{"error": "Request body exceeds 1 MiB."}')
    port = rpc_server.server_address[1]

    result = subprocess.run(
        [pbc, '-a', f'http://127.0.0.1:{port}/api/v1/rpc', '-p', 'player', '-o', 'ctrl', '-m', 'play'],
        check=True,
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert 'HTTP status 413: {"error": "Request body exceeds 1 MiB."}' in result.stdout


def test_c_client_rejects_non_http_addresses(pbc):
    result = subprocess.run(
        [pbc, '-a', 'tcp://localhost:5556', '-p', 'player', '-o', 'ctrl', '-m', 'play'],
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert "Unsupported address 'tcp://localhost:5556'" in result.stderr


def test_c_client_reports_unreachable_server(pbc):
    with http.server.HTTPServer(('127.0.0.1', 0), RecordingRpcHandler) as unused:
        port = unused.server_address[1]

    result = subprocess.run(
        [pbc, '-a', f'http://127.0.0.1:{port}/api/v1/rpc', '-p', 'player', '-o', 'ctrl', '-m', 'play'],
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert f'Could not connect to 127.0.0.1:{port}' in result.stdout
