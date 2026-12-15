#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

destdir=${DESTDIR:-}
if [[ -n $destdir ]]; then
    destdir=$(realpath -m -- "$destdir")
    [[ $destdir != / ]] || { echo 'DESTDIR must point to a staging directory.' >&2; exit 1; }
fi
if [[ $# -eq 1 && $1 == --no-root-check && -n $destdir ]]; then
    :
elif (( $# != 0 || EUID != 0 )); then
    echo 'Run sudo ./install.sh (staging tests require DESTDIR and --no-root-check).' >&2
    exit 1
fi
if [[ ! ${SUDO_USER:-} =~ ^[a-z_][a-z0-9_-]*$ || $SUDO_USER == root ]]; then
    echo 'SUDO_USER must be a valid non-root username.' >&2
    exit 1
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
helper=/usr/local/libexec/alienware-fan-control/fan-helper
app=/usr/local/share/alienware-fan-control
rule=/etc/sudoers.d/alienware-fan-control
old_rule=/etc/sudoers.d/fancontroller
owners=()
if [[ -z $destdir ]]; then
    owners=(-o root -g root)
fi

scratch=$(mktemp -d)
trap 'rm -r -- "$scratch"' EXIT
printf '%s ALL=(root) NOPASSWD: %s\n' "$SUDO_USER" "$helper" > "$scratch/sudoers"
printf '%s\n' acpi_call > "$scratch/modules-load"
if [[ -z $destdir ]]; then
    visudo -cf "$scratch/sudoers"
    if [[ ! -d /sys/module/acpi_call ]] && ! modprobe acpi_call; then
        echo 'Install acpi_call (normal kernel), acpi_call-lts (LTS kernel), or acpi_call-dkms (any kernel).' >&2
        exit 1
    fi
fi

install -d "${owners[@]}" -m 0755 -- "$destdir${helper%/*}" "$destdir$app"
install -D "${owners[@]}" -m 0755 -- "$source_dir/fan_helper.sh" "$destdir$helper"
install "${owners[@]}" -m 0755 -- "$source_dir/fan_control.py" "$destdir$app/fan_control.py"
install "${owners[@]}" -m 0644 -- "$source_dir/sensors.py" "$destdir$app/sensors.py"
install "${owners[@]}" -m 0644 -- "$source_dir/fan_commands.py" "$destdir$app/fan_commands.py"
install "${owners[@]}" -m 0644 -- "$source_dir/settings.py" "$destdir$app/settings.py"
install -D "${owners[@]}" -m 0755 -- "$source_dir/alienware-fan-control" "$destdir/usr/local/bin/alienware-fan-control"
install -D "${owners[@]}" -m 0644 -- "$source_dir/alienware-fan-control.desktop" "$destdir/usr/local/share/applications/alienware-fan-control.desktop"
install -D "${owners[@]}" -m 0644 -- "$scratch/modules-load" "$destdir/etc/modules-load.d/alienware-fan-control.conf"
install -D "${owners[@]}" -m 0440 -- "$scratch/sudoers" "$destdir$rule"

if [[ -e $destdir$old_rule || -L $destdir$old_rule ]]; then
    echo 'Removing the old sudoers rule because its user-writable helper could run modified code as root.' >&2
    rm -- "$destdir$old_rule"
fi
printf 'Installed Alienware Fan Control for %s. Launch with alienware-fan-control.\n' "$SUDO_USER"
