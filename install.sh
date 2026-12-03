#!/bin/sh
# TMX Control / tmx-driver installer.
#
# Portable across systemd/udev Linux distributions.  It does not install
# Python packages or kernel modules; it checks them and prints the right
# command for your distribution.
set -eu

SRC_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
VERSION=$(cat "$SRC_DIR/VERSION" 2>/dev/null || echo "0.0.0")
MODE="user"
PREFIX=""
ENABLE_SERVICE=0
INSTALL_SERVICE=1
INSTALL_UDEV=1
INSTALL_GUI=1
ASSUME_YES=0
UPDATE=0
CHECK_ONLY=0

usage() {
    cat <<EOF
TMX Control installer $VERSION

Usage: $0 [options]

  --user              install for the current user (default)
  --system            install system-wide (run as root; default prefix /usr/local)
  --prefix DIR        install prefix (default: \$HOME/.local or /usr/local)
  --enable-service    enable and start the background monitor service
  --no-service        do not install the systemd unit
  --no-udev           do not install the USB permission rule
  --no-gui            CLI/monitor only; do not require PySide6
  --update            non-interactive update (preserve service/config state)
  --yes               assume yes for prompts
  --check             check dependencies and exit
  -h, --help          show this help

Dependencies:
  python3, python3-libusb1, python3-evdev, PySide6 (GUI), hid-t150 DKMS driver.
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --user) MODE="user" ;;
        --system) MODE="system" ;;
        --prefix) shift; PREFIX=${1:-} ;;
        --enable-service) ENABLE_SERVICE=1 ;;
        --no-service) INSTALL_SERVICE=0 ;;
        --no-udev) INSTALL_UDEV=0 ;;
        --no-gui) INSTALL_GUI=0 ;;
        --update) UPDATE=1; ASSUME_YES=1 ;;
        --yes|-y) ASSUME_YES=1 ;;
        --check) CHECK_ONLY=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

if [ "$MODE" = "system" ]; then
    PREFIX=${PREFIX:-/usr/local}
    if [ "$(id -u)" -ne 0 ]; then
        echo "System install requires root. Run: sudo $0 --system" >&2
        exit 1
    fi
else
    PREFIX=${PREFIX:-$HOME/.local}
fi

LIBDIR="$PREFIX/lib/tmx-driver"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/256x256/apps"
DOCDIR="$PREFIX/share/doc/tmx-driver"
if [ "$MODE" = "system" ]; then
    UNITDIR="/etc/systemd/system"
    UNIT_WANTED="multi-user.target"
else
    UNITDIR="$HOME/.config/systemd/user"
    UNIT_WANTED="default.target"
fi
UDEV_RULE="/etc/udev/rules.d/99-tmx-init.rules"

PYTHON=${PYTHON:-python3}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "python3 is required." >&2
    exit 1
fi

detect_hints() {
    os_id=""
    os_like=""
    if [ -r /etc/os-release ]; then
        . /etc/os-release
        os_id=${ID:-}
        os_like=${ID_LIKE:-}
    fi
    case "$os_id $os_like" in
        *arch*|*manjaro*)
            echo "  Arch:   sudo pacman -S python-libusb1 python-evdev pyside6"
            ;;
        *debian*|*ubuntu*|*linuxmint*|*pop*)
            echo "  Debian: sudo apt install python3-libusb1 python3-evdev python3-pyside6.qtwidgets"
            ;;
        *fedora*|*rhel*|*centos*)
            echo "  Fedora: sudo dnf install python3-libusb1 python3-evdev python3-pyside6"
            ;;
        *suse*)
            echo "  openSUSE: sudo zypper install python3-libusb1 python3-evdev python3-pyside6"
            ;;
        *)
            echo "  Generic: $PYTHON -m pip install --user libusb1 evdev PySide6"
            ;;
    esac
}

check_deps() {
    missing=""
    "$PYTHON" -c 'import usb1' >/dev/null 2>&1 || missing="$missing libusb1"
    "$PYTHON" -c 'import evdev' >/dev/null 2>&1 || missing="$missing evdev"
    if [ "$INSTALL_GUI" = 1 ]; then
        "$PYTHON" -c 'import PySide6' >/dev/null 2>&1 || missing="$missing PySide6"
    fi
    if [ -n "$missing" ]; then
        echo "Missing Python modules:$missing" >&2
        detect_hints >&2
        return 1
    fi
    return 0
}

if [ "$CHECK_ONLY" = 1 ]; then
    echo "TMX Control installer $VERSION"
    echo "Mode: $MODE"
    echo "Prefix: $PREFIX"
    check_deps && echo "Python dependencies: OK"
    if command -v modinfo >/dev/null 2>&1 && modinfo hid-t150 >/dev/null 2>&1; then
        echo "hid-t150 module: available"
    else
        echo "hid-t150 module: NOT available (install t150_driver-dkms for FFB)"
    fi
    if command -v systemctl >/dev/null 2>&1; then
        echo "systemd: available"
    else
        echo "systemd: not found (monitor service will not be installed)"
    fi
    exit 0
fi

if ! check_deps; then
    echo "Install the missing modules, or use --no-gui for a CLI-only install." >&2
    exit 1
fi

confirm() {
    if [ "$ASSUME_YES" = 1 ]; then
        return 0
    fi
    printf '%s [y/N] ' "$1"
    read -r answer
    case "$answer" in y|Y|yes|YES) return 0 ;; *) return 1 ;; esac
}

copy_tree() {
    source=$1
    target=$2
    install -d "$target"
    cp -R "$source"/. "$target"/
    find "$target" -type d -name __pycache__ -prune -exec rm -rf {} +
    find "$target" -type f -name '*.pyc' -delete
}

install_desktop() {
    if [ "$INSTALL_GUI" != 1 ]; then
        return
    fi
    install -d "$APPDIR" "$ICONDIR"
    sed "s|@EXEC@|$BINDIR/tmx-gui|g" "$SRC_DIR/packaging/tmx-gui.desktop" > "$APPDIR/tmx-gui.desktop"
    chmod 0644 "$APPDIR/tmx-gui.desktop"
    if [ -f "$SRC_DIR/packaging/icons/tmx-gui.png" ]; then
        install -m 0644 "$SRC_DIR/packaging/icons/tmx-gui.png" "$ICONDIR/tmx-gui.png"
    fi
}

write_wrappers() {
    install -d "$BINDIR"
    cat > "$BINDIR/tmx-init" <<EOF
#!/bin/sh
PYTHONPATH="$LIBDIR\${PYTHONPATH:+:\$PYTHONPATH}" exec "$PYTHON" -m tmxdrv "\$@"
EOF
    chmod 0755 "$BINDIR/tmx-init"
    if [ "$INSTALL_GUI" = 1 ]; then
        cat > "$BINDIR/tmx-gui" <<EOF
#!/bin/sh
export TMX_GUI=1
PYTHONPATH="$LIBDIR\${PYTHONPATH:+:\$PYTHONPATH}" exec "$PYTHON" -m tmxgui "\$@"
EOF
        chmod 0755 "$BINDIR/tmx-gui"
    fi
}

write_service() {
    if [ "$INSTALL_SERVICE" != 1 ]; then
        return
    fi
    install -d "$UNITDIR"
    cat > "$UNITDIR/tmx-init.service" <<EOF
[Unit]
Description=Thrustmaster TMX mode initializer
After=systemd-udevd.service
[Service]
Type=simple
Environment=PYTHONPATH=$LIBDIR
ExecStart=$BINDIR/tmx-init monitor
Restart=always
RestartSec=2
Nice=10
[Install]
WantedBy=$UNIT_WANTED
EOF
    chmod 0644 "$UNITDIR/tmx-init.service"
    if command -v systemctl >/dev/null 2>&1; then
        if [ "$MODE" = "user" ]; then
            systemctl --user daemon-reload 2>/dev/null || true
            if [ "$ENABLE_SERVICE" = 1 ]; then
                systemctl --user enable --now tmx-init.service
            fi
        else
            systemctl daemon-reload 2>/dev/null || true
            if [ "$ENABLE_SERVICE" = 1 ]; then
                systemctl enable --now tmx-init.service
            fi
        fi
        if [ "$UPDATE" = 1 ]; then
            if [ "$MODE" = "user" ]; then
                if systemctl --user is-active --quiet tmx-init.service; then
                    systemctl --user restart tmx-init.service || true
                fi
            else
                if systemctl is-active --quiet tmx-init.service; then
                    systemctl restart tmx-init.service || true
                fi
            fi
        fi
    fi
}

install_udev() {
    if [ "$INSTALL_UDEV" != 1 ]; then
        return
    fi
    if [ -f "$UDEV_RULE" ]; then
        return
    fi
    if [ "$MODE" = "system" ]; then
        install -m 0644 "$SRC_DIR/udev/99-tmx-init.rules" "$UDEV_RULE"
        command -v udevadm >/dev/null 2>&1 && udevadm control --reload-rules || true
        command -v udevadm >/dev/null 2>&1 && udevadm trigger --subsystem-match=usb || true
        return
    fi
    if [ "$UPDATE" = 1 ]; then
        echo "Note: USB permission rule is missing: $UDEV_RULE"
        echo "Install it with: sudo install -m 0644 '$SRC_DIR/udev/99-tmx-init.rules' '$UDEV_RULE'"
        return
    fi
    if confirm "Install the USB permission rule in /etc/udev/rules.d with sudo?"; then
        sudo install -m 0644 "$SRC_DIR/udev/99-tmx-init.rules" "$UDEV_RULE"
        sudo udevadm control --reload-rules || true
        sudo udevadm trigger --subsystem-match=usb || true
    else
        echo "Skipped udev rule. USB access may be denied until it is installed."
    fi
}

install -d "$LIBDIR" "$DOCDIR"
copy_tree "$SRC_DIR/tmxdrv" "$LIBDIR/tmxdrv"
if [ "$INSTALL_GUI" = 1 ]; then
    copy_tree "$SRC_DIR/tmxgui" "$LIBDIR/tmxgui"
fi
install -m 0644 "$SRC_DIR/VERSION" "$LIBDIR/VERSION"
write_wrappers
install_desktop
write_service
install_udev

for doc in README.md CHANGELOG.md LICENSE docs/PROTOCOL.md docs/TESTLOG.md; do
    if [ -f "$SRC_DIR/$doc" ]; then
        install -m 0644 "$SRC_DIR/$doc" "$DOCDIR/$(basename "$doc")"
    fi
done

if command -v modinfo >/dev/null 2>&1 && ! modinfo hid-t150 >/dev/null 2>&1; then
    echo "Warning: hid-t150 is not available; input/FFB will not work until the DKMS driver is installed." >&2
fi

echo "TMX Control $VERSION installed ($MODE, $PREFIX)."
if [ "$ENABLE_SERVICE" != 1 ] && [ "$INSTALL_SERVICE" = 1 ]; then
    if [ "$MODE" = "user" ]; then
        echo "Enable the monitor: systemctl --user enable --now tmx-init.service"
    else
        echo "Enable the monitor: systemctl enable --now tmx-init.service"
    fi
fi
echo "Run: $BINDIR/tmx-gui"
