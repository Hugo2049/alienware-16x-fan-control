import os
import stat
import subprocess
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[1]
HELPER = 'usr/local/libexec/alienware-fan-control/fan-helper'
RULE = 'etc/sudoers.d/alienware-fan-control'
APP = 'usr/local/share/alienware-fan-control'
pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason='Run staged install tests as non-root')


def staged(script, destdir, user='fan_tester-1'):
    return subprocess.run(
        [str(REPO / script), '--no-root-check'],
        env={**os.environ, 'DESTDIR': str(destdir), 'SUDO_USER': user},
        capture_output=True, text=True, timeout=10,
    )


def test_staged_install_twice_and_uninstall(tmp_path):
    old_rule = tmp_path / 'etc/sudoers.d/fancontroller'
    old_rule.parent.mkdir(parents=True)
    old_rule.write_text('legacy rule\n')
    modes = {
        HELPER: 0o755,
        RULE: 0o440,
        f'{APP}/fan_control.py': 0o755,
        f'{APP}/sensors.py': 0o644,
        f'{APP}/fan_commands.py': 0o644,
        f'{APP}/settings.py': 0o644,
        'usr/local/bin/alienware-fan-control': 0o755,
        'usr/local/share/applications/alienware-fan-control.desktop': 0o644,
        'etc/modules-load.d/alienware-fan-control.conf': 0o644,
    }
    first = staged('install.sh', tmp_path)
    assert first.returncode == 0, first.stderr
    assert 'user-writable' in first.stderr
    assert not old_rule.exists()
    second = staged('install.sh', tmp_path)
    assert second.returncode == 0, second.stderr
    for name, mode in modes.items():
        assert stat.S_IMODE((tmp_path / name).stat().st_mode) == mode
    assert stat.S_IMODE((tmp_path / HELPER).parent.stat().st_mode) == 0o755
    assert (tmp_path / RULE).read_text() == f'fan_tester-1 ALL=(root) NOPASSWD: /{HELPER}\n'
    assert (tmp_path / 'etc/modules-load.d/alienware-fan-control.conf').read_text() == 'acpi_call\n'

    result = staged('uninstall.sh', tmp_path)
    assert result.returncode == 0, result.stderr
    assert not any(path.is_file() for path in tmp_path.rglob('*'))
    assert not (tmp_path / APP).exists()
    assert not (tmp_path / HELPER).parent.exists()
    assert staged('uninstall.sh', tmp_path).returncode == 0


@pytest.mark.parametrize('user', ['', 'root', 'Uppercase', '1user', 'two users', 'foo\nALL=(root) ALL'])
def test_invalid_sudo_user_is_rejected(tmp_path, user):
    result = staged('install.sh', tmp_path, user)
    assert result.returncode == 1
    assert 'SUDO_USER' in result.stderr
    assert not list(tmp_path.iterdir())
