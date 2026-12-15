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
}


def settings_path() -> Path:
    config_home = os.environ.get('XDG_CONFIG_HOME')
    base = Path(config_home) if config_home else Path.home() / '.config'
    return base / 'alienware-fan-control' / 'settings.json'


def _validated(data) -> dict[str, bool]:
    settings = _DEFAULTS.copy()
    if isinstance(data, dict):
        for key in settings:
            if isinstance(data.get(key), bool):
                settings[key] = data[key]
    return settings


def load_settings() -> dict[str, bool]:
    try:
        return _validated(json.loads(settings_path().read_text(encoding='utf-8')))
    except (OSError, ValueError, RuntimeError):
        return _DEFAULTS.copy()


def save_settings(settings: dict[str, bool]) -> bool:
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
