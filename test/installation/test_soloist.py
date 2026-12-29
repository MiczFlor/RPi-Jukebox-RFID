import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

import pytest


ROOT = Path(__file__).parents[2]
COMPONENTS = ROOT / 'installation' / 'components'
BINARY = Path('.local/opt/spotify-soloist/soloist')


def script(path, body):
    path.write_text('#!/bin/sh\nset -eu\n' + body + '\n')
    path.chmod(0o755)


@pytest.fixture
def commands(tmp_path):
    directory = tmp_path / 'commands'
    directory.mkdir()
    return directory


def run(path, commands, *args, **env):
    return subprocess.run(
        [str(path), *args], input='', capture_output=True, text=True,
        env={**os.environ, 'HOME': str(commands.parent),
             'XDG_CONFIG_HOME': str(commands.parent / '.config'),
             'PATH': f"{commands}:{os.environ['PATH']}", **env},
    )


SOLOIST = b'#!/bin/sh\ntest "$1" = --version\necho "Soloist %s"\n'


def soloist_archive(path, contents=SOLOIST % b'2.0.0.41', name='soloist'):
    with tarfile.open(path, 'w:gz') as bundle:
        member = tarfile.TarInfo(name)
        member.mode, member.size = 0o755, len(contents)
        bundle.addfile(member, io.BytesIO(contents))
    return contents


@pytest.fixture
def installer(tmp_path, commands):
    path = tmp_path / 'install_soloist.sh'
    shutil.copy(COMPONENTS / path.name, path)
    script(commands / 'uname', 'echo aarch64')  # A 64-bit kernel can run armhf userspace.
    script(commands / 'wget', '''
for url do :; done
test "$url" = "https://soloist-builds.spotifycdn.com/${FIXTURE##*/}"
cp "$FIXTURE" "${url##*/}"
''')
    return path


@pytest.mark.parametrize(('debian_arch', 'archive_arch'), [
    ('armhf', 'arm32'), ('arm64', 'arm64'), ('amd64', 'x86_64'),
])
def test_current_build_installs_and_updates(tmp_path, commands, installer, debian_arch, archive_arch):
    script(commands / 'dpkg', f'echo {debian_arch}')
    archive = tmp_path / f'soloist_release_{archive_arch}.tar.gz'
    contents = soloist_archive(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    result = run(installer, commands, FIXTURE=str(archive))
    assert result.returncode == 0, result.stderr
    assert f'Installing Soloist 2.0.0.41 from {archive.name} (SHA-256 {digest})' in result.stdout
    binary = tmp_path / BINARY
    assert binary.read_bytes() == contents

    newer = soloist_archive(archive, SOLOIST % b'2.0.0.42')
    result = run(installer, commands, FIXTURE=str(archive))
    assert result.returncode == 0, result.stderr
    assert 'Installing Soloist 2.0.0.42' in result.stdout
    assert binary.read_bytes() == newer
    assert not list(binary.parent.glob('.install.*'))


@pytest.mark.parametrize('download', [
    'unreachable', 'not an archive', 'without program', 'program is a link', 'program does not start',
])
def test_failed_update_keeps_the_installed_build(tmp_path, commands, installer, download):
    script(commands / 'dpkg', 'echo arm64')
    archive = tmp_path / 'soloist_release_arm64.tar.gz'
    if download == 'not an archive':
        archive.write_bytes(b'<html>Service unavailable</html>')
    elif download == 'without program':
        soloist_archive(archive, name='README')
    elif download == 'program is a link':
        with tarfile.open(archive, 'w:gz') as bundle:
            member = tarfile.TarInfo('soloist')
            member.type, member.linkname = tarfile.SYMTYPE, '/bin/true'
            bundle.addfile(member)
    elif download == 'program does not start':
        soloist_archive(archive, b'#!/bin/sh\nexit 10\n')
    binary = tmp_path / BINARY
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'installed build')

    result = run(installer, commands, FIXTURE=str(archive))
    assert result.returncode != 0
    assert binary.read_bytes() == b'installed build'
    assert not list(binary.parent.glob('.install.*'))


@pytest.mark.parametrize('legacy,paired,start_fails', [
    (False, False, False), (True, False, False), (True, True, False), (True, True, True),
])
def test_receiver_install_and_migration(tmp_path, commands, legacy, paired, start_fails):
    components = tmp_path / 'installation/components'
    components.mkdir(parents=True)
    setup = components / 'setup_soloist_service.sh'
    shutil.copy(COMPONENTS / setup.name, setup)
    script(components / 'install_soloist.sh', ':')
    shutil.copytree(ROOT / 'resources/default-services', tmp_path / 'resources/default-services')

    old_unit = tmp_path / 'librespot.service'
    if legacy:
        old_unit.write_text('[Unit]\nDescription=Phoniebox Spotify Connect receiver\n')
    script(commands / 'systemctl', '''
echo "$*" >> "$HOME/systemctl-log"
if [ "$2" = show ]; then
    test -f "$HOME/librespot.service" || exit 4
    echo "$HOME/librespot.service"
elif [ "$2" = restart ]; then
    exit "$START_RESULT"
fi
''')
    key = tmp_path / '.local/share/soloist/credentials/api_key'
    if paired:
        key.parent.mkdir(parents=True)
        key.write_text('existing fixture')
    binary = tmp_path / BINARY
    binary.parent.mkdir(parents=True)
    script(binary, '''
test "$1" = setup-api-key
test "$2" = --data-dir
test "$(umask)" = 0077
mkdir -p "$3/credentials"
echo 'new fixture' > "$3/credentials/api_key"
''')
    result = run(setup, commands, 'Living Room', START_RESULT='1' if start_fails else '0')
    calls = (tmp_path / 'systemctl-log').read_text().splitlines()
    if start_fails:
        assert result.returncode != 0
        assert calls[-1] == '--user start librespot.service'
        assert '--user disable librespot.service' not in calls
        return
    assert result.returncode == 0, result.stderr
    units = tmp_path / '.config/systemd/user'
    assert '--device-name "Living Room"' in (units / 'soloist.service').read_text()
    assert 'Wants=soloist.service' in (units / 'jukebox-daemon.service.d/spotify.conf').read_text()
    assert '--user enable soloist.service' in calls
    assert ('--user disable librespot.service' in calls) == legacy
    if legacy:
        assert calls.index('--user stop librespot.service') < calls.index('--user restart soloist.service')
        assert calls.index('--user restart soloist.service') < calls.index('--user disable librespot.service')
    if paired:
        assert key.read_text() == 'existing fixture'
    elif legacy:
        assert key.read_text().strip() == 'new fixture'
    else:
        assert not key.exists()


@pytest.mark.parametrize(('device_name', 'accepted'), [
    ("Maria's Phoniebox", True),
    ('Box "1"', False),
    ('Box$(id)', False),
])
def test_receiver_device_name_characters(tmp_path, commands, device_name, accepted):
    components = tmp_path / 'installation/components'
    components.mkdir(parents=True)
    setup = components / 'setup_soloist_service.sh'
    shutil.copy(COMPONENTS / setup.name, setup)
    script(components / 'install_soloist.sh', ':')
    shutil.copytree(ROOT / 'resources/default-services', tmp_path / 'resources/default-services')
    script(commands / 'systemctl', 'test "$2" != show || exit 4')

    result = run(setup, commands, device_name)

    unit = tmp_path / '.config/systemd/user/soloist.service'
    if accepted:
        assert result.returncode == 0, result.stderr
        assert f'--device-name "{device_name}"' in unit.read_text()
    else:
        assert result.returncode != 0
        assert not unit.exists()
