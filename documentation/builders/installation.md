# Installing Phoniebox future3

## Install Raspberry Pi OS Lite

> [!IMPORTANT]
> All Raspberry Pi models are supported. For sufficient performance, **we recommend Pi 2, 3 or Zero 2** (`ARMv7` models). Because Pi 1 or Zero 1 (`ARMv6` models) have limited resources, they are slower (during installation and start up procedure) and might require a bit more work! Pi 4 and 5 are an excess ;-)

Before you can install the Phoniebox software, you need to prepare your Raspberry Pi.

This instruction uses the official [Raspberry Pi Imager](https://www.raspberrypi.com/software/). We recommend using the latest **Raspberry Pi OS Lite** image - Trixie.

### Raspberry Pi Imager

1. Connect a Micro SD card to your computer (preferable an SD card with high read throughput)
1. Start the Raspberry Pi Imager
1. Model: select "No filtering"
1. OS: select **Raspberry Pi OS (other)** and then **Raspberry Pi OS Lite** (64 bit, 32 bit should also work) - the version without Desktop environment
1. Storage: Select your Micro SD card (your card will be formatted)
1. Customize:
    * Hostname: choose hostname for the network (e.g. "phoniebox")
    * Localization: choose according to your location
    * User: choose a username and a password
    * Wifi: provide your wifi settings
    * Remote: enable SSH with "Use password authentication"
1. Click `Write`
1. Confirm the next warning about erasing the SD card with `Yes`
1. Wait for the imaging process to be finished (it'll take a few minutes)
1. Plug the SD into your Pi and optionally connect keyboard, monitor and mouse.

## Install Phoniebox software

Choose a version, run the corresponding install command in your SSH terminal and answer the questions.

* [Stable Release](#stable-release)
* [Pre-Release](#pre-release)
* [Development](#development)
* [Install without questions](#install-without-questions)

After a successful installation, [configure your Phoniebox](configuration.md).

### The installation questions

The installer first checks your system and then asks its questions in
dialogs. Use the arrow keys to move, Space to select a line in a list with
boxes and Enter to continue. **Back** returns to the previous question.
Nothing is installed before you confirm the summary.

* **Recommended** asks where the sound comes from and which RFID reader is
  connected. It installs the Web App and keeps Bluetooth on.
* **Custom** also asks for network options (Wi-Fi hotspot, fixed IP address)
  and extras: kiosk mode, Spotify, Samba, disabling Bluetooth and an operating
  system update.

Both ask whether a [Pimoroni OnOff SHIM](components/power/onoff-shim.md) is
attached as power button.

The summary shows all answers. Select a line to change it or **Install** to
start. If your user needs a password for administrator rights, the installer
asks for it once now. The installation then runs on its own and shows its
steps, the step it is working on and the path of the installation log. Only the RFID reader asks
for its pins or ports at the end, and Enter keeps the defaults.

Spotify is an optional extra. It needs a Soloist API key and a Spotify
developer app. The installer shows where to get both, see the
[Spotify setup guide](spotify.md#physical-phoniebox-setup).

The Web App can upload files or complete folder trees, organize the audio
library, and delete files or folders, so Samba is off by default. Choose
Samba when you also want direct network access to the complete `shared`
directory, including configuration files. See [Samba](samba.md) for details.

Current Raspberry Pi OS images normally do not need a full operating system
upgrade immediately after imaging, so the operating system update is off by
default. Select it in the extras to run `apt-get full-upgrade` and
`autoremove` first.

> [!TIP]
> Depending on your hardware, this installation might last around 60 minutes (usually it's faster, 20-30 min). It refreshes the package index, installs Phoniebox dependencies and applies settings. Be patient and don't let your computer go to sleep. It might disconnect your SSH connection causing the interruption of the installation process. Consider starting the installation in a terminal multiplexer like 'screen' or 'tmux' to avoid this.

### Stable Release

This will install the latest **stable release** from the *future3/main* branch.

```bash
cd; bash <(wget -qO- https://raw.githubusercontent.com/MiczFlor/RPi-Jukebox-RFID/future3/main/installation/install-jukebox.sh)
```

### Pre-Release

This will install the latest **pre-release** from the *future3/develop* branch.

```bash
cd; GIT_BRANCH='future3/develop' bash <(wget -qO- https://raw.githubusercontent.com/MiczFlor/RPi-Jukebox-RFID/future3/develop/installation/install-jukebox.sh)
```

### Development

You can also install a specific branch and/or a fork repository. Update the variables to refer to your desired location. (The URL must not necessarily be updated, unless you have actually updated the file being downloaded.)

> [!IMPORTANT]
> A fork repository must be named '*RPi-Jukebox-RFID*' like the official
> repository.

```bash
cd; GIT_USER='your-github-user' GIT_BRANCH='feature/my-change' bash <(wget -qO- https://raw.githubusercontent.com/MiczFlor/RPi-Jukebox-RFID/future3/develop/installation/install-jukebox.sh)
```

The installer uses HTTPS and fetches only the selected branch with shallow history. Set `GIT_USE_SSH=true` to opt in to SSH access. The installed checkout remains a normal tracking branch, so `git pull` works as usual.

Developers who later need all branches, history and tags can fetch them explicitly:

```bash
git fetch --unshallow origin
git fetch origin --tags
```

> [!NOTE]
> The installer deploys a pre-built Web App bundle matching the exact checked-out commit.
> It never compiles the Web App on the Raspberry Pi and never falls back to a bundle from another commit. If a bundle is unavailable, publish or rerun the Web App CI workflow for that commit before retrying the installation. See the developers [Web App](../developers/webapp.md) documentation for details.

### Install without questions

Every installation saves its answers next to the log as
`~/INSTALL-<id>.conf`. To set up another Phoniebox the same way, copy the
file to it and pass it with `--config`. The installer then asks no questions
and does not reboot on its own:

```bash
cd; bash <(wget -qO- https://raw.githubusercontent.com/MiczFlor/RPi-Jukebox-RFID/future3/main/installation/install-jukebox.sh) --config INSTALL-<id>.conf
```

An answer file has one `KEY=value` per line. Lines starting with `#` are
comments. Values are plain text and are never executed. Settings that are
missing keep their defaults. The installer stops before installing anything
if a setting is unknown or invalid.

| Setting | Values |
| --- | --- |
| `ENABLE_WEBAPP`, `ENABLE_KIOSK_MODE`, `ENABLE_SAMBA`, `ENABLE_RFID_READER`, `SETUP_SPOTIFY`, `UPDATE_RASPI_OS` | `true` or `false` |
| `DISABLE_ONBOARD_AUDIO`, `DISABLE_BLUETOOTH` | `true` or `false` |
| `ENABLE_ONOFF_SHIM` | `true` or `false`, `false` by default |
| `ENABLE_STATIC_IP`, `ENABLE_AUTOHOTSPOT` | `true` or `false`, not both |
| `AUTOHOTSPOT_SSID`, `AUTOHOTSPOT_PASSWORD`, `AUTOHOTSPOT_COUNTRYCODE` | 1-32 characters, 8-63 characters, 2 capital letters. Empty values are generated for each Phoniebox. |
| `HIFIBERRY_BOARD` | empty, `hifiberry-dac`, `hifiberry-dacplus`, `hifiberry-dacplushd`, `hifiberry-dacplusadc`, `hifiberry-dacplusadcpro`, `hifiberry-digi`, `hifiberry-digi-pro`, `hifiberry-amp` or `hifiberry-amp3` |
| `RFID_READER_MODULE` | empty, `rc522_spi`, `generic_usb`, `pn532_i2c_py532`, `mfrc522_i2c`, `rdm6300_serial` or `generic_nfcpy` |
| `SPOTIFY_CLIENT_ID`, `SPOTIFY_REDIRECT_URI`, `SPOTIFY_DEVICE_NAME` | see the [Spotify setup guide](spotify.md#physical-phoniebox-setup) |
| `SPOTIFY_SOLOIST_API_KEY_FILE` | path to a file that contains the Soloist API key |
| `DISABLE_BOOT_SCREEN`, `DISABLE_BOOT_LOGS_PRINT`, `ENABLE_MPD_OVERWRITE_INSTALL` | `true` or `false`, `true` by default |

The answer file can contain the hotspot password, so the installer saves it
readable for your user only. The Soloist API key is never saved in it.

Without questions, the RFID reader is not set up during the installation.
The final message shows the commands to set it up after the reboot.

### Logs

To follow the installation closely, use this command in another terminal.

```bash
cd; tail -f INSTALL-<fullname>.log
```
