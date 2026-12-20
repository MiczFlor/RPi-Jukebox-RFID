import asyncio
import tempfile
import threading
import urllib.error
from concurrent.futures import ThreadPoolExecutor

import pytest
import tornado.httpserver
import tornado.ioloop
import tornado.netutil

from jukebox.api.server import EventBroker, make_application
from jukebox.library import MusicLibrary
from jukebox.rpc import processor
from jukebox.rpc.client import DEFAULT_ADDRESS, RpcClient


@pytest.fixture
def rpc_url(monkeypatch):
    """Serve the real HTTP RPC endpoint with the real request processor in a background thread"""
    monkeypatch.setattr(
        processor.plugs,
        'call',
        fake_plugin_call,
    )
    started = threading.Event()
    state = {}
    library_directory = tempfile.TemporaryDirectory()
    executor = ThreadPoolExecutor(max_workers=1)

    def serve():
        asyncio.set_event_loop(asyncio.new_event_loop())
        state['loop'] = tornado.ioloop.IOLoop.current()
        application = make_application(
            EventBroker(),
            executor,
            library=MusicLibrary(lambda: library_directory.name, lambda: 'update'),
            spotify_service=object(),
        )
        server = tornado.httpserver.HTTPServer(application)
        sockets = tornado.netutil.bind_sockets(0, '127.0.0.1')
        server.add_sockets(sockets)
        state['port'] = sockets[0].getsockname()[1]
        state['server'] = server
        started.set()
        state['loop'].start()
        server.stop()
        state['loop'].close(all_fds=True)

    thread = threading.Thread(target=serve)
    thread.start()
    assert started.wait(2)
    yield f"http://127.0.0.1:{state['port']}/api/v1/rpc"
    state['loop'].add_callback(state['loop'].stop)
    thread.join(2)
    executor.shutdown(wait=True)
    library_directory.cleanup()


def fake_plugin_call(package, plugin, method, **kwargs):
    if method == 'fail':
        raise ValueError('plugin failed')
    return {
        'package': package,
        'plugin': plugin,
        'method': method,
        'args': list(kwargs['args']),
        'kwargs': kwargs['kwargs'],
    }


def test_default_address_is_the_http_rpc_endpoint():
    assert RpcClient().address == DEFAULT_ADDRESS == 'http://localhost:5556/api/v1/rpc'


def test_non_http_addresses_are_rejected():
    with pytest.raises(ValueError, match='expected an http:// URL'):
        RpcClient('tcp://localhost:5556')


def test_enque_returns_the_result(rpc_url):
    client = RpcClient(rpc_url)

    assert client.enque('player', 'ctrl', 'status', args=[1], kwargs={'verbose': False}) == {
        'package': 'player',
        'plugin': 'ctrl',
        'method': 'status',
        'args': [1],
        'kwargs': {'verbose': False},
    }


def test_enque_raises_plugin_errors(rpc_url):
    client = RpcClient(rpc_url)

    with pytest.raises(Exception, match='ValueError: plugin failed'):
        client.enque('player', 'ctrl', 'fail')


def test_enque_ignores_errors_and_responses_on_request(rpc_url):
    client = RpcClient(rpc_url, default_ignore_errors=True)

    assert client.enque('player', 'ctrl', 'fail') is None
    assert client.enque('player', 'ctrl', 'status', ignore_response=True) is None


def test_enque_raw_without_id_returns_no_result(rpc_url):
    client = RpcClient(rpc_url)

    assert client.enque_raw({'package': 'player', 'plugin': 'ctrl'}, ignore_response=True) is None


def test_rejected_requests_raise_the_server_reason(rpc_url):
    client = RpcClient(rpc_url)

    with pytest.raises(Exception, match='Request body exceeds 1 MiB.'):
        client.enque('player', 'ctrl', 'status', args=['x' * (1024 * 1024)])


def test_unreachable_server_raises_connection_error():
    client = RpcClient('http://127.0.0.1:9/api/v1/rpc', timeout=1)

    with pytest.raises(urllib.error.URLError):
        client.enque('player', 'ctrl', 'status')
    assert RpcClient('http://127.0.0.1:9/api/v1/rpc', default_ignore_errors=True).enque('a', 'b') is None
