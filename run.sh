#!/usr/bin/env bash
# PXE Studio launcher: re-executes itself through sudo/doas when needed.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if [ "$(id -u)" -ne 0 ]; then
    echo "PXE Studio нужны права root для портов DHCP (67/4011) и TFTP (69)."
    if command -v sudo >/dev/null 2>&1; then
        exec sudo -- "$0" "$@"
    elif command -v doas >/dev/null 2>&1; then
        exec doas -- "$0" "$@"
    else
        echo "Запустите вручную от root: sudo python3 -m pxe_studio $*" >&2
        exit 1
    fi
fi

exec python3 -u -m pxe_studio "$@"
