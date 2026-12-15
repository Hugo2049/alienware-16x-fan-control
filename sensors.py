"""Read fan speeds and temperatures without GTK or hardware writes."""

import re
import subprocess
from pathlib import Path


HWMON_ROOT = '/sys/class/hwmon'
PCI_ROOT = '/sys/bus/pci/devices'

_SENSOR_DIRECTORY = re.compile(r'hwmon[0-9]+')
_INTEGER = re.compile(r'[+-]?[0-9]+')
_NVIDIA_SMI = [
    'nvidia-smi',
    '--query-gpu=temperature.gpu',
    '--format=csv,noheader,nounits',
]
_missing_executables: set[str] = set()


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8').strip()
    except (OSError, ValueError):
        return ''


def _parse_int(value: str) -> int | None:
    value = value.strip()
    if _INTEGER.fullmatch(value):
        try:
            return int(value)
        except ValueError:
            pass
    return None


def find_hwmon(name: str, root: str = HWMON_ROOT) -> str | None:
    try:
        devices = sorted(
            (path for path in Path(root).absolute().iterdir()
             if _SENSOR_DIRECTORY.fullmatch(path.name)),
            key=lambda path: int(path.name[5:]),
        )
    except (OSError, ValueError):
        return None

    for device in devices:
        device_name = _read_text(device / 'name')
        if device_name and device_name == name:
            return str(device)
    return None


def get_fan_rpm(fan: int, root: str = HWMON_ROOT) -> int:
    device = find_hwmon('alienware_wmi', root)
    if device is None:
        return 0
    return _parse_int(_read_text(Path(device) / f'fan{fan}_input')) or 0


def get_cpu_temp(root: str = HWMON_ROOT) -> int:
    device = find_hwmon('coretemp', root)
    if device is None:
        return 0

    try:
        readings = (_parse_int(_read_text(path)) for path in Path(device).glob('temp*_input'))
        return max((value for value in readings if value is not None), default=0) // 1000
    except OSError:
        return 0


def _get_nvidia_temp(command: list[str]) -> int | None:
    if not command or command[0] in _missing_executables:
        return None

    try:
        result = subprocess.run(
            command, capture_output=True, encoding='ascii', errors='replace',
            check=True, timeout=2,
        )
    except FileNotFoundError:
        _missing_executables.add(command[0])
        return None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None

    return _parse_int(result.stdout.partition('\n')[0])


def _nvidia_devices(pci_root: str):
    try:
        for device in Path(pci_root).iterdir():
            if (_read_text(device / 'vendor').lower() == '0x10de'
                    and _read_text(device / 'class').lower().startswith('0x03')):
                yield device
    except (OSError, ValueError):
        return


def nvidia_gpu_awake(pci_root: str = PCI_ROOT) -> bool | None:
    found = False
    for device in _nvidia_devices(pci_root):
        found = True
        if _read_text(device / 'power' / 'runtime_status') == 'active':
            return True
    return False if found else None


def get_gpu_state(pci_root: str = PCI_ROOT) -> str:
    awake = nvidia_gpu_awake(pci_root)
    if awake is None:
        return 'none'
    return 'active' if awake else 'sleeping'


def get_gpu_name(
    pci_root: str = PCI_ROOT, info_root: str = '/proc/driver/nvidia/gpus',
) -> str | None:
    """Look up the model using driver metadata, without running a GPU command."""
    for device in _nvidia_devices(pci_root):
        information = _read_text(Path(info_root) / device.name / 'information')
        for line in information.splitlines():
            key, _, model = line.partition(':')
            if key.strip() == 'Model' and model.strip():
                return model.strip()
        label = _read_text(device / 'label')
        if label:
            return label
    return None


def get_gpu_temp(
    root: str = HWMON_ROOT, smi_cmd: list[str] | None = None,
    use_nvidia: bool = True, pci_root: str = PCI_ROOT,
) -> int:
    if use_nvidia and nvidia_gpu_awake(pci_root) is True:
        temperature = _get_nvidia_temp(_NVIDIA_SMI if smi_cmd is None else smi_cmd)
        if temperature is not None:
            return temperature

    device = find_hwmon('dell_ddv', root)
    if device is None:
        return 0

    try:
        for path in Path(device).glob('temp*_input'):
            label = path.with_name(path.name.removesuffix('_input') + '_label')
            if _read_text(label).casefold() == 'video':
                value = _parse_int(_read_text(path))
                if value is not None:
                    return value // 1000
    except OSError:
        pass
    return 0
