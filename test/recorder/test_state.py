import pytest

from components.recorder.state import (CancelTimer, CardKind, Decision, Erase, Finalize, PauseCapture, Policy,
                                       RecorderMachine, ResumeCapture, Sound, StartCapture, StartTimer, State,
                                       Timeouts)

TIMEOUTS = Timeouts(arm=15, pause=120, confirm=10, min_stop_after=2)


def machine(policy=Policy.BLOCK):
    return RecorderMachine(policy, TIMEOUTS)


def armed(policy=Policy.BLOCK):
    m = machine(policy)
    m.press_record()
    return m


def recording(policy=Policy.BLOCK):
    m = armed(policy)
    m.tap('C1', CardKind.FREE, None, now=10)
    return m


def erase_armed(policy=Policy.BLOCK):
    m = machine(policy)
    m.press_eraser()
    return m


def erase_confirm(policy=Policy.BLOCK):
    m = erase_armed(policy)
    m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=1)
    return m


def test_idle_does_not_claim_cards():
    m = machine()
    for kind in CardKind:
        assert m.tap('C1', kind, None, now=0) == Decision(False)
    assert m.state is State.IDLE


def test_record_card_arms_with_a_timeout():
    m = machine()
    assert m.press_record() == (Sound('armed'), StartTimer('arm', 15))
    assert m.state is State.ARMED


def test_arm_timeout_cancels():
    m = armed()
    assert m.timer_expired('arm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


def test_record_card_again_cancels_arming():
    m = armed()
    assert m.tap('R', CardKind.RECORD, None, now=1) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_eraser_card_switches_from_armed_to_erase_armed():
    m = armed()
    assert m.tap('E', CardKind.ERASER, None, now=1) == Decision(True, (Sound('erase_armed'), StartTimer('arm', 15)))
    assert m.state is State.ERASE_ARMED


def test_free_card_starts_recording_after_the_start_sound():
    m = armed()
    assert m.tap('C1', CardKind.FREE, None, now=1) == Decision(
        True, (CancelTimer(), Sound('start'), StartCapture('C1')))
    assert (m.state, m.card_id) == (State.RECORDING, 'C1')


def test_card_with_a_recording_is_full():
    m = armed()
    assert m.tap('C2', CardKind.RECORDING, 'Recordings/a', now=1) == Decision(True, (Sound('card_full'),))
    assert m.state is State.ARMED


@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.ARMED),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(),)), State.IDLE),
])
def test_other_card_while_armed(policy, expected, state):
    m = armed(policy)
    assert m.tap('M', CardKind.OTHER, None, now=1) == expected
    assert m.state is state


def test_same_card_right_after_start_is_ignored():
    m = recording()
    assert m.tap('C1', CardKind.FREE, None, now=11) == Decision(True)
    assert m.state is State.RECORDING


def test_same_card_stops_and_saves():
    m = recording()
    assert m.tap('C1', CardKind.FREE, None, now=13) == Decision(True, (CancelTimer(), Finalize(silent=False)))
    assert (m.state, m.card_id) == (State.SAVING, 'C1')


def test_record_card_pauses_and_resumes():
    m = recording()
    assert m.tap('R', CardKind.RECORD, None, now=13) == Decision(
        True, (PauseCapture(), Sound('paused'), StartTimer('pause', 120)))
    assert m.state is State.PAUSED
    assert m.press_record() == (CancelTimer(), Sound('resumed'), ResumeCapture())
    assert (m.state, m.card_id) == (State.RECORDING, 'C1')


def test_same_card_while_paused_saves_without_the_double_read_guard():
    m = recording()
    m.press_record()
    assert m.tap('C1', CardKind.FREE, None, now=11) == Decision(True, (CancelTimer(), Finalize(silent=False)))


def test_pause_timeout_saves():
    m = recording()
    m.press_record()
    assert m.timer_expired('pause') == (Finalize(silent=False),)
    assert m.state is State.SAVING


def test_reaching_the_maximum_length_saves():
    m = recording()
    assert m.capture_ended(reached_limit=True) == (CancelTimer(), Finalize(silent=False))
    assert m.state is State.SAVING


def test_capture_failure_saves_and_reports():
    m = recording()
    assert m.capture_ended(reached_limit=False) == (CancelTimer(), Finalize(silent=False, failed=True))


def test_capture_end_outside_recording_is_ignored():
    m = recording()
    m.press_record()
    assert m.capture_ended(reached_limit=False) == ()
    assert m.state is State.PAUSED


@pytest.mark.parametrize('kind', [CardKind.FREE, CardKind.ERASER])
def test_free_card_or_eraser_while_recording_is_refused(kind):
    m = recording()
    assert m.tap('X', kind, None, now=13) == Decision(True, (Sound('nope'),))
    assert m.state is State.RECORDING


@pytest.mark.parametrize('kind', [CardKind.OTHER, CardKind.RECORDING])
@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.RECORDING),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(), Finalize(silent=True))), State.SAVING),
])
def test_registered_card_while_recording(kind, policy, expected, state):
    m = recording(policy)
    assert m.tap('M', kind, 'Recordings/a', now=13) == expected
    assert m.state is state


def test_saving_swallows_everything():
    m = recording()
    m.tap('C1', CardKind.FREE, None, now=13)
    for kind in CardKind:
        assert m.tap('X', kind, None, now=14) == Decision(True)
    assert m.press_record() == ()
    assert m.press_eraser() == ()
    assert m.abort() == ()
    assert m.saved() == ()
    assert (m.state, m.card_id) == (State.IDLE, None)


def test_eraser_arms_erasing_with_a_timeout():
    m = machine()
    assert m.press_eraser() == (Sound('erase_armed'), StartTimer('arm', 15))
    assert m.state is State.ERASE_ARMED


def test_erase_arm_timeout_cancels():
    m = erase_armed()
    assert m.timer_expired('arm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


def test_eraser_again_cancels_erasing():
    m = erase_armed()
    assert m.tap('E', CardKind.ERASER, None, now=1) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_record_card_switches_from_erasing_to_armed():
    m = erase_armed()
    assert m.tap('R', CardKind.RECORD, None, now=1) == Decision(True, (Sound('armed'), StartTimer('arm', 15)))
    assert m.state is State.ARMED


def test_recording_card_asks_for_erase_confirmation():
    m = erase_armed()
    assert m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=1) == Decision(
        True, (Sound('erase_confirm'), StartTimer('confirm', 10)))
    assert (m.state, m.card_id, m.folder) == (State.ERASE_CONFIRM, 'C1', 'Recordings/a')


def test_free_card_while_erase_armed_is_refused():
    m = erase_armed()
    assert m.tap('X', CardKind.FREE, None, now=1) == Decision(True, (Sound('nope'),))
    assert m.state is State.ERASE_ARMED


@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.ERASE_ARMED),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(),)), State.IDLE),
])
def test_other_card_while_erase_armed(policy, expected, state):
    m = erase_armed(policy)
    assert m.tap('M', CardKind.OTHER, None, now=1) == expected
    assert m.state is state


def test_same_card_confirms_the_erase():
    m = erase_confirm()
    assert m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=2) == Decision(
        True, (CancelTimer(), Erase('Recordings/a')))
    assert (m.state, m.card_id, m.folder) == (State.IDLE, None, None)


def test_erase_confirm_timeout_cancels():
    m = erase_confirm()
    assert m.timer_expired('confirm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


@pytest.mark.parametrize(('policy', 'kind', 'claimed'), [
    (Policy.BLOCK, CardKind.OTHER, True),
    (Policy.BLOCK, CardKind.FREE, True),
    (Policy.INTERRUPT, CardKind.OTHER, False),
    (Policy.INTERRUPT, CardKind.RECORDING, True),
])
def test_any_other_card_cancels_the_erase_confirmation(policy, kind, claimed):
    m = erase_confirm(policy)
    assert m.tap('X', kind, 'Recordings/b', now=2) == Decision(claimed, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_eraser_card_cancels_the_erase_confirmation():
    m = erase_confirm()
    assert m.tap('E', CardKind.ERASER, None, now=2) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


@pytest.mark.parametrize('start', [armed, erase_armed, erase_confirm])
def test_abort_cancels_arming_silently(start):
    m = start()
    assert m.abort() == (CancelTimer(),)
    assert m.state is State.IDLE


@pytest.mark.parametrize('paused', [False, True])
def test_abort_saves_an_active_recording_silently(paused):
    m = recording()
    if paused:
        m.press_record()
    assert m.abort() == (CancelTimer(), Finalize(silent=True))
    assert m.state is State.SAVING


def test_cancel_gives_feedback():
    m = armed()
    assert m.cancel() == (CancelTimer(), Sound('cancelled'))
    m = recording()
    assert m.cancel() == (CancelTimer(), Finalize(silent=False))


def test_stale_timers_are_ignored():
    m = recording()
    assert m.timer_expired('arm') == ()
    assert m.timer_expired('confirm') == ()
    assert m.timer_expired('pause') == ()
    assert m.state is State.RECORDING


def test_policy_accepts_strings():
    assert RecorderMachine('interrupt', TIMEOUTS).policy is Policy.INTERRUPT


def test_record_card_cancels_the_erase_confirmation():
    m = erase_confirm()
    assert m.tap('R', CardKind.RECORD, None, now=2) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE
