import json
import stat

import pytest

import settings


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))


def test_defaults_and_home_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv('XDG_CONFIG_HOME')
    monkeypatch.setenv('HOME', str(tmp_path))
    assert settings.settings_path() == tmp_path / '.config/alienware-fan-control/settings.json'
    assert settings.load_settings() == {
        'show_temp_graph': True,
        'show_rpm_graph': True,
        'use_nvidia': True,
        'restore_on_exit': True,
        'last_mode': 'auto',
        'manual_cpu': 50,
        'manual_gpu': 50,
    }


def test_round_trip_with_private_mode_and_atomic_replacement(tmp_path, monkeypatch):
    saved = settings.load_settings()
    saved['show_rpm_graph'] = False
    saved['restore_on_exit'] = False
    path = tmp_path / 'alienware-fan-control/settings.json'
    path.parent.mkdir()
    path.write_text('old contents')
    path.chmod(0o644)
    replace = settings.os.replace
    replacements = []

    def observe_replace(source, target):
        assert source.parent == path.parent
        assert target == path
        assert target.read_text() == 'old contents'
        assert json.loads(source.read_text()) == saved
        replacements.append(target)
        replace(source, target)

    monkeypatch.setattr(settings.os, 'replace', observe_replace)
    assert settings.save_settings(saved)
    assert replacements == [path]
    assert settings.load_settings() == saved
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize('bad_data', [b'{broken', b'\xff', b'null', b'[]'])
def test_corrupt_file_falls_back_to_defaults(bad_data):
    defaults = settings.load_settings()
    path = settings.settings_path()
    path.parent.mkdir()
    path.write_bytes(bad_data)
    assert settings.load_settings() == defaults


def test_non_boolean_and_unknown_values_are_ignored():
    path = settings.settings_path()
    path.parent.mkdir()
    path.write_text('{"use_nvidia": "off", "show_rpm_graph": false, "unknown": true}')
    assert settings.load_settings() == {
        'show_temp_graph': True,
        'show_rpm_graph': False,
        'use_nvidia': True,
        'restore_on_exit': True,
        'last_mode': 'auto',
        'manual_cpu': 50,
        'manual_gpu': 50,
    }


def test_failed_replace_preserves_the_previous_settings(monkeypatch):
    saved = settings.load_settings()
    assert settings.save_settings(saved)

    def deny_replace(*args):
        raise PermissionError('cannot replace settings')

    monkeypatch.setattr(settings.os, 'replace', deny_replace)
    assert not settings.save_settings({**saved, 'use_nvidia': False})
    path = settings.settings_path()
    assert settings.load_settings() == saved
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize('stored,expected', [
    ({'last_mode': 'gameshift', 'manual_cpu': 0, 'manual_gpu': 100}, ('gameshift', 0, 100)),
    ({'last_mode': 'turbo', 'manual_cpu': 101, 'manual_gpu': -1}, ('auto', 50, 50)),
    ({'last_mode': 1, 'manual_cpu': True, 'manual_gpu': '70'}, ('auto', 50, 50)),
])
def test_mode_and_manual_speeds_are_validated(tmp_path, stored, expected):
    path = tmp_path / 'alienware-fan-control/settings.json'
    path.parent.mkdir()
    path.write_text(json.dumps(stored))
    loaded = settings.load_settings()
    assert (loaded['last_mode'], loaded['manual_cpu'], loaded['manual_gpu']) == expected
