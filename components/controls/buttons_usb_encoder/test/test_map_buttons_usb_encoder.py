import ast
import logging
import runpy
import sys
import types
from pathlib import Path

ENCODER_DIR = Path(__file__).resolve().parents[1]
IO_SOURCE = ENCODER_DIR / "io_buttons_usb_encoder.py"
MAPPER_SOURCE = ENCODER_DIR / "map_buttons_usb_encoder.py"
CONTROLLER_SOURCE = ENCODER_DIR / "buttons_usb_encoder.py"


def _load_normalize_button_keycode():
    tree = ast.parse(IO_SOURCE.read_text())
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "normalize_button_keycode"
    ]
    assert len(functions) == 1
    module = ast.Module(body=functions, type_ignores=[])
    namespace = {}
    exec(compile(module, str(IO_SOURCE), "exec"), namespace)
    return namespace["normalize_button_keycode"]


normalize_button_keycode = _load_normalize_button_keycode()


def test_string_keycode_is_unchanged():
    assert normalize_button_keycode("KEY_A") == "KEY_A"


def test_list_keycode_is_sorted_and_joined():
    assert normalize_button_keycode(["KEY_B", "KEY_A"]) == "KEY_A-KEY_B"


def test_tuple_keycode_can_be_concatenated_with_args_suffix():
    # evdev may report aliases as a tuple. Concatenating that tuple with
    # "_args" raised TypeError: can only concatenate tuple (not "str") to tuple.
    button_string = normalize_button_keycode(("KEY_LEFT", "BTN_LEFT"))
    assert button_string == "BTN_LEFT-KEY_LEFT"
    assert button_string + "_args" == "BTN_LEFT-KEY_LEFT_args"


def test_single_item_tuple_keycode_becomes_string():
    button_string = normalize_button_keycode(("KEY_ENTER",))
    assert button_string + "_args" == "KEY_ENTER_args"


def test_mapper_normalizes_keycode_before_args_suffix():
    source = MAPPER_SOURCE.read_text()
    normalize_at = source.index("button_string = normalize_button_keycode(keyevent.keycode)")
    args_at = source.index('button_map[button_string + "_args"]')
    assert normalize_at < args_at


def _run_controller(monkeypatch, events, mapped_buttons):
    calls = []

    class FakeKeyEvent:
        key_down = 1

        def __init__(self, keycode):
            self.keystate = self.key_down
            self.keycode = keycode

    def fake_categorize(event):
        return FakeKeyEvent(event.keycode)

    def fake_read_loop():
        return [types.SimpleNamespace(type=1, keycode=kc) for kc in events]

    def fake_button_map():
        return mapped_buttons

    def fake_current_device():
        return fake_device

    fake_evdev = types.ModuleType("evdev")
    fake_evdev.ecodes = types.SimpleNamespace(EV_KEY=1)
    fake_evdev.KeyEvent = FakeKeyEvent
    fake_evdev.categorize = fake_categorize

    fake_device = types.SimpleNamespace(read_loop=fake_read_loop)

    fake_io = types.ModuleType("io_buttons_usb_encoder")
    fake_io.button_map = fake_button_map
    fake_io.current_device = fake_current_device
    fake_io.normalize_button_keycode = normalize_button_keycode

    class FakeFunctionCalls:
        def functionCallVolU(self, arg):
            calls.append(("functionCallVolU", arg))

    fake_fc_mod = types.ModuleType("components.gpio_control.function_calls")
    fake_fc_mod.phoniebox_function_calls = FakeFunctionCalls

    fake_gpio_pkg = types.ModuleType("components.gpio_control")
    fake_gpio_pkg.function_calls = fake_fc_mod

    fake_components_pkg = types.ModuleType("components")
    fake_components_pkg.gpio_control = fake_gpio_pkg

    monkeypatch.setitem(sys.modules, "evdev", fake_evdev)
    monkeypatch.setitem(sys.modules, "io_buttons_usb_encoder", fake_io)
    monkeypatch.setitem(sys.modules, "components", fake_components_pkg)
    monkeypatch.setitem(sys.modules, "components.gpio_control", fake_gpio_pkg)
    monkeypatch.setitem(sys.modules, "components.gpio_control.function_calls", fake_fc_mod)

    runpy.run_path(str(CONTROLLER_SOURCE))
    return calls


def test_controller_dispatches_tuple_keycode(monkeypatch, caplog):
    mapped = {
        "BTN_LEFT-KEY_LEFT": "functionCallVolU",
        "BTN_LEFT-KEY_LEFT_args": "5",
    }
    with caplog.at_level(logging.WARNING):
        calls = _run_controller(monkeypatch, [("KEY_LEFT", "BTN_LEFT")], mapped)

    assert calls == [("functionCallVolU", "5")]
    assert not any(r.levelno >= logging.ERROR for r in caplog.records)


def test_controller_logs_unmapped_tuple_keycode_without_crashing(monkeypatch, caplog):
    mapped = {
        "KEY_A": "functionCallVolU",
        "KEY_A_args": None,
    }
    with caplog.at_level(logging.WARNING):
        calls = _run_controller(monkeypatch, [("KEY_Z", "BTN_Z"), "KEY_A"], mapped)

    assert calls == [("functionCallVolU", None)]
    assert any("Button BTN_Z-KEY_Z not mapped to any function." in r.message for r in caplog.records)
    assert not any(r.levelno >= logging.ERROR for r in caplog.records)
