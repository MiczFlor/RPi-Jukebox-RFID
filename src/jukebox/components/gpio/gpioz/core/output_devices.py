# Copyright (c) See file LICENSE in project root folder
"""
Provides all supported output devices for the GPIOZ plugin.

For each device all constructor parameters can be set via the configuration file. Only exceptions
are the :attr:`name` and :attr:`pin_factory` which are set by internal mechanisms.

The devices a are a relatively thin wrapper around the GPIOZero devices with the same name.
We add a name property to be used for error log message and similar and a :func:`flash` function
to all devices. This function provides a unified API to all devices. This means it can be called for every device
with parameters for this device and optional parameters from another device. Unused/unsupported parameters
are silently ignored. This is done to reduce the amount of coding required for connectivity functions.

For examples how to use the devices from the configuration files, see
[GPIO: Output Devices](../../builders/gpio.md#output-devices).
"""

import logging
import threading
from typing import Optional, List, Sequence, Tuple

import gpiozero
from gpiozero.pins.mock import MockFactory
from gpiozero.threads import GPIOThread
from gpiozero.tones import Tone
from itertools import repeat

logger = logging.getLogger('jb.gpioz')


class NameMixin(object):
    def __init__(self, *args, name, **kwargs):
        super().__init__(*args, **kwargs)
        self._name = 'Unnamed' if name is None else name

    @property
    def name(self):
        return self._name


class LED(NameMixin, gpiozero.LED):
    """
    A binary LED

    :param pin: The GPIO pin which the LED is connected

    :param active_high: If :data:`true` the output pin will have a high logic level when the device is turned on.

    :param pin_factory: The GPIOZero pin factory. This parameter cannot be set through the configuration file

    :type name: str
    :param name: The name of the button for use in error messages. This parameter cannot be set explicitly
        through the configuration file
    """
    def __init__(self, pin=None, active_high=True, initial_value=False,
                 pin_factory=None, name=None):
        super().__init__(pin=pin, active_high=active_high, initial_value=initial_value, pin_factory=pin_factory, name=name)

    def flash(self, on_time=1, off_time=1, n=1, *, background=True, **ignored_kwargs):
        """Exactly like :func:`blink` but restores the original state after flashing the device

        :param float on_time:
            Number of seconds on. Defaults to 1 second.

        :param float off_time:
            Number of seconds off. Defaults to 1 second.

        :param n:
            Number of times to blink; :data:`None` means forever.

        :param bool background:
            If :data:`True` (the default), start a background thread to
            continue blinking and return immediately. If :data:`False`, only
            return when the blink is finished

        :param ignored_kwargs: Ignore all other keywords so this function can be called with identical
            parameters also for all other output devices
        """
        self._stop_blink()
        self._blink_thread = GPIOThread(
            self._flash_device, (on_time, off_time, n)
        )
        self._blink_thread.start()
        if not background:
            self._blink_thread.join()
            self._blink_thread = None

    def _flash_device(self, *args, **kwargs):
        current_value = self.value
        self._blink_device(*args, **kwargs)
        self._write(current_value)


class Buzzer(NameMixin, gpiozero.Buzzer):
    def __init__(self, pin=None, active_high=True, initial_value=False,
                 pin_factory=None, name=None):
        super().__init__(pin=pin, active_high=active_high, initial_value=initial_value, pin_factory=pin_factory, name=name)

    def flash(self, on_time=1, off_time=1, n=1, *, background=True, **ignored_kwargs):
        """Flash the device and restore the previous value afterwards"""
        self.blink(on_time, off_time, n, background=background)


class PWMLED(NameMixin, gpiozero.PWMLED):
    def __init__(
            self, pin=None, active_high=True, initial_value=0, frequency=100,
            pin_factory=None, name=None):
        super(PWMLED, self).__init__(pin=pin, active_high=active_high, initial_value=initial_value, frequency=frequency,
                                     pin_factory=pin_factory, name=name)

    def flash(self, on_time=1, off_time=1, n=1, *, fade_in_time=0, fade_out_time=0, background=True, **ignored_kwargs):
        """Flash the LED and restore the previous value afterwards"""
        self._stop_blink()
        self._blink_thread = GPIOThread(
            self._flash_device,
            (on_time, off_time, fade_in_time, fade_out_time, n)
        )
        self._blink_thread.start()
        if not background:
            self._blink_thread.join()
            self._blink_thread = None

    def _flash_device(self, *args, **kwargs):
        current_value = self.value
        self._blink_device(*args, **kwargs)
        self._write(current_value)


class RGBLED(NameMixin, gpiozero.RGBLED):
    def __init__(self, red=None, green=None, blue=None, active_high=True,
                 initial_value=(0, 0, 0), pwm=True, pin_factory=None, name=None):
        super().__init__(red=red, green=green, blue=blue, active_high=active_high,
                         initial_value=initial_value, pwm=pwm, pin_factory=pin_factory, name=name)

    def flash(
            self, on_time=1, off_time=1, *, fade_in_time=0, fade_out_time=0,
            on_color=(1, 1, 1), off_color=(0, 0, 0), n=None, background=True, **igorned_kwargs):
        """Flash the LED with :attr:`on_color` and restore the previous value afterwards"""

        if isinstance(self._leds[0], LED):
            if fade_in_time:
                raise ValueError('fade_in_time must be 0 with non-PWM RGBLEDs')
            if fade_out_time:
                raise ValueError('fade_out_time must be 0 with non-PWM RGBLEDs')
        self._stop_blink()
        self._blink_thread = GPIOThread(
            self._flash_device,
            (
                on_time, off_time, fade_in_time, fade_out_time,
                on_color, off_color, n
            )
        )
        self._blink_thread.start()
        if not background:
            self._blink_thread.join()
            self._blink_thread = None

    def _flash_device(self, *args, **kwargs):
        current_value = self.value
        self._blink_device(*args, **kwargs)
        for led, v in zip(self._leds, current_value):
            led._write(v)


#: SPI clock for WS2812 LEDs. One SPI byte encodes one LED bit, so an LED bit takes 1.25 µs
WS2812_SPI_HZ = 6_400_000
#: SPI bytes for an LED bit 0 (short high pulse) and 1 (long high pulse). Each byte ends low,
#: so a short pause between two bytes cannot turn a 0 into a 1
WS2812_BITS = (0xC0, 0xF8)
#: Low bytes in front of the data, so the first bit starts from a low line
WS2812_LEAD_BYTES = 4
#: Low bytes after the data: the LEDs take over the new colour after more than 300 µs low
WS2812_RESET_BYTES = 250
#: Most LEDs that fit into one transfer of the spidev driver (4096 bytes)
WS2812_MAX_COUNT = (4096 - WS2812_LEAD_BYTES - WS2812_RESET_BYTES) // 24

Color = Tuple[float, float, float]


def encode_ws2812(color: Color, count: int, brightness: float, order: str = 'GRB') -> bytes:
    """Encode one colour for *count* WS2812 LEDs as SPI data, including the reset

    :param color: Red, green and blue from 0 to 1
    :param brightness: Scales the colour, from 0 to 1
    :param order: Order in which the LEDs expect the colours. WS2812B LEDs use GRB
    """
    levels = dict(zip('RGB', (round(value * brightness * 255) for value in color)))
    pixel = bytes(WS2812_BITS[(levels[channel] >> shift) & 1] for channel in order for shift in range(7, -1, -1))
    return bytes(WS2812_LEAD_BYTES) + pixel * count + bytes(WS2812_RESET_BYTES)


def _check_color(color) -> Color:
    if isinstance(color, (str, bytes)) or not isinstance(color, Sequence) or len(color) != 3:
        raise ValueError(f"A colour has three values (red, green, blue), not {color!r}")
    if not all(isinstance(value, (int, float)) and 0 <= value <= 1 for value in color):
        raise ValueError(f"Colour values go from 0 to 1, not {color!r}")
    return tuple(float(value) for value in color)


class WS2812:
    """
    Addressable RGB LEDs (WS2812, WS2812B, NeoPixel) on the MOSI pin of an SPI bus

    Needs no root rights: the user needs access to ``/dev/spidevX.Y`` (group ``spi``). All LEDs show
    the same colour. See [Status light](../../builders/status-light.md) for wiring and setup.

    :param spi_bus: SPI bus. Bus 1 (``dtoverlay=spi1-1cs``) sends the data on GPIO 20
    :param spi_device: Chip select of the bus. The LEDs do not use it, but it reserves its pin
    :param count: Number of LEDs
    :param brightness: Scales all colours, from 0 to 1
    :param order: Order in which the LEDs expect the colours. WS2812B LEDs use GRB
    :param pin_factory: The GPIOZero pin factory. A mock factory only records the colours.
        This parameter cannot be set through the configuration file
    :param name: The name of the device for use in error messages. This parameter cannot be set explicitly
        through the configuration file
    """

    def __init__(self, spi_bus=1, spi_device=0, count=1, brightness=0.4, order='GRB', pin_factory=None, name=None):
        if not isinstance(count, int) or not 1 <= count <= WS2812_MAX_COUNT:
            raise ValueError(f"count must be between 1 and {WS2812_MAX_COUNT}, not {count!r}")
        if not isinstance(brightness, (int, float)) or not 0 <= brightness <= 1:
            raise ValueError(f"brightness must be between 0 and 1, not {brightness!r}")
        if not isinstance(order, str) or sorted(order.upper()) != ['B', 'G', 'R']:
            raise ValueError(f"order must contain R, G and B once each, e.g. 'GRB', not {order!r}")
        self._name = 'Unnamed' if name is None else name
        self._count = count
        self._brightness = float(brightness)
        self._order = order.upper()
        self._color: Color = (0.0, 0.0, 0.0)
        self._lock = threading.Lock()
        self._closed = False
        self._write_failed = False
        self._spi = None if isinstance(pin_factory, MockFactory) else self._open(spi_bus, spi_device)
        self.off()

    def _open(self, bus, device):
        path = f"/dev/spidev{bus}.{device}"
        try:
            import spidev
        except ImportError:
            logger.error(f"({self._name}) The status light needs the Python package 'spidev'. "
                         f"Install it in the Phoniebox environment: pip install spidev")
            return None
        spi = spidev.SpiDev()
        try:
            spi.open(bus, device)
        except FileNotFoundError:
            logger.error(f"({self._name}) {path} does not exist. Enable the SPI bus in /boot/firmware/config.txt "
                         f"(SPI1: 'dtoverlay=spi1-1cs') and reboot")
            return None
        except PermissionError:
            logger.error(f"({self._name}) No permission to use {path}. Add the user to the group 'spi'")
            return None
        except OSError as error:
            logger.error(f"({self._name}) Cannot open {path}: {error}")
            return None
        spi.mode = 0
        spi.max_speed_hz = WS2812_SPI_HZ
        return spi

    @property
    def name(self):
        return self._name

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def color(self) -> Color:
        """The colour of all LEDs as (red, green, blue), each from 0 to 1"""
        return self._color

    @color.setter
    def color(self, value):
        color = _check_color(value)
        with self._lock:
            if self._closed:
                return
            self._write(color)

    #: Same as :attr:`color`, like :class:`RGBLED`
    value = color

    @property
    def is_lit(self) -> bool:
        return any(self._color)

    def on(self):
        """White"""
        self.color = (1, 1, 1)

    def off(self):
        self.color = (0, 0, 0)

    def close(self):
        """Switch the LEDs off and release the SPI bus"""
        with self._lock:
            if self._closed:
                return
            self._write((0.0, 0.0, 0.0))
            self._closed = True
            if self._spi is not None:
                self._spi.close()
                self._spi = None

    def _write(self, color: Color):
        self._color = color
        if self._spi is None:
            return
        try:
            self._spi.writebytes2(encode_ws2812(color, self._count, self._brightness, self._order))
            self._write_failed = False
        except OSError as error:
            if not self._write_failed:
                logger.error(f"({self._name}) Writing to the LEDs failed: {error}")
            self._write_failed = True


class TonalBuzzer(NameMixin, gpiozero.TonalBuzzer):
    def __init__(self, pin=None, initial_value=None, mid_tone=Tone("A5"),
                 octaves=2, pin_factory=None, name=None):
        super().__init__(pin=pin, initial_value=initial_value, mid_tone=mid_tone, octaves=octaves,
                         pin_factory=pin_factory, name=name)
        self._blink_thread = None
        self._controller = None

    def flash(self, on_time=1, off_time=1, n=1, *, tone=None, background=True, **ignored_kwargs):
        """Play the tone :data:`tone` for :attr:`n` times"""
        tone = tone if tone is not None else self.mid_tone
        self._stop_blink()
        self._blink_thread = GPIOThread(
            self._flash_device, (on_time, off_time, n, tone)
        )
        self._blink_thread.start()
        if not background:
            self._blink_thread.join()
            self._blink_thread = None

    def _stop_blink(self):
        if getattr(self, '_controller', None):
            self._controller._stop_blink(self)
        self._controller = None
        if getattr(self, '_blink_thread', None):
            self._blink_thread.stop()
        self._blink_thread = None

    def _flash_device(self, on_time, off_time, n, tone):
        iterable = repeat(0) if n is None else repeat(0, n)
        for _ in iterable:
            self.play(tone)
            if self._blink_thread.stopping.wait(on_time):
                break
            self.stop()
            if self._blink_thread.stopping.wait(off_time):
                break

    def melody(self, on_time=0.2, off_time=0.05, *, tone: Optional[List[Tone]] = None, background=True):
        """Play a melody from the list of tones in :attr:`tone`"""
        if tone is None:
            tone = ['A4', 'C5', 'D5']
        self._stop_blink()
        self._blink_thread = GPIOThread(
            self._melody_device, (on_time, off_time, tone)
        )
        self._blink_thread.start()
        if not background:
            self._blink_thread.join()
            self._blink_thread = None

    def _melody_device(self, on_time, off_time, tone):
        for idx in tone:
            self.play(idx)
            if self._blink_thread.stopping.wait(on_time):
                break
            self.stop()
            if self._blink_thread.stopping.wait(off_time):
                break
