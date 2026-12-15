import subprocess
import sys
from pathlib import Path

import pytest

import sensors


def make_device(root, index, name, files=None):
    device = root / f'hwmon{index}'
    device.mkdir()
    (device / 'name').write_text(name, encoding='utf-8')
    for filename, value in (files or {}).items():
        (device / filename).write_text(value, encoding='utf-8')
    return device


def test_find_hwmon_searches_numerically_and_follows_sysfs_symlinks(tmp_path):
    root = tmp_path / 'hwmon'
    root.mkdir()
    make_device(root, 10, 'coretemp')
    first = make_device(root, 2, ' coretemp\n')
    make_device(root, 0, 'other')
    target = make_device(tmp_path, 1001, 'alienware_wmi')
    high_index = root / 'hwmon1001'
    high_index.symlink_to(target, target_is_directory=True)
    (root / 'hwmon-1').mkdir()
    (root / 'hwmon-1' / 'name').write_text('coretemp', encoding='utf-8')
    (root / 'hwmon1').touch()

    assert sensors.find_hwmon('coretemp', str(root)) == str(first)
    assert sensors.find_hwmon('alienware_wmi', str(root)) == str(high_index)
    assert sensors.find_hwmon('other', str(root)) == str(root / 'hwmon0')
    assert sensors.find_hwmon('missing', str(root)) is None


def test_find_hwmon_skips_invalid_name_files(tmp_path, monkeypatch):
    denied = make_device(tmp_path, 0, 'coretemp') / 'name'
    malformed = make_device(tmp_path, 1, 'coretemp') / 'name'
    malformed.write_bytes(b'\xff')
    (tmp_path / 'hwmon2').mkdir()
    make_device(tmp_path, 3, '')
    expected = make_device(tmp_path, 4, 'coretemp')
    read_text = Path.read_text

    def read_with_permission_error(path, *args, **kwargs):
        if path == denied:
            raise PermissionError(path)
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', read_with_permission_error)
    assert sensors.find_hwmon('coretemp', str(tmp_path)) == str(expected)


def test_missing_sysfs_root_returns_defaults(tmp_path):
    root = str(tmp_path / 'missing')
    assert sensors.find_hwmon('coretemp', root) is None
    assert sensors.get_fan_rpm(1, root) == 0
    assert sensors.get_cpu_temp(root) == 0
    assert sensors.get_gpu_temp(root, use_nvidia=False) == 0


def test_get_fan_rpm_reads_the_requested_fan(tmp_path):
    make_device(tmp_path, 0, 'other', {'fan1_input': '1234'})
    make_device(tmp_path, 22, 'alienware_wmi', {
        'fan1_input': ' 2700\n',
        'fan2_input': '3050',
        'fan3_input': '',
        'fan4_input': '3.5',
    })
    root = str(tmp_path)
    assert sensors.get_fan_rpm(1, root) == 2700
    assert sensors.get_fan_rpm(2, root) == 3050
    assert sensors.get_fan_rpm(3, root) == 0
    assert sensors.get_fan_rpm(4, root) == 0
    assert sensors.get_fan_rpm(5, root) == 0


def test_get_cpu_temp_uses_highest_valid_channel(tmp_path):
    make_device(tmp_path, 2, 'other', {'temp1_input': '99000'})
    device = make_device(tmp_path, 49, 'coretemp', {
        'temp1_input': '38000',
        'temp4_input': '',
        'temp1000_input': '48999',
        'temp2_input': 'garbage',
        'temp1_max': '96000',
    })
    (device / 'temp3_input').mkdir()
    assert sensors.get_cpu_temp(str(tmp_path)) == 48


@pytest.mark.parametrize(('reading', 'expected'), [
    ('48000', 48),
    ('1000', 1),
    ('999', 0),
    ('garbage', 0),
])
def test_get_cpu_temp_converts_millidegrees(tmp_path, reading, expected):
    make_device(tmp_path, 1, 'coretemp', {'temp1_input': reading})
    assert sensors.get_cpu_temp(str(tmp_path)) == expected


@pytest.fixture
def dell_video(tmp_path):
    return make_device(tmp_path, 1024, 'dell_ddv', {
        'temp1_label': 'Ambient',
        'temp1_input': '90000',
        'temp2_label': '  vIdEo \n',
        'temp2_input': '48999',
        'temp3_input': '83000',
    })


def make_pci_device(root, address, vendor, device_class, status):
    device = root / address
    (device / 'power').mkdir(parents=True)
    (device / 'vendor').write_text(vendor, encoding='utf-8')
    (device / 'class').write_text(device_class, encoding='utf-8')
    if status is not None:
        (device / 'power/runtime_status').write_text(status, encoding='utf-8')
    return device


@pytest.fixture
def active_pci(tmp_path):
    root = tmp_path / 'pci'
    make_pci_device(root, '0000:01:00.0', '0x10de', '0x030200', 'active\n')
    return str(root)


def test_get_gpu_temp_prefers_first_nvidia_reading(dell_video, active_pci):
    command = [sys.executable, '-c', "import sys; sys.stdout.buffer.write(b' 62\\n\\xff')"]
    assert sensors.get_gpu_temp(str(dell_video.parent), command, pci_root=active_pci) == 62


def test_get_gpu_temp_keeps_a_zero_from_the_default_nvidia_command(dell_video, active_pci, monkeypatch):
    def fake_run(command, **kwargs):
        assert command == [
            'nvidia-smi', '--query-gpu=temperature.gpu', '--format=csv,noheader,nounits',
        ]
        return subprocess.CompletedProcess(command, 0, stdout='0\n')

    monkeypatch.setattr(sensors.subprocess, 'run', fake_run)
    assert sensors.get_gpu_temp(str(dell_video.parent), pci_root=active_pci) == 0


@pytest.mark.parametrize('program', [
    "print('not available'); print(59)",
    "print(''); print(59)",
    "print('4_2')",
    "print(59); raise SystemExit(1)",
])
def test_get_gpu_temp_falls_back_for_bad_command_output(dell_video, active_pci, program):
    command = [sys.executable, '-c', program]
    assert sensors.get_gpu_temp(str(dell_video.parent), command, pci_root=active_pci) == 48


def test_get_gpu_temp_retries_after_timeout(dell_video, active_pci, monkeypatch):
    command = ['fake-smi']
    attempts = 0

    def fake_run(args, *, timeout, **kwargs):
        nonlocal attempts
        assert args == command
        assert 0 < timeout <= 2
        attempts += 1
        if attempts == 1:
            raise subprocess.TimeoutExpired(args, timeout)
        return subprocess.CompletedProcess(args, 0, stdout='56\n')

    monkeypatch.setattr(sensors.subprocess, 'run', fake_run)
    root = str(dell_video.parent)
    assert sensors.get_gpu_temp(root, command, pci_root=active_pci) == 48
    assert sensors.get_gpu_temp(root, command, pci_root=active_pci) == 56


def test_get_gpu_temp_caches_missing_executable(dell_video, active_pci, monkeypatch):
    root = dell_video.parent
    missing = str(root / 'missing-smi')
    working = [sys.executable, '-c', 'print(56)']
    run = subprocess.run
    attempts = []

    def tracked_run(args, **kwargs):
        attempts.append(args[0])
        return run(args, **kwargs)

    monkeypatch.setattr(sensors.subprocess, 'run', tracked_run)
    assert sensors.get_gpu_temp(str(root), [missing], pci_root=active_pci) == 48
    assert sensors.get_gpu_temp(str(root), [missing, '--second-call'], pci_root=active_pci) == 48
    assert sensors.get_gpu_temp(str(root), working, pci_root=active_pci) == 56
    assert attempts == [missing, working[0]]


@pytest.mark.parametrize('reading', [None, '', 'invalid', '999'])
def test_get_gpu_temp_handles_invalid_or_subdegree_video_readings(dell_video, reading):
    path = dell_video / 'temp2_input'
    if reading is None:
        path.unlink()
    else:
        path.write_text(reading, encoding='utf-8')
    assert sensors.get_gpu_temp(str(dell_video.parent), use_nvidia=False) == 0


def test_nvidia_state_ignores_audio_and_other_vendors(tmp_path):
    pci = str(tmp_path)
    make_pci_device(tmp_path, '0000:01:00.1', '0x10de', '0x040300', 'active')
    make_pci_device(tmp_path, '0000:00:02.0', '0x8086', '0x030000', 'active')
    assert sensors.nvidia_gpu_awake(pci) is None
    assert sensors.get_gpu_state(pci) == 'none'

    make_pci_device(tmp_path, '0000:01:00.0', '0x10de', '0x030000', None)
    assert sensors.nvidia_gpu_awake(pci) is False
    assert sensors.get_gpu_state(pci) == 'sleeping'

    make_pci_device(tmp_path, '0000:02:00.0', '0x10de', '0x030200', 'active\n')
    assert sensors.nvidia_gpu_awake(pci) is True
    assert sensors.get_gpu_state(pci) == 'active'


@pytest.mark.parametrize(('status', 'use_nvidia', 'runs'), [
    ('suspended', True, False),
    ('active', False, False),
    ('active', True, True),
    (None, True, False),
])
def test_get_gpu_temp_only_runs_nvidia_when_enabled_and_awake(dell_video, status, use_nvidia, runs):
    root = dell_video.parent
    pci = root / 'pci'
    if status is not None:
        make_pci_device(pci, '0000:01:00.0', '0x10de', '0x030000', status)
    marker = root / 'smi-ran'
    command = [sys.executable, '-c', 'import pathlib, sys; pathlib.Path(sys.argv[1]).touch(); print(64)', str(marker)]
    result = sensors.get_gpu_temp(str(root), command, use_nvidia=use_nvidia, pci_root=str(pci))
    assert result == (64 if runs else 48)
    assert marker.exists() is runs


def test_get_gpu_name_reads_model_without_a_gpu_command(tmp_path):
    pci = tmp_path / 'pci'
    info = tmp_path / 'info'
    device = make_pci_device(pci, '0000:01:00.0', '0x10de', '0x030000', 'suspended')
    assert sensors.get_gpu_name(str(pci), str(info)) is None
    (device / 'label').write_text('Laptop graphics\n')
    assert sensors.get_gpu_name(str(pci), str(info)) == 'Laptop graphics'

    details = info / device.name / 'information'
    details.parent.mkdir(parents=True)
    details.write_text('IRQ: 2\nModel: Example GPU\n')
    assert sensors.get_gpu_name(str(pci), str(info)) == 'Example GPU'
