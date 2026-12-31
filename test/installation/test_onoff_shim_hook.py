"""The shutdown hook that cuts the power through the Pimoroni OnOff SHIM"""
import os
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[2] / 'resources' / 'system' / 'onoff-shim-poweroff'

FAKE_PINCTRL = r'''#!/bin/sh
echo "pinctrl $*" >> "$CALLS"
if [ "$1" = get ]; then
    # Each read takes the next button state from $FAKE_BUTTON_STATES (lo = pressed), the last one stays
    states="$FAKE_BUTTON_STATES"
    state=$(head -n 1 "$states")
    if [ "$(wc -l < "$states")" -gt 1 ]; then
        tail -n +2 "$states" > "$states.next" && mv "$states.next" "$states"
    fi
    echo "$2: ip    -- | $state // GPIO$2 = input"
fi
'''
FAKE_SLEEP = '#!/bin/sh\necho "sleep $*" >> "$CALLS"\n'

PULSES = ['pinctrl set 4 op dh', 'sleep 0.2', 'pinctrl set 4 op dl', 'sleep 2'] * 5


@pytest.fixture
def hook(tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for name, content in (('pinctrl', FAKE_PINCTRL), ('sleep', FAKE_SLEEP)):
        (bin_dir / name).write_text(content)
        (bin_dir / name).chmod(0o755)
    calls = tmp_path / 'calls'
    button = tmp_path / 'button'

    def run(argument, button_states=('hi',), pinctrl=bin_dir / 'pinctrl'):
        calls.write_text('')
        button.write_text('\n'.join(button_states) + '\n')
        result = subprocess.run(
            ['sh', str(HOOK), argument],
            env={**os.environ, 'PATH': f'{bin_dir}{os.pathsep}{os.environ["PATH"]}',
                 'PINCTRL': str(pinctrl), 'CALLS': str(calls), 'FAKE_BUTTON_STATES': str(button)},
            capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return calls.read_text().splitlines()

    return run


def test_hook_is_executable():
    assert os.access(HOOK, os.X_OK)


@pytest.mark.parametrize('argument', ['reboot', 'halt', 'kexec'])
def test_only_a_power_off_cuts_the_power(hook, argument):
    assert hook(argument) == []


def test_power_off_pulls_gpio_4_low_repeatedly(hook):
    assert hook('poweroff') == ['pinctrl get 17'] + PULSES


def test_waits_until_the_button_is_released(hook):
    calls = hook('poweroff', button_states=('lo', 'lo', 'lo', 'hi'))

    assert calls[:7] == ['pinctrl get 17', 'sleep 1'] * 3 + ['pinctrl get 17']
    assert calls[7:] == PULSES


def test_cuts_the_power_anyway_when_the_button_stays_pressed(hook):
    calls = hook('poweroff', button_states=('lo',))

    assert calls[:60] == ['pinctrl get 17', 'sleep 1'] * 30
    assert calls[60:] == PULSES


def test_does_nothing_without_pinctrl(hook, tmp_path):
    assert hook('poweroff', pinctrl=tmp_path / 'missing') == []
