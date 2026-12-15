#!/bin/bash
# Exit codes: 0 success, 2 bad input, 3 unsupported hardware,
# 4 acpi_call missing, 5 ACPI call failed.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077

ACPI_CALL=/proc/acpi/call
dry_run=0

usage() {
    printf '%s\n' \
        'Usage: fan_helper.sh [--dry-run] cpu <0-100>' \
        '       fan_helper.sh [--dry-run] gpu <0-100>' \
        '       fan_helper.sh [--dry-run] both <cpu%> <gpu%>' \
        '       fan_helper.sh [--dry-run] profile <balanced|performance|quiet|gameshift>' >&2
    exit 2
}

call_acpi() {
    if (( dry_run )); then
        printf '%s\n' "$1"
        return
    fi

    local vendor product result
    if ! vendor=$(< /sys/class/dmi/id/sys_vendor) ||
       ! product=$(< /sys/class/dmi/id/product_name) ||
       [[ $vendor != Alienware || $product != 'Alienware 16X Aurora'* ]]; then
        echo 'Unsupported laptop model' >&2
        exit 3
    fi
    if [[ ! -e $ACPI_CALL ]]; then
        echo 'acpi_call kernel module is not loaded' >&2
        exit 4
    fi
    if ! printf '%s\n' "$1" > "$ACPI_CALL" || ! result=$(tr -d '\0' < "$ACPI_CALL"); then
        echo 'ACPI call failed' >&2
        exit 5
    fi
    if [[ $result == Error* ]]; then
        printf '%s\n' "$result" >&2
        exit 5
    fi
}

speed_hex() {
    [[ $1 =~ ^[0123456789]+$ ]] || return 1

    # Strip leading zeros before checking length and doing decimal arithmetic.
    local speed=${1#"${1%%[!0]*}"}
    speed=${speed:-0}
    (( ${#speed} <= 3 && speed <= 100 )) || return 1
    printf '%02X' "$speed"
}

if [[ ${1-} == --dry-run ]]; then
    dry_run=1
    shift
fi

case "${1-}" in
  cpu)
    [[ $# -eq 2 ]] || usage
    cpu_speed=$(speed_hex "$2") || usage
    call_acpi "\_SB.AMWW.WMAX 0 0x15 {0x02,0x32,0x${cpu_speed},0x00}"
    ;;
  gpu)
    [[ $# -eq 2 ]] || usage
    gpu_speed=$(speed_hex "$2") || usage
    call_acpi "\_SB.AMWW.WMAX 0 0x15 {0x02,0x33,0x${gpu_speed},0x00}"
    ;;
  both)
    [[ $# -eq 3 ]] || usage
    cpu_speed=$(speed_hex "$2") || usage
    gpu_speed=$(speed_hex "$3") || usage
    call_acpi "\_SB.AMWW.WMAX 0 0x15 {0x02,0x32,0x${cpu_speed},0x00}"
    call_acpi "\_SB.AMWW.WMAX 0 0x15 {0x02,0x33,0x${gpu_speed},0x00}"
    ;;
  profile)
    [[ $# -eq 2 ]] || usage
    case "$2" in
      balanced)    profile=0xA0 ;;
      performance) profile=0xA1 ;;
      quiet)       profile=0xA3 ;;
      gameshift)   profile=0xAB ;;
      *)           usage ;;
    esac
    call_acpi "\_SB.AMWW.WMAX 0 0x15 {0x01,${profile},0x00,0x00}"
    ;;
  *)
    usage
    ;;
esac
