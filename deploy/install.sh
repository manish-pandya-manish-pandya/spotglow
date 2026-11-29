#!/bin/sh
# Installs spotglow as a service on a Raspberry Pi. Run from the project folder:
#   sudo deploy/install.sh
# Safe to run again; it never overwrites an existing /etc/spotglow.toml.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }
here=$(cd "$(dirname "$0")/.." && pwd)

python3 -c 'import sys, tomllib; sys.exit(sys.version_info < (3, 11))' 2>/dev/null \
    || { echo "spotglow needs Python 3.11 or newer." >&2; exit 1; }

install -d /opt/spotglow/spotglow
install -m 0644 "$here"/spotglow/*.py "$here"/spotglow/preview.html /opt/spotglow/spotglow/
install -m 0644 "$here"/README.md /opt/spotglow/
[ -e /etc/spotglow.toml ] || install -m 0644 "$here"/deploy/spotglow.toml /etc/spotglow.toml

getent group spi >/dev/null || groupadd --system spi
install -m 0644 "$here"/deploy/60-spotglow-spi.rules /etc/udev/rules.d/
udevadm control --reload
udevadm trigger --subsystem-match=spidev || true

install -m 0644 "$here"/deploy/spotglow.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable spotglow.service
systemctl restart spotglow.service

if [ ! -e /dev/spidev0.0 ]; then
    cat >&2 <<'NOTE'

The SPI port is not switched on yet, so the service cannot reach the LEDs.
Add these lines to config.txt (/boot/firmware/config.txt) and reboot:

    dtparam=spi=on
    # Raspberry Pi 4 only: keep the SPI clock steady
    core_freq=500
    core_freq_min=500
NOTE
fi
echo "spotglow is installed. Settings: /etc/spotglow.toml   Test page: http://127.0.0.1:8765/"
