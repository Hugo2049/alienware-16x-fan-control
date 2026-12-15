import subprocess
from threading import Event

import pytest

import fan_commands
from fan_commands import (
    FanCommands, FanSliderDebounce, NOT_INSTALLED, REJECTED, helper_message, invoke_helper,
)


@pytest.mark.parametrize(('code', 'stderr', 'message'), [
    (0, '', None),
    (1, 'sudo: a password is required', NOT_INSTALLED),
    (1, 'sudo: /path: command not found', NOT_INSTALLED),
    (3, '', 'Unsupported laptop model'),
    (4, '', 'acpi_call kernel module is not loaded'),
    (5, 'Error', REJECTED),
    (2, 'Usage', REJECTED),
])
def test_helper_message(code, stderr, message):
    assert helper_message(code, stderr) == message


def test_invoke_helper_is_noninteractive_and_bounded(monkeypatch):
    def fake_run(command, *, timeout, **kwargs):
        assert command == ['sudo', '-n', '/installed/helper', 'cpu', '42']
        assert timeout == 5
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(subprocess, 'run', fake_run)
    assert invoke_helper('/installed/helper', ('cpu', '42')) == REJECTED


@pytest.mark.parametrize(('first', 'restore', 'restored'), [
    (('cpu', '30'), True, True),
    (('gpu', '40'), True, True),
    (('cpu', '30'), False, False),
    # Preset speeds ('profile' + 'both') are the user's chosen mode: keep them on exit.
    (('both', '30', '40'), True, False),
    (('profile', 'performance'), True, False),
])
def test_close_waits_for_in_flight_command_and_drops_the_queue(monkeypatch, first, restore, restored):
    calls = []
    started, release, closed = Event(), Event(), Event()

    def fake_invoke(helper, args, timeout=5):
        calls.append((args, timeout))
        if args == first:
            started.set()
            assert release.wait(3)
        return REJECTED

    monkeypatch.setattr(fan_commands, 'invoke_helper', fake_invoke)
    commands = FanCommands('/installed/helper')
    commands.submit(first, lambda _result: None)
    try:
        assert started.wait(3)
        commands.submit(('gpu', '100'), lambda _result: None)
        commands.close(restore, closed.set)
        assert not closed.is_set()
    finally:
        release.set()

    assert closed.wait(3)
    expected = [(first, 5)]
    if restored:
        expected.append((('profile', 'balanced'), 3))
    assert calls == expected


def test_debounce_sends_only_the_latest_speed_and_can_cancel():
    timers = {}
    calls = []
    next_id = iter(range(1, 10))

    def schedule(delay, callback):
        assert delay == 300
        source_id = next(next_id)
        timers[source_id] = callback
        return source_id

    def fire(source_id):
        assert timers.pop(source_id)() is False

    debounce = FanSliderDebounce(schedule, timers.pop, lambda *args: calls.append(args))
    debounce.change('cpu', 40)
    debounce.change('cpu', 41)
    debounce.change('gpu', 62)
    assert calls == []
    assert set(timers) == {2, 3}
    fire(2)
    assert calls == [('cpu', '41')]

    debounce.cancel()
    assert not timers
    debounce.change('gpu', 63)
    fire(4)
    assert calls == [('cpu', '41'), ('gpu', '63')]


def test_preset_after_slider_cancels_restore(monkeypatch):
    calls, closed = [], Event()
    monkeypatch.setattr(fan_commands, 'invoke_helper', lambda h, args, timeout=5: calls.append(args))
    commands = FanCommands('/installed/helper')
    done = Event()
    sequence = (('cpu', '30'), ('profile', 'quiet'), ('both', '20', '20'))
    for args in sequence:
        commands.submit(args, lambda _result: len(calls) == len(sequence) and done.set())
    assert done.wait(3)
    commands.close(True, closed.set)
    assert closed.wait(3)
    assert ('profile', 'balanced') not in calls
