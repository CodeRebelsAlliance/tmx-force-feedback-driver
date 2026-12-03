#!/bin/sh
# Debian/RPM post-install: reload udev and systemd, but do not enable the
# service automatically.  The user decides when to start the monitor.
set -e
if command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules 2>/dev/null || true
    udevadm trigger --subsystem-match=usb 2>/dev/null || true
fi
if command -v systemctl >/dev/null 2>&1; then
    systemctl daemon-reload 2>/dev/null || true
fi
exit 0
