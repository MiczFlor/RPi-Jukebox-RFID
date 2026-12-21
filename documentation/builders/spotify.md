# Spotify

Phoniebox can use Spotify next to the local MPD library. Saved albums,
playlists, Liked Songs, or a parent-curated selection appear in the Web App
and can be assigned to RFID cards through the same library workflow as local
content.

## How It Works

Spotify Soloist advertises the box as a Spotify Connect receiver and plays
audio through its default output. The Phoniebox Web App uses the Spotify Web
API to browse the library and send playback commands to that receiver.

## Requirements

- A Spotify Premium account.
- A Spotify developer app owned by the person configuring Phoniebox.
- A [personal Soloist API key](https://developer.spotify.com/dashboard/soloist)
  for the receiver. Generate it with the Premium account that will use the box.
- The same Spotify account paired with Soloist and connected to the Web App.
- A redirect URI that the browser can reach and that exactly matches the
  developer app configuration.

No Spotify client secret is stored. Phoniebox uses Authorization Code with
PKCE.

## Create The Spotify Developer App

1. Sign in to the
   [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
   with the Spotify account that will own the integration.
2. Create an app, select **Web API** when prompted, and copy its
   **Client ID**.
3. Add one redirect URI for the environment being configured:

   | Environment | Example redirect URI |
   | --- | --- |
   | Phoniebox with HTTPS | `https://phoniebox.example/api/v1/spotify/oauth/callback` |
   | Phoniebox without HTTPS (default) | `http://127.0.0.1:3000/api/v1/spotify/oauth/callback` |
   | Docker on the browser's computer | `http://127.0.0.1:3000/api/v1/spotify/oauth/callback` |

Spotify permits plain HTTP for loopback addresses. Normal host names require
HTTPS. The redirect URI is case-sensitive and its scheme, host, port, and
path must exactly match `players.spotify.redirect_uri`.

## Physical Phoniebox Setup

### Install

For a new installation, follow the regular
[Phoniebox installation guide](installation.md). Choose **Custom** as setup
type and select **Spotify** in the extras. The installer then guides you
through both credentials:

1. **Soloist API key**: create it at
   <https://developer.spotify.com/dashboard/soloist> and paste it into the
   hidden field. The installer stores it for the receiver and never writes it
   to the log or the answer file. Leave the field empty to
   [add the key after the installation](#pair-the-receiver).
2. **Spotify developer app**: create it as described
   [above](#create-the-spotify-developer-app) with the displayed redirect URI
   and enter its Client ID.
3. **Device name**: choose a distinct Spotify Connect name for each box. For
   two boxes that play simultaneously, pair and authorize each with its own
   Premium account. Spotify allows one playback session per account.

To use a custom HTTPS redirect URI, set `SPOTIFY_REDIRECT_URI` in an
[answer file](installation.md#install-without-questions). An answer file can
also point to the Soloist API key with
`SPOTIFY_SOLOIST_API_KEY_FILE=/path/to/file`.

The installer downloads the ARMv7, ARM64 or x86-64 Linux build directly from
Spotify, verifies its checksum and enables the `soloist` user service. On
ARMv6 the installer skips Spotify and continues installing the other players.

### Migrate an existing Spotify installation

With the updated project files on the Pi, run the following from the project
root as the user who runs Phoniebox. Use the exact `players.spotify.device_name`
from `shared/settings/jukebox.yaml` in place of `Living Room`.

```bash
sudo apt-get install ca-certificates libatomic1 libpulse0 wget
installation/components/setup_soloist_service.sh "Living Room"
```

This updates the receiver service and disables the old Phoniebox
`librespot.service`. It preserves the Web API login, library, and RFID
assignments. The migration prompts for a personal key before switching
receivers. If Soloist already has a key in its default data directory, the
service reuses it and any paired session. Select the receiver in the official
Spotify app to pair it for the first time.

### Pair the receiver

If you entered the Soloist API key during the installation, skip to selecting
the box in the Spotify app below.

Otherwise sign in to the Pi as the installing user. Generate a
[personal Soloist API key](https://developer.spotify.com/dashboard/soloist)
and paste it at the hidden prompt:

```bash
(umask 077 && ~/.local/opt/spotify-soloist/soloist setup-api-key --data-dir ~/.local/share/soloist) &&
  systemctl --user start soloist.service
```

`API key saved.` confirms that Soloist stored the key. Open the official
Spotify app on the same local network, select the box by its configured name
and play a track. Soloist saves the session for subsequent starts.
To replace the key later, first run `systemctl --user stop soloist` to release
the data directory, then repeat the commands above.

### Connect The Web API

Open the Web App in a browser on the same network, for example
<http://PHONIEBOX_HOST.local>, select **Settings > Spotify > Connect** and
sign in to Spotify in the new window.

With an HTTPS redirect URI, Spotify returns to the Phoniebox and the window
closes by itself.

With the default `http://127.0.0.1:3000/api/v1/spotify/oauth/callback`,
Spotify sends the browser to a loopback address on the browser's own computer
after **Agree**. The window then shows a page that cannot be reached. Copy the
full address from that window's address bar, paste it into the dialog in the
Web App and select **Finish**. The Phoniebox accepts only an address that
matches the configured redirect URI and a sign-in it started itself.

### Verify The Services

```bash
systemctl --user status pipewire-pulse soloist jukebox-daemon
journalctl --user -b -u soloist
journalctl --user -b -u jukebox-daemon
```

The Soloist log should show a successful Spotify session. The Web App
should report the account as connected and show the configured Spotify
Connect device name.

## Docker Development Setup

The Docker environment is intended for development, not deployment on a
Raspberry Pi. Complete the general
[Docker development setup](../developers/docker.md) first, including creation
of `shared/settings/jukebox.yaml`.

### Configure Spotify

Add or update this section in `shared/settings/jukebox.yaml`:

```yaml
players:
  spotify:
    enabled: true
    client_id: YOUR_SPOTIFY_CLIENT_ID
    redirect_uri: http://127.0.0.1:3000/api/v1/spotify/oauth/callback
    device_name: Phoniebox
    token_file: ../../shared/settings/spotify_tokens.json
    library_file: ../../shared/settings/spotify_library.json
```

The receiver must advertise the same `device_name` you set here. Restart the
`jukebox` container after editing this file.

### Linux receiver in Docker

The optional `spotify` profile shares the Linux host network for Spotify
Connect discovery and mounts the same PulseAudio-compatible socket as MPD.
Run Compose as the desktop user who owns that socket. From the project root:

```bash
export COMPOSE_FILE=docker/docker-compose.yml:docker/docker-compose.linux.yml
test -S "$XDG_RUNTIME_DIR/pulse/native"
docker compose --profile spotify build spotify
docker compose --profile spotify run --rm spotify setup-api-key
docker compose --profile spotify up -d --build
```

Enter your personal key at the hidden prompt. Select **Phoniebox** from the
official Spotify app on the LAN and play a track. If you customize the
container's `--device-name`, update `jukebox.yaml` to match.

Soloist downloads from Spotify the first time the container runs. Its binary,
key and paired session persist in the `spotify-soloist` volume. When migrating
a running Docker stack, stop the old receiver with `docker compose stop spotify`
before the commands above. To replace a key, stop the receiver before running
`setup-api-key` again.

### Docker Desktop receiver on macOS or Windows

Run Soloist on the host so the official Spotify app on the LAN can discover
it. Start the usual [Docker stack](../developers/docker.md) for your host
with the Spotify profile omitted. If you previously ran the receiver container,
stop it with `docker stop spotify`.

Download the build for Apple Silicon macOS or x86-64 Windows from
[Spotify's downloads page](https://developer.spotify.com/personal/documentation/soloist/reference/downloads-and-updates)
and extract it. From that directory, run these commands on macOS:

```bash
(umask 077 && ./soloist setup-api-key) && ./soloist --device-name Phoniebox --initial-volume 15 --cache-size 1024
```

On Windows, run these commands in PowerShell:

```powershell
.\soloist.exe setup-api-key
.\soloist.exe --device-name Phoniebox --initial-volume 15 --cache-size 1024
```

Leave the receiver running, select **Phoniebox** in the official Spotify app
and play a track. The Web App can now control that receiver. A physical
Soloist box on the same account also works for development if its name matches
`jukebox.yaml`.

### Connect The Web API

Open <http://127.0.0.1:3000>, select
**Settings > Spotify > Connect**, and complete the second authorization.
This authorization belongs to the Phoniebox Web API and is separate from the
Soloist receiver pairing.

If **Connect** remains disabled after editing YAML, restart the backend:

```bash
docker restart jukebox
```

### Docker persistence and shutdown

Use `docker compose down` with the same Compose files to stop the stack.
On Linux, `down -v` also deletes the receiver volume, including its key and
session. For all hosts, the Web App keeps its own authorization and curated
library in `shared/settings/spotify_tokens.json` and `spotify_library.json`.

## Library And RFID Cards

The Web App separates the library into **Overview**, **Local**, and
**Spotify**. Local content has Albums and Folders views. Spotify content has
Albums, Playlists, and Tracks views.

Select the Spotify library mode under **Settings > Spotify**:

- **Account library** shows saved Spotify albums, owned or followed
  playlists, and Liked Songs.
- **Curated library** shows only albums, playlists, and tracks explicitly
  added with an `open.spotify.com` share link or Spotify URI.

In curated mode, use **Add link** and **Select** in the Spotify library to
manage the compilation. Switching modes, disconnecting OAuth, or restarting
Phoniebox does not delete curated entries or RFID card assignments.

Starting Liked Songs plays its first 100 tracks because Spotify limits a
single Web API playback request to 100 explicit track URIs.

Playing or assigning an item stores its provider and stable Spotify URI.
Existing MPD RFID cards remain valid because provider information is optional
on the existing commands.

## Configuration Reference

```yaml
players:
  spotify:
    enabled: true
    client_id: YOUR_SPOTIFY_CLIENT_ID
    redirect_uri: YOUR_EXACT_REDIRECT_URI
    device_name: Phoniebox
    token_file: ../../shared/settings/spotify_tokens.json
    library_file: ../../shared/settings/spotify_library.json
```

- `enabled` registers the Spotify player and catalog backend.
- `client_id` identifies the user-owned Spotify developer app.
- `redirect_uri` must exactly match the developer app and browser origin.
- `device_name` must exactly match the name advertised by Soloist.
- `token_file` stores the Web API refresh token with owner-only permissions.
- `library_file` stores the account/curated mode and curated metadata.

Changing `client_id`, `redirect_uri`, or `device_name` requires a
`jukebox-daemon` or `jukebox` container restart.

## Troubleshooting

### Spotify Connect Device Is Not Available

Verify all of the following:

- Soloist is running and authenticated;
- `players.spotify.device_name` exactly matches the advertised device;
- Soloist and the Web App are connected to the same Spotify account;
- the device has been selected once in an official Spotify app.

On the Pi, inspect the receiver journal. If the user journal is empty, use
`sudo journalctl -b _SYSTEMD_USER_UNIT=soloist.service`.

```bash
journalctl --user -b -u soloist
systemctl --user restart soloist jukebox-daemon
```

Docker on Linux:

```bash
docker ps --filter name=spotify
docker logs spotify
docker restart spotify jukebox
```

### Connect Is Disabled Or OAuth Fails

- Confirm `players.spotify.enabled` is `true`.
- Confirm the Client ID is correct; no client secret is required.
- Compare the redirect URI in the Spotify dashboard, `jukebox.yaml`, and the
  browser address character by character.
- Restart the backend after configuration changes.
- If the stored authorization is no longer valid, disconnect and reconnect
  under **Settings > Spotify**.

### Spotify Plays But Has No Sound

Check whether MPD also has sound. Both players use the same audio server.

Physical Phoniebox:

```bash
systemctl --user status pipewire-pulse
wpctl status
journalctl --user -b -u soloist
```

Docker on Linux:

```bash
test -S "${XDG_RUNTIME_DIR}/pulse/native"
docker logs spotify
```

On Docker Desktop check the default audio output on the host running Soloist.

## Updating Soloist

Soloist builds expire 90 days after their build date. An expired build exits
with status 10. To update a Pi, get the project revision with checksums for
the current Spotify build, then run:

```bash
installation/components/install_soloist.sh && systemctl --user restart soloist
```

For the Linux Compose profile, rebuild the installer image from the updated
project and replace the binary in the existing volume:

```bash
docker compose --profile spotify build spotify
docker compose --profile spotify run --rm --entrypoint /usr/local/lib/soloist/install_soloist.sh spotify &&
  docker compose --profile spotify up -d --force-recreate spotify
```

The downloader checks each archive against `installation/components/soloist-checksums.sha256`
before replacing the executable. If Spotify has rotated the archive and the
checksum differs, the previous binary stays in place. Maintainers can refresh
the three digests after verifying a new upstream build. See
[Spotify's downloads and updates](https://developer.spotify.com/personal/documentation/soloist/reference/downloads-and-updates)
for versions, platforms and expiry.
