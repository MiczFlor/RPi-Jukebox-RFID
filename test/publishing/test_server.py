import json
import queue
import threading

import pytest

import jukebox.publishing as publishing
import jukebox.publishing.server as server_module
from jukebox.publishing.server import (
    LastValueCache,
    PublishServer,
    Publisher,
    subscribe,
)
from jukebox.publishing.subscriber import Subscriber

TIMEOUT = 2


def drain_inbox():
    while True:
        try:
            server_module._inbox.get_nowait()
        except queue.Empty:
            return


@pytest.fixture
def publish_server():
    drain_inbox()
    server = PublishServer()
    server.start()
    yield server
    Publisher(check_thread_owner=None).close_server()
    server.join(TIMEOUT)
    assert not server.is_alive()


@pytest.fixture
def publisher(publish_server):
    return Publisher()


def receive_all(subscriber):
    """Receive until the subscriber has been quiet for a moment"""
    messages = []
    while True:
        try:
            messages.append(subscriber.receive(timeout=0.2))
        except queue.Empty:
            return messages


def wait_for_subscription(publisher, subscriber, topic='sync.marker'):
    """Make sure the PublishServer processed the subscription and everything published before

    The subscriber may first receive cached state of its topics: skip until the marker arrives"""
    publisher.send(topic, 'ready')
    while subscriber.receive(timeout=TIMEOUT) != [topic, 'ready']:
        pass


@pytest.mark.parametrize('initial_payload', [None, b'47.2'])
def test_cache_revocation_is_idempotent(initial_payload):
    cache = LastValueCache()
    topic = b'host.temperature.cpu'
    if initial_payload is not None:
        cache.update(topic, initial_payload)

    cache.update(topic, b'')
    cache.update(topic, b'')

    assert topic not in cache.cache


def test_cache_items_select_topic_tree():
    cache = LastValueCache()
    cache.update(b'core.version', b'"1"')
    cache.update(b'core.started_at', b'"now"')
    cache.update(b'volume.level', b'12')

    assert sorted(cache.items(b'core')) == [(b'core.started_at', b'"now"'), (b'core.version', b'"1"')]
    assert len(cache.items(b'')) == 3


def test_subscriber_receives_payloads_and_revocations(publisher):
    subscriber = Subscriber(['volume'])
    wait_for_subscription(publisher, Subscriber(['sync']))

    publisher.send('volume.level', {'volume': 12, 'mute': False})
    publisher.revoke('volume.level')

    assert subscriber.receive(timeout=TIMEOUT) == ['volume.level', {'volume': 12, 'mute': False}]
    assert subscriber.receive(timeout=TIMEOUT) == ['volume.level', '']


def test_subscriber_only_receives_subscribed_topic_trees(publisher):
    subscriber = Subscriber(['volume.level', 'playerstatus'])
    wait_for_subscription(publisher, Subscriber(['sync']))

    publisher.send('volume.level', 1)
    publisher.send('volumes', 2)
    publisher.send('core.version', '3')
    publisher.send('playerstatus', {'state': 'play'})
    publisher.send('sync.marker', 'done')

    sync = Subscriber(['sync'])
    wait_for_subscription(publisher, sync)
    assert receive_all(subscriber) == [['volume.level', 1], ['playerstatus', {'state': 'play'}]]


def test_subscribing_to_everything(publisher):
    subscriber = Subscriber()
    wait_for_subscription(publisher, subscriber)

    publisher.send('core.version', 'v')
    publisher.send('volume.level', 7)

    assert subscriber.receive(timeout=TIMEOUT) == ['core.version', 'v']
    assert subscriber.receive(timeout=TIMEOUT) == ['volume.level', 7]


def test_late_subscriber_gets_cached_state_of_its_topics(publisher):
    publisher.send('core.version', 'v1')
    publisher.send('core.started_at', 'today')
    publisher.send('volume.level', 30)
    publisher.revoke('core.started_at')

    late = Subscriber(['core'])

    assert late.receive(timeout=TIMEOUT) == ['core.version', 'v1']
    assert receive_all(late) == []


def test_new_subscription_resends_cached_state_to_all_subscribers(publisher):
    # Same behaviour as the former ZeroMQ XPUB proxy: the cache is resent to every matching subscriber
    first = Subscriber()
    wait_for_subscription(publisher, first)
    publisher.send('core.version', 'v1')
    assert first.receive(timeout=TIMEOUT) == ['core.version', 'v1']

    second = Subscriber(['core'])

    assert second.receive(timeout=TIMEOUT) == ['core.version', 'v1']
    assert first.receive(timeout=TIMEOUT) == ['core.version', 'v1']


def test_resend_command_republishes_topic_tree(publisher):
    subscriber = Subscriber()
    wait_for_subscription(publisher, subscriber)
    publisher.send('core.version', 'v1')
    publisher.send('volume.level', 3)
    assert receive_all(subscriber) == [['core.version', 'v1'], ['volume.level', 3]]

    publisher.resend('volume')
    assert receive_all(subscriber) == [['volume.level', 3]]

    publisher.resend()
    assert sorted(receive_all(subscriber)) == [['core.version', 'v1'], ['sync.marker', 'ready'], ['volume.level', 3]]


def test_closed_subscriber_receives_nothing(publisher):
    subscriber = Subscriber()
    wait_for_subscription(publisher, subscriber)
    subscriber.close()
    publisher.send('core.version', 'v1')

    wait_for_subscription(publisher, Subscriber(['sync']), topic='sync.other')
    assert receive_all(subscriber) == []


def test_messages_published_before_server_start_are_delivered(monkeypatch):
    drain_inbox()
    # As at process start: no server has been closed yet
    monkeypatch.setattr(server_module, '_accepting', True)
    early = Publisher()
    early.send('core.version', 'early')
    subscriber = Subscriber(['core'])

    server = PublishServer()
    server.start()
    try:
        assert subscriber.receive(timeout=TIMEOUT) == ['core.version', 'early']
    finally:
        Publisher().close_server()
        server.join(TIMEOUT)


def test_close_server_stops_thread_and_discards_later_messages(publish_server):
    publisher = Publisher()
    publisher.close_server()
    publish_server.join(TIMEOUT)
    assert not publish_server.is_alive()

    publisher.send('core.version', 'after close')
    assert server_module._inbox.empty()

    # A new server accepts messages again
    restarted = PublishServer()
    restarted.start()
    subscriber = Subscriber(['core'])
    publisher.send('core.version', 'restarted')
    try:
        assert subscriber.receive(timeout=TIMEOUT) == ['core.version', 'restarted']
    finally:
        publisher.close_server()
        restarted.join(TIMEOUT)


def test_failing_callback_is_removed_and_others_keep_receiving(publisher):
    calls = []

    def failing(message):
        calls.append(message)
        raise RuntimeError('broken subscriber')

    subscribe(failing, ['core'])
    subscriber = Subscriber(['core'])
    wait_for_subscription(publisher, Subscriber(['sync']))

    publisher.send('core.version', 'v1')
    publisher.send('core.version', 'v2')

    assert subscriber.receive(timeout=TIMEOUT) == ['core.version', 'v1']
    assert subscriber.receive(timeout=TIMEOUT) == ['core.version', 'v2']
    assert calls == [[b'core.version', b'"v1"']]


def test_callback_receives_wire_format(publisher):
    received = queue.Queue()
    subscribe(received.put, ['core'])
    publisher.send('core.version', {'major': 3})
    publisher.revoke('core.version')

    assert received.get(timeout=TIMEOUT) == [b'core.version', json.dumps({'major': 3}).encode('utf-8')]
    assert received.get(timeout=TIMEOUT) == [b'core.version', b'']


def test_full_subscriber_queue_drops_messages_without_blocking(publisher):
    subscriber = Subscriber(['load'], queue_size=2)
    wait_for_subscription(publisher, Subscriber(['sync']))

    for index in range(5):
        publisher.send('load.value', index)
    wait_for_subscription(publisher, Subscriber(['sync']), topic='sync.done')

    assert receive_all(subscriber) == [['load.value', 0], ['load.value', 1]]


def test_send_never_blocks_when_inbox_is_full(monkeypatch):
    monkeypatch.setattr(server_module, '_inbox', queue.Queue(maxsize=1))
    monkeypatch.setattr(server_module, '_accepting', True)
    publisher = Publisher()

    publisher.send('a', 1)
    publisher.send('b', 2)

    assert server_module._inbox.qsize() == 1


def test_payload_is_serialized_when_sent(publisher):
    subscriber = Subscriber(['state'])
    wait_for_subscription(publisher, Subscriber(['sync']))
    payload = {'value': 1}

    publisher.send('state.value', payload)
    payload['value'] = 2

    assert subscriber.receive(timeout=TIMEOUT) == ['state.value', {'value': 1}]


def test_unserializable_payload_raises_in_caller(publisher):
    with pytest.raises(TypeError):
        publisher.send('bad.payload', object())


def test_get_publisher_is_thread_local(publish_server):
    publishers = []

    def collect():
        publishers.append(publishing.get_publisher())

    thread = threading.Thread(target=collect)
    thread.start()
    thread.join(TIMEOUT)

    assert publishing.get_publisher() is publishing.get_publisher()
    assert publishers[0] is not publishing.get_publisher()
