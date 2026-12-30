# Status light

An addressable RGB LED (WS2812, WS2812B, NeoPixel), a short LED strip of them, or a plain RGB LED shows what the Phoniebox is doing:

* a steady colour while the Phoniebox runs
* the recorder: red flashing while it waits for a card, red while it records, red flashing while paused, a green confirmation when the recording is saved
* short blinks when a card is read, a player command runs (from a button, a card or the Web App) or the volume reaches its limit

The Phoniebox drives WS2812 LEDs through the SPI bus. That needs no root rights and no extra service.

## What the light shows

The light has two layers. The **mode** is the steady state. A **signal** is a short sequence on top of it. Afterwards the mode shows again. A new signal replaces a running one.

| Event | When | Default |
| --- | --- | --- |
| `running` | The Phoniebox runs | white |
| `recorder_armed` | The Record card was tapped, the recorder waits for a card | red, flashing |
| `recorder_recording` | Recording | red |
| `recorder_paused` | Recording paused | red, flashing |
| `recorder_erase` | The Eraser card was tapped, waiting for the card to erase | orange, flashing |
| `card_known` | A registered card was read | green, 1 blink |
| `card_unknown` | An unknown card was read | red, 2 blinks |
| `play`, `resume` | Playback starts or resumes | green, 1 blink |
| `pause`, `stop` | Playback pauses or stops | orange, 1 blink |
| `toggle`, `next`, `prev` | Play/pause toggle, next or previous song | blue, 1 blink |
| `volume_limit` | The volume reached its minimum or maximum | orange, 2 blinks |
| `recorder_saved` | A recording was saved | green for 1.5 seconds |
| `recorder_nope` | The recorder cannot do that now, or the card already has a recording | red, 2 blinks |
| `recorder_error` | Something went wrong in the recorder | red, 3 blinks |

The first five events are modes, the others are signals. Recorder modes take priority over `running`. When the Phoniebox stops, the light switches off. Cards that the recorder uses (the card a recording goes onto, the card to erase) do not blink, because the recorder shows its own state.

## Wiring

WS2812 LEDs have three connections. Connect them to these pins:

| LED | Raspberry Pi |
| --- | --- |
| 5V | 5V (pin 2 or 4) |
| GND | GND (e.g. pin 39) |
| DIN (data in) | GPIO 20 (pin 38) |

Use the **DIN** side of the LED or strip. The other side (DOUT) leads to the next LED.

* One LED or a few LEDs can take their power from the Raspberry Pi. Each LED draws up to 60 mA at full white. For more than about 8 LEDs, use a separate 5 V power supply and connect its GND to the Raspberry Pi GND.
* Most WS2812B LEDs accept the 3.3 V data signal of the Raspberry Pi. If the colours flicker, keep the data wire short or add a level shifter (e.g. 74AHCT125).

> [!IMPORTANT]
> The SPI bus 1 reserves GPIO 18, 19, 20 and 21. You cannot use these pins for buttons or other devices.
> I2S sound cards (e.g. HiFiBerry boards) use the same pins, so they cannot be combined with SPI bus 1.

## System setup

Add these lines to `/boot/firmware/config.txt` and reboot:

```text
# Status light: SPI bus 1, data on GPIO 20
dtoverlay=spi1-1cs
# SPI bus 1 follows the core clock, so keep it constant
core_freq_min=400
```

After the reboot, `/dev/spidev1.0` exists. The Phoniebox user needs to be in the group `spi`, which is the default on Raspberry Pi OS. Check with:

```bash
ls -l /dev/spidev1.0
groups
```

The status light needs the Python package `spidev`. The installation includes it.

> [!NOTE]
> SPI bus 0 (`dtparam=spi=on`, data on GPIO 10, pin 19) works as well with `spi_bus: 0`, but only if nothing else uses it.
> The RC522 RFID reader uses SPI bus 0: everything sent to the reader would also reach the LEDs.

## Configuration

Enable GPIO in `shared/settings/jukebox.yaml` (see [GPIO Recipes](./gpio.md#enabling-gpio)) and add the status light to `shared/settings/gpio.yaml`:

```yml
pin_factory:
  type: rpigpio.RPiGPIOFactory
output_devices:
  StatusLight:
    type: WS2812
    kwargs:
      spi_bus: 1
      count: 1
      brightness: 0.4
    connect: gpio.gpioz.plugin.statuslight.connect
```

Restart the Phoniebox (`systemctl --user restart jukebox-daemon`).

The settings in `kwargs`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `spi_bus` | `1` | SPI bus. Bus 1 sends the data on GPIO 20 |
| `spi_device` | `0` | Chip select of the bus. The LEDs do not use it |
| `count` | `1` | Number of LEDs, up to 160. All LEDs show the same colour |
| `brightness` | `0.4` | Scales all colours, from 0 to 1 |
| `order` | `GRB` | Colour order of the LEDs. WS2812B LEDs use `GRB`. If red and green are swapped, try `RGB` |

### Changing the colours

Add a `status_light` section to the device. Each event from the table above takes:

* `off`: the event shows nothing
* a colour: `white`, `red`, `green`, `blue`, `orange`, `yellow`, `purple`, `cyan`, `off`, or `[red, green, blue]` with values from 0 to 255. The pattern stays the default
* settings: `color`, `pattern`, `times`, `seconds`, `on_time`, `off_time`

Modes use the patterns `solid` and `flashing`. Signals use `blink` (with `times`) and `hold` (with `seconds`). `on_time` and `off_time` set the rhythm of `flashing` and `blink`, by default 0.25 seconds each.

```yml
output_devices:
  StatusLight:
    type: WS2812
    kwargs:
      spi_bus: 1
      count: 1
    connect: gpio.gpioz.plugin.statuslight.connect
    status_light:
      running: [255, 180, 100]
      card_unknown: {color: purple, pattern: blink, times: 3}
      recorder_saved: {color: green, pattern: hold, seconds: 2}
      recorder_armed: {color: red, pattern: flashing, on_time: 0.1, off_time: 0.1}
      volume_limit: off
```

Invalid settings are logged and keep their default.

### Plain RGB LED

An RGB LED with one pin per colour works too:

```yml
output_devices:
  StatusLight:
    type: RGBLED
    kwargs:
      red: 22
      green: 23
      blue: 27
    connect: gpio.gpioz.plugin.statuslight.connect
```

## Troubleshooting

Check the log `shared/logs/app.log` for lines with `StatusLight`:

* `/dev/spidev1.0 does not exist`: the `dtoverlay` line is missing in `config.txt`, or the Raspberry Pi has not been rebooted since.
* `No permission to use /dev/spidev1.0`: add the user to the group `spi` (`sudo usermod -aG spi <user>`) and log in again.
* `needs the Python package 'spidev'`: install it in the Phoniebox environment: `~/RPi-Jukebox-RFID/.venv/bin/pip install spidev`.

If the LED stays dark without an error, check that DIN (not DOUT) is connected to GPIO 20. If the colours are wrong or random, check `order` and `core_freq_min`.
