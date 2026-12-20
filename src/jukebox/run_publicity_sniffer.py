#!/usr/bin/env python
"""
A command line tool that monitors all messages being sent out from the
Jukebox via the publishing interface.  Received messages are printed in the console.
Mainly used for debugging.

Connects to the WebSocket event API of the Jukebox (``/api/v1/events``).
"""
import argparse
import asyncio
import json
import logging

import tornado.websocket

import misc.loggingext

logger = misc.loggingext.configure_default(logging.WARNING)
topic_width = 40
default_port = 5556


def event_url(port):
    return f"ws://localhost:{port}/api/v1/events"


def format_message(message):
    """Format an event API message as console line"""
    if message.get('type') == 'revoke':
        payload = ''
    else:
        payload = message.get('data')
    return f"{message.get('topic'):{topic_width}}: {payload}"


async def sniff(url, topics):
    websocket = await tornado.websocket.websocket_connect(url)
    websocket.write_message(json.dumps({'type': 'subscribe', 'topics': topics}))
    while True:
        message = await websocket.read_message()
        if message is None:
            print(">>> Connection closed by the Jukebox")
            return
        # Flush: the output is often piped into other tools
        print(format_message(json.loads(message)), flush=True)


def main(url, topics):
    try:
        asyncio.run(sniff(url, topics))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    url = event_url(default_port)
    argparser = argparse.ArgumentParser(
        description='The Jukebox Publisher sniffer tool',
        epilog=f'Default connection: {url}\nExample:\n$ {__file__} -t 5556 -k core host',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    port_group = argparser.add_mutually_exclusive_group()
    port_group.add_argument("-t", "--tcp",
                            help=f"Connect to the Jukebox API on localhost PORT [default: {default_port}]",
                            nargs='?', const=default_port,
                            metavar="PORT", default=None)
    port_group.add_argument("-a", "--address",
                            help=f"URL of the event API [default: {url}]",
                            metavar="URL", default=None)

    argparser.add_argument('-k', '--topics', metavar='TOPIC',
                           help="Subscribe to this topic tree(s). If omitted all topics are subscribed.",
                           nargs='+',
                           default=[''])
    args = argparser.parse_args()

    if args.tcp is not None:
        url = event_url(args.tcp)
    if args.address is not None:
        url = args.address

    print(f">>> Sniffer Client connect on {url} for topics '{args.topics}'\n\n")

    main(url, args.topics)

    print("\n\n>>> Sniffer Client exited!")
