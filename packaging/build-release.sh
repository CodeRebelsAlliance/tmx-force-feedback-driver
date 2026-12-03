#!/bin/sh
# Build the portable release tarball and (when nfpm is available) .deb/.rpm.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VERSION=${1:-$(cat "$ROOT/VERSION")}
OUT=${2:-$ROOT/dist}
NAME="TMXForceFeedbackDriver-$VERSION"
STAGE="$OUT/$NAME"
PKG="$OUT/pkgroot"

rm -rf "$OUT"
mkdir -p "$STAGE"

for item in tmxdrv tmxgui bin systemd udev packaging docs README.md CHANGELOG.md LICENSE VERSION install.sh uninstall.sh; do
    cp -R "$ROOT/$item" "$STAGE/"
done
find "$STAGE" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$STAGE" -type f -name '*.pyc' -delete
find "$STAGE" -type f -name '*.so' -delete

tar -C "$OUT" -czf "$OUT/$NAME-linux-x64.tar.gz" "$NAME"

# Package root for nfpm: distro packages use /usr, not /usr/local.
mkdir -p \
    "$PKG/usr/bin" \
    "$PKG/usr/lib/tmx-driver" \
    "$PKG/usr/lib/systemd/system" \
    "$PKG/usr/lib/udev/rules.d" \
    "$PKG/usr/share/applications" \
    "$PKG/usr/share/icons/hicolor/256x256/apps" \
    "$PKG/usr/share/doc/tmx-driver"
cp -R "$ROOT/tmxdrv" "$ROOT/tmxgui" "$PKG/usr/lib/tmx-driver/"
find "$PKG" -type d -name __pycache__ -prune -exec rm -rf {} +
find "$PKG" -type f -name '*.pyc' -delete
install -m 0644 "$ROOT/VERSION" "$PKG/usr/lib/tmx-driver/VERSION"

cat > "$PKG/usr/bin/tmx-init" <<'EOF'
#!/bin/sh
PYTHONPATH="/usr/lib/tmx-driver${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m tmxdrv "$@"
EOF
cat > "$PKG/usr/bin/tmx-gui" <<'EOF'
#!/bin/sh
export TMX_GUI=1
PYTHONPATH="/usr/lib/tmx-driver${PYTHONPATH:+:$PYTHONPATH}" exec /usr/bin/python3 -m tmxgui "$@"
EOF
chmod 0755 "$PKG/usr/bin/tmx-init" "$PKG/usr/bin/tmx-gui"

sed 's|@EXEC@|/usr/bin/tmx-gui|g' "$ROOT/packaging/tmx-gui.desktop" \
    > "$PKG/usr/share/applications/tmx-gui.desktop"
chmod 0644 "$PKG/usr/share/applications/tmx-gui.desktop"
install -m 0644 "$ROOT/packaging/icons/tmx-gui.png" \
    "$PKG/usr/share/icons/hicolor/256x256/apps/tmx-gui.png"

cat > "$PKG/usr/lib/systemd/system/tmx-init.service" <<'EOF'
[Unit]
Description=Thrustmaster TMX mode initializer
After=systemd-udevd.service
[Service]
Type=simple
Environment=PYTHONPATH=/usr/lib/tmx-driver
ExecStart=/usr/bin/tmx-init monitor
Restart=always
RestartSec=2
Nice=10
[Install]
WantedBy=multi-user.target
EOF
chmod 0644 "$PKG/usr/lib/systemd/system/tmx-init.service"
install -m 0644 "$ROOT/udev/99-tmx-init.rules" "$PKG/usr/lib/udev/rules.d/99-tmx-init.rules"

for doc in README.md CHANGELOG.md LICENSE docs/PROTOCOL.md docs/TESTLOG.md docs/screenshot.png; do
    [ -f "$ROOT/$doc" ] && install -m 0644 "$ROOT/$doc" "$PKG/usr/share/doc/tmx-driver/$(basename "$doc")"
done

# nfpm config (absolute paths avoid cwd surprises).
cat > "$OUT/nfpm.yaml" <<EOF
name: tmx-driver
arch: amd64
platform: linux
version: "$VERSION"
section: utils
priority: optional
maintainer: CodeRebelsAlliance <noreply@by-cra.net>
description: |
  Userspace initializer, monitor and Qt tray GUI for the Thrustmaster TMX
  force-feedback wheel. Requires the hid-t150 DKMS driver for evdev/FFB.
vendor: CodeRebelsAlliance
homepage: https://github.com/CodeRebelsAlliance/tmx-force-feedback-driver
license: GPL-3.0-or-later
depends:
  - python3
overrides:
  deb:
    depends:
      - python3
      - python3-libusb1
      - python3-evdev
      - python3-pyside6.qtwidgets
  rpm:
    depends:
      - python3
      - python3-libusb1
      - python3-evdev
      - python3-pyside6
contents:
  - src: "$PKG/usr"
    dst: /usr
    type: tree
scripts:
  postinstall: "$ROOT/packaging/pkg-postinstall.sh"
  preremove: "$ROOT/packaging/pkg-preremove.sh"
EOF

if command -v nfpm >/dev/null 2>&1; then
    nfpm package --config "$OUT/nfpm.yaml" --packager deb \
        --target "$OUT/$NAME-linux-x64.deb"
    nfpm package --config "$OUT/nfpm.yaml" --packager rpm \
        --target "$OUT/$NAME-linux-x64.rpm"
else
    echo "nfpm not found: built the portable tarball only." >&2
fi

(
    cd "$OUT"
    sha256sum \
        "$NAME-linux-x64.tar.gz" \
        $( [ -f "$NAME-linux-x64.deb" ] && echo "$NAME-linux-x64.deb" ) \
        $( [ -f "$NAME-linux-x64.rpm" ] && echo "$NAME-linux-x64.rpm" ) \
        > "$NAME-SHA256SUMS.txt"
)

echo "Built $VERSION artifacts in $OUT:"
find "$OUT" -maxdepth 1 -type f -printf '  %f\n' | sort
