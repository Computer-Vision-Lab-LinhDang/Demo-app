#!/usr/bin/env bash
# Install USB access rules for IBScan/legacy fingerprint sensors.
#
# This does not install vendor runtime libraries. Use it when the hardware may
# be plugged in before the full IBScanUltimate SDK is available.

set -euo pipefail

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "Run as root: sudo bash $0"
  exit 1
fi

cat > /etc/udev/rules.d/99-fingerprint.rules <<'EOF'
# Integrated Biometrics IBScan FIVE-0
SUBSYSTEM=="usb", ATTR{idVendor}=="113f", ATTR{idProduct}=="1500", MODE="0666", GROUP="plugdev"
SUBSYSTEM=="usb", ATTR{idVendor}=="113f", ATTR{idProduct}=="1500", ENV{UDISKS_IGNORE}="1"

# Legacy USB fingerprint sensor used by the prototype
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="5720", MODE="0666", GROUP="plugdev"
SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="5720", ENV{UDISKS_IGNORE}="1"

# If legacy devices are bound as mass storage, unbind them on plug.
ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="0483", ATTR{idProduct}=="5720", RUN+="/bin/sh -c 'for i in /sys/bus/usb/drivers/usb-storage/*:*; do [ -d \"$i\" ] && echo $(basename $i) > /sys/bus/usb/drivers/usb-storage/unbind 2>/dev/null || true; done'"
EOF

udevadm control --reload-rules
udevadm trigger

REAL_USER="${SUDO_USER:-}"
if [[ -n "${REAL_USER}" && "${REAL_USER}" != "root" ]]; then
  usermod -aG plugdev "${REAL_USER}" 2>/dev/null || true
fi

echo "Installed /etc/udev/rules.d/99-fingerprint.rules"
echo "Replug the sensor, then run scripts/jetson_sensor_probe.sh"
