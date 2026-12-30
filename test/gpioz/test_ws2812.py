import logging
import sys
import types

import pytest
from gpiozero.pins.mock import MockFactory

from components.gpio.gpioz.core import output_devices
from components.gpio.gpioz.core.output_devices import WS2812, encode_ws2812

ZERO, ONE = 0xC0, 0xF8
LEAD = bytes(4)
RESET = bytes(250)


def bits(value):
    return bytes(ONE if value & (1 << shift) else ZERO for shift in range(7, -1, -1))


class FakeSpiDev:
    instances = []
    open_error = None

    def __init__(self):
        self.frames = []
        self.opened = None
        self.closed = False
        self.mode = None
        self.max_speed_hz = None
        FakeSpiDev.instances.append(self)

    def open(self, bus, device):
        if FakeSpiDev.open_error is not None:
            raise FakeSpiDev.open_error
        self.opened = (bus, device)

    def writebytes2(self, data):
        self.frames.append(bytes(data))

    def close(self):
        self.closed = True


@pytest.fixture
def spidev(monkeypatch):
    FakeSpiDev.instances = []
    FakeSpiDev.open_error = None
    module = types.ModuleType('spidev')
    module.SpiDev = FakeSpiDev
    monkeypatch.setitem(sys.modules, 'spidev', module)
    return FakeSpiDev


def test_encodes_each_bit_as_one_spi_byte_in_grb_order():
    frame = encode_ws2812((1, 0, 0), count=1, brightness=1.0)

    assert frame == LEAD + bits(0) + bits(255) + bits(0) + RESET


def test_reset_keeps_the_line_low_for_more_than_300_microseconds():
    low_bits = len(RESET) * 8

    assert low_bits / output_devices.WS2812_SPI_HZ > 300e-6


def test_brightness_scales_the_color():
    frame = encode_ws2812((1, 0.5, 0), count=1, brightness=0.3)

    assert frame[4:28] == bits(38) + bits(76) + bits(0)


def test_order_and_count():
    frame = encode_ws2812((0, 0, 1), count=3, brightness=1.0, order='RGB')

    assert frame == LEAD + (bits(0) + bits(0) + bits(255)) * 3 + RESET


def test_device_writes_the_color_to_spi(spidev):
    led = WS2812(spi_bus=1, spi_device=0, count=2, brightness=0.5, name='Light')
    spi = spidev.instances[0]

    led.color = (0, 1, 0)

    assert spi.opened == (1, 0)
    assert spi.mode == 0
    assert spi.max_speed_hz == output_devices.WS2812_SPI_HZ
    assert spi.frames[-1] == encode_ws2812((0, 1, 0), count=2, brightness=0.5)
    assert led.color == (0, 1, 0)
    assert led.value == (0, 1, 0)
    assert led.is_lit
    assert led.name == 'Light'


def test_device_starts_dark_and_switches_on_and_off(spidev):
    led = WS2812()
    spi = spidev.instances[0]
    assert spi.frames == [encode_ws2812((0, 0, 0), count=1, brightness=0.4)]

    led.on()
    assert led.color == (1, 1, 1)
    led.off()
    assert led.color == (0, 0, 0)
    assert not led.is_lit
    led.value = (1, 0, 0)
    assert spi.frames[-1] == encode_ws2812((1, 0, 0), count=1, brightness=0.4)


def test_close_switches_off_and_releases_the_bus(spidev):
    led = WS2812()
    spi = spidev.instances[0]
    led.on()

    led.close()
    led.close()

    assert spi.frames[-1] == encode_ws2812((0, 0, 0), count=1, brightness=0.4)
    assert spi.closed
    assert led.closed


def test_missing_spi_device_is_logged_and_the_light_stays_dark(spidev, caplog):
    spidev.open_error = FileNotFoundError(2, 'No such file or directory')

    with caplog.at_level(logging.ERROR):
        led = WS2812(spi_bus=1, name='Light')
        led.color = (1, 0, 0)

    assert 'dtoverlay=spi1-1cs' in caplog.text
    assert led.color == (1, 0, 0)


def test_missing_permission_names_the_spi_group(spidev, caplog):
    spidev.open_error = PermissionError(13, 'Permission denied')

    with caplog.at_level(logging.ERROR):
        WS2812(name='Light')

    assert "group 'spi'" in caplog.text


def test_missing_spidev_package_is_logged(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, 'spidev', None)

    with caplog.at_level(logging.ERROR):
        led = WS2812(name='Light')
        led.on()

    assert 'spidev' in caplog.text


def test_mock_pin_factory_records_colors_without_spi(spidev):
    led = WS2812(pin_factory=MockFactory(), name='Light')

    led.color = (0, 0, 1)

    assert spidev.instances == []
    assert led.color == (0, 0, 1)


@pytest.mark.parametrize('kwargs', [
    {'count': 0}, {'count': 1000}, {'brightness': 1.5}, {'brightness': -0.1}, {'order': 'GRX'}, {'order': 'GGB'}])
def test_invalid_settings_are_rejected(spidev, kwargs):
    with pytest.raises(ValueError):
        WS2812(**kwargs)


@pytest.mark.parametrize('color', [(1, 0), (2, 0, 0), (-1, 0, 0), 'red'])
def test_invalid_colors_are_rejected(spidev, color):
    led = WS2812()

    with pytest.raises(ValueError):
        led.color = color
