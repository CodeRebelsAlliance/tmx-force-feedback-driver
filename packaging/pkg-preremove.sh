#!/bin/sh
# Debian/RPM pre-remove: stop the monitor if it was enabled.
if command -v systemctl >/dev/null 2>&1; then
    systemctl stop tmx-init.service 2>/dev/null || true
    systemctl disable tmx-init.service 2>/dev/null || true
fi
exit 0
