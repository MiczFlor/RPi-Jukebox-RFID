#!/usr/bin/env python3
"""Generate the default recorder feedback sounds (short sine tones) as WAV files

Usage: python tools/generate_recorder_sounds.py [output_dir]

Default output directory: resources/audio/recorder
"""

import math
import struct
import sys
import wave
from pathlib import Path

RATE = 22050
AMPLITUDE = 0.45
FADE_SEC = 0.006

#: Each sound is a sequence of (frequency in Hz, duration in seconds). Frequency 0 is silence
SOUNDS = {
    'armed': [(660, 0.12), (880, 0.16)],
    'start': [(880, 0.08), (0, 0.06), (880, 0.08), (0, 0.06), (1320, 0.22)],
    'paused': [(880, 0.12), (660, 0.18)],
    'resumed': [(660, 0.12), (990, 0.18)],
    'saved': [(523, 0.1), (659, 0.1), (784, 0.22)],
    'cancelled': [(784, 0.12), (523, 0.22)],
    'nope': [(220, 0.12), (0, 0.05), (220, 0.12)],
    'card_full': [(440, 0.1), (0, 0.06), (440, 0.1), (0, 0.06), (440, 0.1)],
    'erase_armed': [(880, 0.12), (440, 0.25)],
    'erase_confirm': [(440, 0.2), (0, 0.08), (440, 0.2)],
    'erased': [(784, 0.08), (659, 0.08), (523, 0.08), (392, 0.2)],
    'error': [(196, 0.45)],
}


def tone(frequency, seconds):
    count = int(RATE * seconds)
    fade = max(1, int(RATE * FADE_SEC))
    for index in range(count):
        if frequency == 0:
            yield 0
            continue
        envelope = min(1.0, index / fade, (count - index) / fade)
        yield int(32767 * AMPLITUDE * envelope * math.sin(2 * math.pi * frequency * index / RATE))


def write(path, parts):
    samples = [sample for frequency, seconds in parts for sample in tone(frequency, seconds)]
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(struct.pack(f'<{len(samples)}h', *samples))


def main(argv):
    default = Path(__file__).resolve().parents[1] / 'resources' / 'audio' / 'recorder'
    output = Path(argv[1]) if len(argv) > 1 else default
    output.mkdir(parents=True, exist_ok=True)
    for name, parts in SOUNDS.items():
        write(output / f'{name}.wav', parts)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
