"""Private, per-user preferences for Alienware Fan Control."""

import json
import os
import tempfile
from pathlib import Path


_DEFAULTS = {
    'show_temp_graph': True,
    'show_rpm_graph': True,
    'use_nvidia': True,
    'restore_on_exit': True,
    'last_mode': 'auto',
    'manual_cpu': 50,
    'manual_gpu': 50,
}
MODES = ('auto', 'quiet', 'balanced', 'performance', 'gameshift', 'manual')


def settings_path() -> Path:
    config_home = os.environ.get('XDG_CONFIG_HOME')
    base = Path(config_home) if config_home else Path.home() / '.config'
    return base / 'alienware-fan-control' / 'settings.json'


def _valid(key, value) -> bool:
    if key == 'last_mode':
        return value in MODES
    if key in ('manual_cpu', 'manual_gpu'):
        return type(value) is int and 0 <= value <= 100
    return isinstance(value, bool)


def _validated(data) -> dict:
    settings = _DEFAULTS.copy()
    if isinstance(data, dict):
        for key in settings:
            if key in data and _valid(key, data[key]):
                settings[key] = data[key]
    return settings


def load_settings() -> dict:
    try:
        return _validated(json.loads(settings_path().read_text(encoding='utf-8')))
    except (OSError, ValueError, RuntimeError):
        return _DEFAULTS.copy()


def save_settings(settings: dict) -> bool:
    temporary_path = None
    try:
        path = settings_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', prefix='.settings-', dir=path.parent, delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            os.fchmod(stream.fileno(), 0o600)
            json.dump(_validated(settings), stream, indent=2)
            stream.write('\n')
        os.replace(temporary_path, path)
        return True
    except (OSError, ValueError, RuntimeError):
        return False
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
