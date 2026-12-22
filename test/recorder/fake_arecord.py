"""Stand-in for arecord in tests: writes silence to stdout until SIGINT or the -d limit

Set FAKE_ARECORD_EXIT to exit immediately with that exit code instead.
Set FAKE_ARECORD_START_DELAY to start that many seconds late, like on a slow machine.
"""
import os
import signal
import sys
import time

if 'FAKE_ARECORD_EXIT' in os.environ:
    sys.exit(int(os.environ['FAKE_ARECORD_EXIT']))
time.sleep(float(os.environ.get('FAKE_ARECORD_START_DELAY', '0')))

args = sys.argv[1:]
limit = float(args[args.index('-d') + 1])
rate = int(args[args.index('-r') + 1])
stopped = False


def stop(signum, frame):
    global stopped
    stopped = True


signal.signal(signal.SIGINT, stop)
chunk = b'\0\0' * (rate // 20)
started = time.monotonic()
while not stopped and time.monotonic() - started < limit:
    sys.stdout.buffer.write(chunk)
    sys.stdout.buffer.flush()
    time.sleep(0.05)
