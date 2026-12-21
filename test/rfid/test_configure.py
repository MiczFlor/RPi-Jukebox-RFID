from types import SimpleNamespace

import pytest

import components.rfid.configure as rfid_configure


@pytest.fixture
def no_prompts(monkeypatch):
    prompts = []

    def prompt(name, answer):
        def ask(*args, **kwargs):
            prompts.append(name)
            return answer
        return ask

    monkeypatch.setattr(rfid_configure.pyil, 'input_int', prompt('input_int', 0))
    monkeypatch.setattr(rfid_configure.pyil, 'input_yesno', prompt('input_yesno', False))
    return prompts


def test_preselected_reader_is_configured_without_the_reader_list(monkeypatch, no_prompts):
    installed = []
    monkeypatch.setattr(rfid_configure, 'reader_install_dependencies',
                        lambda path, mode: installed.append((path, mode)))
    monkeypatch.setattr(rfid_configure, 'reader_load_module',
                        lambda name: SimpleNamespace(__name__=name, __file__=f'{name}.py', ReaderClass=object))

    config = rfid_configure.query_user_for_reader(dependency_install='auto', reader='generic_usb')

    assert no_prompts == []
    readers = config['rfid']['readers']
    assert list(readers) == ['read_00']
    assert readers['read_00']['module'] == 'generic_usb'
    assert installed == [(installed[0][0], 'auto')]
    assert installed[0][0].endswith('/generic_usb')


@pytest.mark.parametrize('reader', ['no_such_reader', rfid_configure.NO_RFID_READER])
def test_unknown_preselected_reader_is_rejected(reader, no_prompts):
    with pytest.raises(rfid_configure.UnknownReaderError, match='rc522_spi'):
        rfid_configure.query_user_for_reader(reader=reader)
    assert no_prompts == []
