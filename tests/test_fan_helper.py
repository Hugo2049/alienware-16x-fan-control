import os
import subprocess
from pathlib import Path

import pytest


HELPER = Path(__file__).resolve().parents[1] / 'fan_helper.sh'
PREFIX = r'\_SB.AMWW.WMAX 0 0x15 '
pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason='The helper must run as non-root')


def dry_run(*args):
    return subprocess.run(
        [str(HELPER), '--dry-run', *args], capture_output=True, text=True, timeout=2,
    )


@pytest.mark.parametrize(('args', 'payloads'), [
    (('cpu', '0'), ['{0x02,0x32,0x00,0x00}']),
    (('cpu', '08'), ['{0x02,0x32,0x08,0x00}']),
    (('gpu', '09'), ['{0x02,0x33,0x09,0x00}']),
    (('cpu', '00000000000000000000000000015'), ['{0x02,0x32,0x0F,0x00}']),
    (('both', '8', '100'), ['{0x02,0x32,0x08,0x00}', '{0x02,0x33,0x64,0x00}']),
    (('profile', 'balanced'), ['{0x01,0xA0,0x00,0x00}']),
    (('profile', 'performance'), ['{0x01,0xA1,0x00,0x00}']),
    (('profile', 'quiet'), ['{0x01,0xA3,0x00,0x00}']),
    (('profile', 'gameshift'), ['{0x01,0xAB,0x00,0x00}']),
])
def test_dry_run_prints_exact_acpi_calls(args, payloads):
    result = dry_run(*args)
    assert result.returncode == 0
    assert result.stdout == ''.join(PREFIX + payload + '\n' for payload in payloads)
    assert result.stderr == ''


@pytest.mark.parametrize('args', [
    (),
    ('unknown', '10'),
    ('cpu',),
    ('cpu', '10', '20'),
    ('gpu',),
    ('gpu', '10', '20'),
    ('both', '10'),
    ('both', '10', '20', '30'),
    ('profile',),
    ('profile', 'quiet', 'extra'),
    ('profile', 'Quiet'),
    ('profile', 'auto'),
    ('cpu', '--dry-run'),
    ('--dry-run', 'cpu', '10'),
])
def test_dry_run_rejects_invalid_commands(args):
    result = dry_run(*args)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr.startswith('Usage:')


@pytest.mark.parametrize('speed', [
    '', '-1', '+1', '1.5', '0x08', ' 8', '8 ', '1 0', '8\n', '101',
    '000101', '18446744073709551616', '٨',
])
def test_dry_run_rejects_invalid_second_speed_before_printing(speed):
    result = dry_run('both', '10', speed)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr.startswith('Usage:')
