"""
## Publishing Server

The common publishing server for the entire Jukebox: an in-process message bus with last-value caching

### Structure

    +-----------------------+
    |  functional interface |   Publisher
    |                       |     - functional interface for publishing threads
    |        send()         |     - queues messages for the PublishServer (never blocks)
    +-----------------------+
              | (1)
              v
    +-----------------------+
    |        inbox          |   PublishServer
    |                       |     - Last Value (LV) Cache
    |     subscriptions     |     - Subscriber notification and LV resend
    +-----------------------+     - independent thread
              | (2)
              v
    +-----------------------+
    |   Subscriber / API    |   Subscribers
    +-----------------------+     - e.g. the WebSocket event API or the MQTT bridge

#### Connection (1): Publisher to PublishServer

Messages are queued for the PublishServer thread. Publishers never block and never execute subscriber code.

    Message parts:

    Part 1: Topic (in topic tree format)
        E.g. player.status.elapsed

    Part 2: Payload or Message in json serialization
        If empty (i.e. ``b''``), it means delete the topic sub-tree from cache. And instruct subscribers to do the same

    Part 3: Command
        Usually empty, i.e. ``b''``. If not empty the message is treated as command for the PublishServer
        and the message is not forwarded to subscribers. This third part of the message is never forwarded

#### Connection (2): PublishServer to Subscribers

Upon a new subscription, the current state for the subscribed topic tree is resent from cache to ALL subscribers!
Subscribers must subscribe to topics. Topics are treated as topic trees! Subscribing to a root tree will
also get you all the branch topics. To get everything, subscribe to ``''``

    Message parts delivered to subscribers:

    Part 1: Topic (in topic tree format, as bytes)
        E.g. player.status.elapsed

    Part 2: Payload or Message in json serialization (as bytes)
        If empty (i.e. b''), it means the subscriber must delete this key locally (not valid anymore)

Processes outside the Jukebox subscribe through the WebSocket event API (``/api/v1/events``).

### Design Rationales

**We have:**

* few subscribers                   --> Check!
* limited number of topics          --> Check!
* max ~10 messages per second       --> Check!
* small common state information    --> Check!
* only the server updates the state --> Check!

This means, we can use simple patterns:

* Cache the entire state in the PublishServer
* Re-send the entire state on-demand (and then even to every subscriber)
* Using the same channel: sends state to every subscriber

**Reliability considerations**

* Late joining client (or drop-off and re-join): get full state update
* Server crash etc: No special handling necessary, we are simple
  and don't need recovery in this case. Server will publish initial state
  after re-start
* Subscriber too slow: Its bounded queue drops new messages, the publishers are never blocked

**Start-up sequence:**

* Publisher plugin is first plugin to be loaded
* Messages published before the PublishServer starts are queued and processed once it runs

### Plugin interactions and usage

RPC can trigger through function call in components/publishing plugin that

* entire state is re-published  (from the cache)
* a specific topic tree is re-published (from the cache)

Plugins publishing state information should publish initial state at @plugin.finalize

> [!IMPORTANT]
> Do not directly instantiate the Publisher in your plugin module.
> Always go through :func:`publishing.get_publisher()`.

Plugin modules that want to know about the current state on event based updates create a
:class:`jukebox.publishing.subscriber.Subscriber` or register a callback with :func:`subscribe`.
"""

# Developer's notes:
#
# Every change of the cache and of the subscription list happens in the PublishServer thread. This keeps the
# order of cached state and updates consistent for every subscriber without additional locking.
#
# Nothing on the send path of the Publisher may emit log messages: logging can be streamed via the Publisher
# (see misc.loggingext.PubStreamHandler), and a log message inside send would cause an endless recursion.
#
# Options for later (if needed)
#   - Sequence number for clients to know they missed nothing
#   - Time to live (for auto-expiring topics)

import threading
import json
import logging
import queue
from typing import (Callable, Iterable, List, Optional)

logger = logging.getLogger('jb.pub.server')

# Maximum number of messages waiting for the PublishServer. Further messages are dropped (as a ZeroMQ PUB socket did
# when reaching its high water mark) so a stalled server cannot exhaust the memory
INBOX_SIZE = 10000

_CMD_SUBSCRIBE = b'subscribe'
_CMD_UNSUBSCRIBE = b'unsubscribe'
_CMD_RESEND = b'resend'
_CMD_CLOSE = b'close_server'

_inbox: queue.Queue = queue.Queue(maxsize=INBOX_SIZE)
_accepting = True


def _enqueue(item):
    """Queue an item for the PublishServer thread without blocking and without logging"""
    if not _accepting:
        return
    try:
        _inbox.put_nowait(item)
    except queue.Full:
        pass


class Subscription:
    """
    A subscription to topic trees of the PublishServer

    Received messages are handed to the callback in the PublishServer thread as a two-element list
    ``[topic: bytes, payload: bytes]``. The callback must return quickly and must not block.
    """
    def __init__(self, callback: Callable[[List[bytes]], None], topics: Optional[Iterable[str]] = None):
        self.callback = callback
        if topics is None:
            topics = ['']
        elif isinstance(topics, str):
            topics = [topics]
        self.topics = tuple(t.encode('utf-8') for t in topics)

    def matches(self, topic: bytes) -> bool:
        return any(topic.startswith(prefix) for prefix in self.topics)

    def close(self):
        """End this subscription"""
        unsubscribe(self)


def subscribe(callback: Callable[[List[bytes]], None], topics: Optional[Iterable[str]] = None) -> Subscription:
    """Subscribe to topic trees

    :param callback: Called in the PublishServer thread with ``[topic, payload]`` (both bytes) for every message
        of a subscribed topic tree. An empty payload revokes the topic.
    :param topics: Topic tree(s) to subscribe to. None subscribes to everything.
    :return: The subscription. Call :meth:`Subscription.close` to end it
    """
    subscription = Subscription(callback, topics)
    _enqueue((b'', subscription, _CMD_SUBSCRIBE))
    return subscription


def unsubscribe(subscription: Subscription):
    """End a subscription created by :func:`subscribe`"""
    _enqueue((b'', subscription, _CMD_UNSUBSCRIBE))


class LastValueCache:
    def __init__(self):
        self.cache = {}

    def update(self, topic: bytes, payload: bytes):
        if payload == b'':
            self.cache.pop(topic, None)
        else:
            self.cache[topic] = payload

    def items(self, topic: bytes):
        """Return all cached topic(s) belonging to topic tree"""
        return [(t, p) for t, p in self.cache.items() if t.startswith(topic)]


class PublishServer(threading.Thread):
    """
    The publish server that collects and caches messages from all publishers and
    forwards them to the subscribers

    Handles new subscriptions by sending out the cached state of the subscribed topics to **all** subscribers
    """
    def __init__(self):
        global _accepting
        super().__init__(name='PubServer')
        self.daemon = True
        self.cache = LastValueCache()
        self.subscriptions = []
        _accepting = True
        logger.debug("PublishServer initialized")

    def run(self):
        """Thread's activity"""
        while True:
            topic, message, cmd = _inbox.get()
            if cmd == _CMD_CLOSE:
                logger.info("Closing down publish server")
                # We don't send a going-down message here. That is up to the caller before issuing the cmd!
                break
            try:
                self.handle_message(topic, message, cmd)
            except Exception as error:
                # Must never stop the server thread. Logged at debug level only:
                # this message must not be published again by the logging publisher handler
                logger.debug(f"Ignoring failure while handling message: {error}")

    def handle_message(self, topic, message, cmd):
        """Handle incoming messages"""
        if cmd == b'':
            self.cache.update(topic, message)
            self._send(topic, message)
        elif cmd == _CMD_SUBSCRIBE:
            self.handle_subscription(message)
        elif cmd == _CMD_UNSUBSCRIBE:
            if message in self.subscriptions:
                self.subscriptions.remove(message)
        elif cmd == _CMD_RESEND:
            self._resend(topic)
        else:
            logger.warning(f"Ignoring unknown server command: {cmd}")

    def handle_subscription(self, subscription: Subscription):
        """Handle new subscribers"""
        if subscription not in self.subscriptions:
            self.subscriptions.append(subscription)
        for topic in subscription.topics:
            logger.info(f"New subscription for topic {topic}")
            self._resend(topic)

    def _resend(self, topic: bytes):
        # Send out all topic(s) belonging to topic tree
        for cached_topic, payload in self.cache.items(topic):
            self._send(cached_topic, payload)

    def _send(self, topic: bytes, payload: bytes):
        for subscription in tuple(self.subscriptions):
            if not subscription.matches(topic):
                continue
            try:
                subscription.callback([topic, payload])
            except Exception as error:
                # Drop the broken subscriber before logging, so the published log message cannot fail again
                self.subscriptions.remove(subscription)
                logger.error(f"Removed subscriber after failed delivery: {error.__class__.__name__}: {error}")


class Publisher:
    """
    The publisher that provides the functional interface to the application

    > [!NOTE]
    > * Always obtain the instance with :func:`publishing.get_publisher()`

    """
    def __init__(self, check_thread_owner=True):
        """
        :param check_thread_owner: Check if send() is always called from the correct thread. This is debug feature
        to keep the one-instance-per-thread usage of :func:`publishing.get_publisher()`. Leave it on!
        """
        # Do not emit ANY logging messages in this constructor!
        # There is an option to stream logging messages via Publisher and if the Publisher
        # creates a message during initialization we have an endless recursion!

        thread = threading.current_thread()
        self._creating_thread = None if check_thread_owner is None else thread
        self._recursion = 0

    def _send(self, topic: bytes, message: bytes, cmd: bytes):
        if self._creating_thread is not None and self._creating_thread != threading.current_thread():
            # Detect the recursion which creating a log message inside send creates and suppress it
            # We want the error message to appear also on the publisher stream, so we keep it and make do with the
            # recursion detection
            if self._recursion == 0:
                self._recursion += 1
                logger.error(f"Publish command from different thread '{threading.current_thread().name}' "
                             f"than publisher was created from '{self._creating_thread.name}'!")
            self._recursion = 0
        _enqueue((topic, message, cmd))

    def send(self, topic: str, payload):
        """Send out a message for topic"""
        self._send(topic.encode('utf-8'), json.dumps(payload).encode('utf-8'), b'')

    def revoke(self, topic: str):
        """Revoke a single topic element (not a topic tree!)"""
        self._send(topic.encode('utf-8'), b'', b'')

    # ----------------------------------------------------------------
    # The following are commands to the PublishServer
    # ----------------------------------------------------------------

    def resend(self, topic: Optional[str] = None):
        """Instructs the PublishServer to resend current status to all subscribers

        Not necessary to call after incremental updates or new subscriptions - that will happen automatically!"""
        logger.debug("Sending command 'resend' to PublishServer")
        if topic is None:
            topic = ''
        self._send(topic.encode('utf-8'), b'', _CMD_RESEND)

    def close_server(self):
        """Instructs the PublishServer to close itself down

        Messages published afterwards are discarded until a new PublishServer is created"""
        global _accepting
        logger.debug("Sending command 'close' to PublishServer")
        _accepting = False
        try:
            # Wait for room in a full inbox: the close command must not be dropped
            _inbox.put((b'', b'', _CMD_CLOSE), timeout=1)
        except queue.Full:
            logger.error("Could not send command 'close' to PublishServer: inbox is full")
