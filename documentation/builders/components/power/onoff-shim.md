# OnOff SHIM by Pimoroni

The OnOff SHIM from Pimoroni lets you switch your Raspberry Pi on and shut it
down safely with a button. When the Phoniebox shuts down from an RFID card or
the Web App, the SHIM cuts the power as well, and a press on the button
switches it on again.

* Press the button to switch the Phoniebox on.
* Hold the button for 1 second to shut it down. After the shutdown, the SHIM
  cuts the power.

## Installation

Choose **Pimoroni OnOff SHIM** when the installer asks for a power button, or
set `ENABLE_ONOFF_SHIM=true` in an
[answer file](../../installation.md#install-without-questions). The SHIM works
after the reboot at the end of the installation.

The installer adds these lines to `/boot/firmware/config.txt`:

```text
[all]
# Phoniebox: Pimoroni OnOff SHIM
dtoverlay=gpio-shutdown,gpio_pin=17,active_low=1,gpio_pull=up,debounce=1000
dtoverlay=gpio-poweroff,gpiopin=4,active_low=1,input=1
```

Both are device tree overlays of the Raspberry Pi firmware, so no extra
software runs in the background. `gpio-shutdown` shuts the Pi down when the
button is held, `gpio-poweroff` cuts the power once the shutdown is complete.

The installer also adds the shutdown hook
`/usr/lib/systemd/system-shutdown/onoff-shim-poweroff`. It runs as the very
last step of a power-off, when all files are saved, and tells the SHIM to cut
the power. Without it, the Pi sometimes stays on after the shutdown (red LED
on, green LED off) and can only be switched on again by unplugging it. That
happens when the button is still held or pressed again at the end of the
shutdown, or when the Pi halts before `gpio-poweroff` cuts the power. The hook
waits until the button is released and then repeats the power-off signal a
few times.

To add the SHIM to an existing Phoniebox, add the same lines at the end of
`/boot/firmware/config.txt`, install the shutdown hook and reboot:

```bash
sudo nano /boot/firmware/config.txt
sudo install -D -m 755 ~/RPi-Jukebox-RFID/resources/system/onoff-shim-poweroff \
  /usr/lib/systemd/system-shutdown/onoff-shim-poweroff
sudo reboot
```

If the Phoniebox already uses the SHIM and sometimes does not switch off,
update it and install the shutdown hook with the `install` command above. No
reboot is needed.

> [!IMPORTANT]
> The SHIM uses GPIO 4 and GPIO 17. Do not use them for buttons or LEDs in the
> [GPIO configuration](../../gpio.md) or for a 1-Wire sensor. If
> `config.txt` already has a `gpio-shutdown` or `gpio-poweroff` overlay or a
> 1-Wire overlay on GPIO 4, the installer leaves it unchanged and says so at
> the end of the installation.

## How to manually wire OnOff SHIM

The OnOff SHIM comes with a 12-PIN header which needs soldering. If you want to spare some GPIO pins for other purposes, you can individually wire the OnOff SHIM with the Raspberry Pi. Below you can find a table of Pins to be connected.

| Board pin name | Board pin | Physical RPi pin | RPi pin name |
|----------------|-----------|------------------|--------------|
| 3.3V           | 1         | 1, 17            | 3V3 power    |
| 5V             | 2         | 2                | 5V power     |
| 5V             | 4         | 4                | 5V power     |
| GND            | 6         | 6, 9, 20, 25     | Ground       |
| GPLCLK0        | 7         | 7                | GPIO4        |
| GPIO17         | 11        | 11               | GPIO17       |

* More information can be found here: <https://pinout.xyz/pinout/onoff_shim>

## Assembly options

![OnOffShim soldered on a Raspberry Pi](https://cdn.review-images.pimoroni.com/upload-b6276a310ccfbeae93a2d13ec19ab83b-1617096824.jpg?width=640)
