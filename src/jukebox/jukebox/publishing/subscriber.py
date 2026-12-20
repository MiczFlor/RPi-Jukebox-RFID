"""
Blocking subscriber for the Jukebox publishing interface

For plugin modules inside the Jukebox that want to process published messages in their own thread.
Processes outside the Jukebox use the WebSocket event API (``/api/v1/events``) instead.
"""
import logging
import json
import queue
from typing import (Iterable, Optional)

import jukebox.publishing.server as server

logger = logging.getLogger('jb.pub.subscriber')

# Messages a subscriber holds before dropping new ones (the default ZeroMQ high water mark)
QUEUE_SIZE = 1000


class Subscriber:
    def __init__(self, topics: Optional[Iterable[str]] = None, queue_size: int = QUEUE_SIZE):
        """
        :param topics: Topic tree(s) to subscribe to. None subscribes to everything.
        :param queue_size: Number of messages to hold until they are received. Further messages are dropped.
        """
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._subscription = server.subscribe(self._deliver, topics)
        logger.debug(f"Subscriber initialized for topics {topics}")

    def _deliver(self, message):
        try:
            self._queue.put_nowait(message)
        except queue.Full:
            pass

    def receive(self, timeout: Optional[float] = None):
        """Wait for the next message and return it as ``[topic, payload]``

        An empty payload (``''``) means the topic has been revoked.

        :param timeout: Seconds to wait. None waits forever.
        :raises queue.Empty: No message arrived within timeout
        """
        [topic, message] = self._queue.get(timeout=timeout)
        if message == b'':
            logger.debug(f"Revocation request for topic: {topic}")
            return [topic.decode('utf-8'), '']
        return [topic.decode('utf-8'), json.loads(message.decode('utf-8'))]

    def close(self):
        """End the subscription"""
        self._subscription.close()
