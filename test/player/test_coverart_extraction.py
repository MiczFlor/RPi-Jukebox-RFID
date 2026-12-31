from mutagen.id3 import APIC, ID3
import pytest

from components.player.backends.coverart_cache_manager import (
    CoverartCacheManager,
    NO_CACHE,
    NO_COVER_ART_EXTENSION,
)

# One silent MPEG-1 Layer III frame: 128 kbit/s, 44.1 kHz
MP3_FRAME = b'\xff\xfb\x90\x00' + bytes(413)


@pytest.fixture
def manager(tmp_path):
    # Skip __init__, as it starts the worker thread
    manager = CoverartCacheManager.__new__(CoverartCacheManager)
    manager.cache_folder_path = tmp_path / 'cache'
    manager.cache_folder_path.mkdir()
    return manager


@pytest.fixture
def untagged_mp3(tmp_path):
    song = tmp_path / 'music' / 'song.mp3'
    song.parent.mkdir()
    song.write_bytes(MP3_FRAME * 20)
    return song


def test_untagged_mp3_without_cover_is_cached_as_no_art(manager, untagged_mp3):
    cache_filename = manager._save_to_cache(untagged_mp3)

    assert cache_filename.endswith(f'.{NO_COVER_ART_EXTENSION}')
    assert manager.get_cache_filename(untagged_mp3) == NO_CACHE


def test_untagged_mp3_uses_the_cover_file_in_its_folder(manager, untagged_mp3):
    (untagged_mp3.parent / 'cover.jpg').write_bytes(b'folder cover')

    cache_filename = manager._save_to_cache(untagged_mp3)

    assert cache_filename.endswith('.jpg')
    assert (manager.cache_folder_path / cache_filename).read_bytes() == b'folder cover'
    assert manager.get_cache_filename(untagged_mp3) == cache_filename


def test_embedded_cover_is_still_preferred(manager, untagged_mp3):
    (untagged_mp3.parent / 'cover.jpg').write_bytes(b'folder cover')
    tags = ID3()
    tags.add(APIC(encoding=3, mime='image/png', type=3, desc='Cover', data=b'embedded cover'))
    tags.save(untagged_mp3)

    cache_filename = manager._save_to_cache(untagged_mp3)

    assert cache_filename.endswith('.png')
    assert (manager.cache_folder_path / cache_filename).read_bytes() == b'embedded cover'
