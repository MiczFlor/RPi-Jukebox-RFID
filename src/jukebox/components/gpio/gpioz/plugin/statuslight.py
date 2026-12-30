# Copyright (c) See file LICENSE in project root folder
"""
Connect a status light to the Phoniebox events

Use it as connect function of a :class:`WS2812` or :class:`RGBLED` output device:
``connect: gpio.gpioz.plugin.statuslight.connect``. The optional ``status_light`` section of the
device changes the colours. See [Status light](../../builders/status-light.md).
"""

import logging
from typing import Callable, List

import components.gpio.gpioz.plugin
import components.player
import components.recorder.events
import components.rfid.reader
import components.volume
import jukebox.cfghandler
from components.gpio.gpioz.core.output_devices import RGBLED, WS2812
from components.gpio.gpioz.core.statuslight import StatusLight, parse_config
from components.rfid.reader import RfidCardDetectState

logger = logging.getLogger('jb.gpioz.statuslight')
cfg_gpio = jukebox.cfghandler.get_handler('gpioz')

#: All connected status lights
lights: List[StatusLight] = []


def connect(device):
    """
    Show the Phoniebox state on the device: a colour while it runs, the recorder states, and short
    signals for cards, player commands, the volume limits and the recorder

    Compatible devices:

    * :class:`components.gpio.gpioz.core.output_devices.WS2812`
    * :class:`components.gpio.gpioz.core.output_devices.RGBLED`
    """
    if not isinstance(device, (WS2812, RGBLED)):
        logger.error(f"({device.name}) A status light needs a WS2812 or RGBLED device, "
                     f"not '{device.__class__.__name__}'")
        return
    config = cfg_gpio.getn('output_devices', device.name, 'status_light', default=None)
    light = StatusLight(device, parse_config(config, device.name))

    def on_service(status):
        light.set_running(status == 1)

    def on_card(card_id, state):
        if state == RfidCardDetectState.isRegistered:
            light.signal('card_known')
        elif state == RfidCardDetectState.isUnkown:
            light.signal('card_unknown')

    _register(device, 'service status', lambda: components.gpio.gpioz.plugin.service_is_running_callbacks, on_service)
    _register(device, 'RFID cards', lambda: components.rfid.reader.rfid_card_detect_callbacks, on_card)
    _register(device, 'player commands', lambda: components.player.playback_command_callbacks,
              light.on_playback_command)
    _register(device, 'volume changes', lambda: components.volume.volume_control.on_volume_change_callbacks,
              light.on_volume_change)
    _register(device, 'recorder states', lambda: components.recorder.events.state_callbacks,
              light.set_recorder_state)
    _register(device, 'recorder events', lambda: components.recorder.events.event_callbacks,
              light.on_recorder_event)
    light.start()
    lights.append(light)


def _register(device, source: str, handler: Callable, callback: Callable) -> None:
    """Register *callback* with the handler that *handler* returns. A missing source only logs an error"""
    try:
        handler().register(callback)
    except Exception as error:
        logger.error(f"({device.name}) The status light cannot follow the {source}: "
                     f"{error.__class__.__name__}: {error}")
