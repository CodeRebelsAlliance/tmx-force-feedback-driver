#!/bin/sh
# TMX Control uninstaller.
set -eu

MODE="user"
PREFIX=""
ASSUME_YES=0
PURGE=0
REMOVE_UDEV=1

usage() {
    cat <<EOF
TMX Control uninstaller

Usage: $0 [options]
  --user            remove the current user's install (default)
  --system          remove the system-wide install (run as root)
  --prefix DIR      install prefix (default: \$HOME/.local or /usr/local)
  --purge           also remove user configuration/cache
  --no-udev         keep the USB permission rule
  --yes             assume yes
  -h, --help        show this help
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --user) MODE="user" ;;
        --system) MODE="system" ;;
        --prefix) shift; PREFIX=${1:-} ;;
        --purge) PURGE=1 ;;
        --no-udev) REMOVE_UDEV=0 ;;
        --yes|-y) ASSUME_YES=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

if [ "$MODE" = "system" ]; then
    PREFIX=${PREFIX:-/usr/local}
    if [ "$(id -u)" -ne 0 ]; then
        echo "System uninstall requires root. Run: sudo $0 --system" >&2
        exit 1
    fi
    UNITDIR="/etc/systemd/system"
else
    PREFIX=${PREFIX:-$HOME/.local}
    UNITDIR="$HOME/.config/systemd/user"
fi

LIBDIR="$PREFIX/lib/tmx-driver"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/256x256/apps"
DOCDIR="$PREFIX/share/doc/tmx-driver"
UDEV_RULE="/etc/udev/rules.d/99-tmx-init.rules"

confirm() {
    if [ "$ASSUME_YES" = 1 ]; then
        return 0
    fi
    printf '%s [y/N] ' "$1"
    read -r answer
    case "$answer" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

if command -v systemctl >/dev/null 2>&1; then
    if [ "$MODE" = "user" ]; then
        systemctl --user disable --now tmx-init.service 2>/dev/null || true
        systemctl --user daemon-reload 2>/dev/null || true
    else
        systemctl disable --now tmx-init.service 2>/dev/null || true
        systemctl daemon-reload 2>/dev/null || true
    fi
fi

rm -f "$BINDIR/tmx-init" "$BINDIR/tmx-gui"
rm -rf "$LIBDIR"
rm -f "$APPDIR/tmx-gui.desktop" "$ICONDIR/tmx-gui.png"
rm -rf "$DOCDIR"
rm -f "$UNITDIR/tmx-init.service"
rm -f "$HOME/.config/autostart/tmx-gui.desktop" 2>/dev/null || true

if [ "$REMOVE_UDEV" = 1 ] && [ -f "$UDEV_RULE" ]; then
    if [ "$MODE" = "system" ] || confirm "Remove the USB permission rule $UDEV_RULE?"; then
        if [ "$MODE" = "system" ]; then
            rm -f "$UDEV_RULE"
        else
            sudo rm -f "$UDEV_RULE"
        fi
        command -v udevadm >/dev/null 2>&1 && udevadm control --reload-rules || true
        command -v udevadm >/dev/null 2>&1 && udevadm trigger --subsystem-match=usb || true
    fi
fi

if [ "$PURGE" = 1 ]; then
    rm -rf "$HOME/.config/tmx-driver" "$HOME/.cache/CodeRebelsAlliance/TMXControl"
fi

echo "TMX Control removed ($MODE, $PREFIX)."
