import asyncio
import importlib.util
import logging
import socket
import threading
import time
from pathlib import Path
from unittest import mock

import jukebox.publishing.server as publishing_server
import misc.loggingext
from jukebox.api.server import ApiServer

SNIFFER_PATH = Path(__file__).parents[2] / 'src' / 'jukebox' / 'run_publicity_sniffer.py'
SPEC = importlib.util.spec_from_file_location('run_publicity_sniffer_under_test', SNIFFER_PATH)
sniffer = importlib.util.module_from_spec(SPEC)
# The tool configures console logging when loaded: keep the logging of the test session unchanged
with mock.patch.object(misc.loggingext, 'configure_default', return_value=logging.getLogger('sniffer.test')):
    SPEC.loader.exec_module(sniffer)


def free_port():
    with socket.socket() as port_socket:
        port_socket.bind(('127.0.0.1', 0))
        return port_socket.getsockname()[1]


def wait_until(condition, timeout=2):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def test_format_message():
    assert sniffer.format_message({'type': 'event', 'topic': 'volume.level', 'data': 12}) == f"{'volume.level':40}: 12"
    assert sniffer.format_message({'type': 'revoke', 'topic': 'volume.level'}) == f"{'volume.level':40}: "


def test_sniffer_prints_events_of_the_running_jukebox(capsys):
    while not publishing_server._inbox.empty():
        publishing_server._inbox.get_nowait()
    publish_server = publishing_server.PublishServer()
    publish_server.start()
    publisher = publishing_server.Publisher()
    port = free_port()
    api_server = ApiServer(bind_address='127.0.0.1', port=port)
    api_server.start_and_wait()

    thread = threading.Thread(
        target=lambda: asyncio.run(asyncio.wait_for(sniffer.sniff(sniffer.event_url(port), ['core']), 5)),
    )
    try:
        publisher.send('core.version', 'v1')
        publisher.send('volume.level', 12)
        assert wait_until(lambda: 'volume.level' in api_server.broker.cache)

        thread.start()
        output = ''

        def collect():
            nonlocal output
            output += capsys.readouterr().out
            return 'core.version' in output

        assert wait_until(collect)
        publisher.revoke('core.version')
        assert wait_until(lambda: collect() and output.count('core.version') == 2)
    finally:
        api_server.terminate()
        thread.join(5)
        publisher.close_server()
        publish_server.join(2)

    output += capsys.readouterr().out
    assert not thread.is_alive()
    assert output.splitlines() == [
        f"{'core.version':40}: v1",
        f"{'core.version':40}: ",
        '>>> Connection closed by the Jukebox',
    ]
