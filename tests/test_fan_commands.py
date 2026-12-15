import subprocess

import pytest

from fan_commands import NOT_INSTALLED, REJECTED, helper_message, invoke_helper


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
