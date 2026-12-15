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
    echo 'Run sudo ./uninstall.sh (staging tests require DESTDIR and --no-root-check).' >&2
    exit 1
fi

helper_dir=$destdir/usr/local/libexec/alienware-fan-control
app_dir=$destdir/usr/local/share/alienware-fan-control
rm -f -- \
    "$destdir/etc/sudoers.d/alienware-fan-control" \
    "$destdir/etc/modules-load.d/alienware-fan-control.conf" \
    "$destdir/usr/local/bin/alienware-fan-control" \
    "$destdir/usr/local/share/applications/alienware-fan-control.desktop" \
    "$helper_dir/fan-helper" "$app_dir/fan_control.py" "$app_dir/sensors.py" "$app_dir/fan_commands.py" "$app_dir/settings.py"
for directory in "$helper_dir" "$app_dir"; do
    if [[ -d $directory ]]; then
        rmdir --ignore-fail-on-non-empty -- "$directory"
    fi
done
echo 'Uninstalled Alienware Fan Control.'
