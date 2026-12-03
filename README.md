# TMX Control

**Thrustmaster TMX Force Feedback Linux Driver + tray application.**

TMX Control brings the Thrustmaster TMX into full PC mode on Linux, keeps it
there across hotplug and reboot, and gives you a native Qt window for the
settings that normally live in sysfs. It uses the existing `hid-t150` DKMS
driver for evdev input and force feedback; this project provides the missing
userspace initializer, a safety watchdog, the GUI and packaging.

![TMX Control](docs/screenshot.png)

## Features

- Automatic mode switch `044f:b67e`/`044f:b65d` → `044f:b67f` over libusb.
- Monitor service for power-on, hotplug and reboot.
- Lightweight PySide6 window that follows the system theme.
- Steering-wheel tray icon:
  - red: no wheel
  - yellow: initializing
  - green: ready
  - blinking red: error
- Live steering, throttle, brake, clutch, button and D-pad display.
- Rotation range (270–900°), force-feedback gain and autocenter controls.
- Short, opt-in constant/sine/spring/damper tests with automatic stop.
- Removes the artificial `ABS_X flat=4095` centre deadzone that ETS2 honours.
- Game-exit safety watchdog: sets `FF_GAIN=0` when the last game closes and
  restores the configured gain when a game opens the wheel.
- Update checker and optional automatic updates through the CodeRebelsAlliance
  CDN.
- Portable installer plus `.deb`/`.rpm` release packages for Arch,
  Debian/Ubuntu, Fedora, openSUSE and other systemd/udev distributions.

## Status

Tested on:

| Item | Value |
|---|---|
| Distribution | CachyOS (Arch-based, rolling) |
| Kernel | `7.3.6-3-cachyos` |
| Wheel | Thrustmaster TMX |
| USB IDs | `044f:b67e` → `044f:b65d` → `044f:b67f` |
| Firmware | v20 (`56 14 00 00`) |
| Input/FF driver | `hid-t150` (DKMS) |
| Game | Euro Truck Simulator 2 (app 227300, native Linux) |

Verified by feel and logs:

- GIP/generic → full PC mode switch and automatic hotplug re-initialization.
- Steering `0–65426`, three pedals `0–1023`, 13 buttons and the D-pad.
- Range 270° ↔ 900°.
- Constant (both directions), sine, spring and damper effects; immediate stop.
- In-game ETS2 steering resistance, engine/road effects and game-exit stop.
- Steering deadzone fix confirmed by ETS2’s `flat: 0` axis log.
- One usable TMX in ETS2.

The detailed evidence is in [docs/TESTLOG.md](docs/TESTLOG.md). The protocol
notes are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Requirements

- Linux with Python 3.10+.
- PySide6, `libusb1` and `python-evdev`.
- The `hid-t150` DKMS driver for TMX input and force feedback.
- systemd and udev for the monitor service and USB permissions (recommended).
- A desktop with a system tray for the tray icon.

Install the Python modules with your distribution:

| Distribution | Command |
|---|---|
| Arch / CachyOS | `sudo pacman -S python-libusb1 python-evdev pyside6` |
| Debian / Ubuntu | `sudo apt install python3-libusb1 python3-evdev python3-pyside6.qtwidgets` |
| Fedora | `sudo dnf install python3-libusb1 python3-evdev python3-pyside6` |
| openSUSE | `sudo zypper install python3-libusb1 python3-evdev python3-pyside6` |
| Other | `python3 -m pip install --user libusb1 evdev PySide6` |

The installer checks these and prints the right command if something is
missing. It does **not** install packages or kernel modules automatically.

### `hid-t150` driver

The userspace initializer only switches the wheel into full mode; input and
force feedback come from `hid-t150`.

- Arch/CachyOS: install `t150_driver-dkms-git` from the AUR, then
  `sudo modprobe hid-t150`.
- Debian/Fedora/openSUSE/other: build the DKMS module from
  <https://github.com/scarburato/t150_driver> following its README, or use a
  distribution package if one exists.
- Check with `modinfo hid-t150`. The installer prints a warning if it is
  missing.

## Install from a release

Download the latest release from
<https://github.com/CodeRebelsAlliance/tmx-force-feedback-driver/releases>
or from the CDN app page:
<https://cdn.by-cra.net/app/cra-apps/tmx-force-feedback-driver>.

### Portable tarball (any distribution)

```sh
tar xf TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz
cd TMXForceFeedbackDriver-0.2.0
./install.sh --user
systemctl --user enable --now tmx-init.service
tmx-gui
```

For a system-wide install:

```sh
sudo ./install.sh --system --enable-service
tmx-gui
```

The installer copies the Python package, launchers, desktop entry, icon,
systemd unit and udev rule. A user install asks before using `sudo` to install
the USB permission rule; use `--no-udev` to skip it. `--no-service` skips the
monitor unit, and `--no-gui` installs the CLI/monitor only.

### Debian / Ubuntu

```sh
sudo apt install ./TMXForceFeedbackDriver-0.2.0-linux-x64.deb
sudo systemctl enable --now tmx-init.service
tmx-gui
```

### Fedora / openSUSE

```sh
sudo dnf install ./TMXForceFeedbackDriver-0.2.0-linux-x64.rpm
# or: sudo zypper install ./TMXForceFeedbackDriver-0.2.0-linux-x64.rpm
sudo systemctl enable --now tmx-init.service
tmx-gui
```

### Arch / CachyOS

Use the portable tarball installer above, or install the package files from
the release. The Python dependency names are listed in
[Requirements](#requirements).

### USB permissions

If you skipped the udev rule, install it manually:

```sh
sudo install -m 0644 udev/99-tmx-init.rules /etc/udev/rules.d/99-tmx-init.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb
```

The rule grants access to `044f:b65d` and `044f:b67e`; full-mode `b67f` is
handled by `hid-t150`.

## Use

Launch **TMX Control** from the application menu or run `tmx-gui`. Closing the
window keeps it in the tray; use the tray menu to show it again or quit.

- **Initialize wheel** switches the wheel to full PC mode.
- **Wheel settings** writes `range`, `gain` and `autocenter` to the
  `hid-t150` sysfs device.
- **Force feedback test** is disabled until you enable motor tests and confirm
  that the wheel is free to move. Each test is a one-second, low-gain effect
  with automatic stop and erase.
- **Updates** checks the CDN. Automatic checks are on by default; automatic
  installation is opt-in.
- **Start TMX Control at login** writes a user autostart entry.

The tray icon reflects the state at a glance. Hover it for the current USB
mode and firmware.

## Automatic updates and CDN

Releases are published as GitHub releases and are automatically indexed by
the CRA CDN catalog. The app checks:

```text
https://cdn.by-cra.net/list?source=cra-apps&package=tmx-force-feedback-driver&category=files
```

It compares semantic versions, downloads the Linux x64 tarball, verifies the
published SHA-256 checksum, and runs the packaged installer in update mode.
User installs update in place; system installs use `pkexec` for the root
prompt. The kernel `hid-t150` module is managed by DKMS, not by this updater.

The CDN catalog source is in the sibling `cdn` repository; the TMX app entry,
icon, banner and details page live under `app/static/apps/tmx-force-feedback-driver`
and `app/templates/details/apps/tmx-force-feedback-driver.html`.

## Uninstall

Portable install:

```sh
./uninstall.sh --user
# or: sudo ./uninstall.sh --system
```

Package install:

```sh
sudo apt remove tmx-driver      # Debian/Ubuntu
sudo dnf remove tmx-driver      # Fedora
```

The uninstaller removes the service, launchers, desktop entry, icon and
(optionally) the udev rule. Use `--purge` to remove user configuration and
cache.

## Build from source

```sh
git clone https://github.com/CodeRebelsAlliance/tmx-force-feedback-driver
cd tmx-force-feedback-driver
make test
python3 -m tmxgui          # run the GUI from the checkout
python3 -m tmxdrv status   # CLI status
```

Build release artifacts:

```sh
./packaging/build-release.sh 0.2.0
# dist/TMXForceFeedbackDriver-0.2.0-linux-x64.tar.gz
# dist/TMXForceFeedbackDriver-0.2.0-linux-x64.deb   (when nfpm is installed)
# dist/TMXForceFeedbackDriver-0.2.0-linux-x64.rpm
# dist/TMXForceFeedbackDriver-0.2.0-SHA256SUMS.txt
```

The GitHub Actions workflow `.github/workflows/release.yml` runs the tests,
validates that the pushed tag matches `VERSION`, builds all artifacts with
`nfpm`, and publishes them as a GitHub release. The CDN resolves the new
release tags automatically.

## Troubleshooting

- **USB access denied** — install the udev rule (above) and replug the wheel.
- **Wheel stays `b65d`** — run `tmx-init init -v` or press Initialize; check
  that the USB node is writable. A replug is a safe retry.
- **Wheel is `b67f` but no FFB** — check
  `readlink /sys/bus/hid/devices/0003:044F:B67F.*/driver`; it must be
  `hid-t150`. Install the DKMS module if needed.
- **Large centre deadzone in ETS2** — restart ETS2 after the monitor clears
  `ABS_X flat/fuzz`; the log should show `fuzz: 0, flat: 0`.
- **Wheel still pulls after a game exits** — the monitor watchdog should set
  gain 0 within 0.5 s. Check `systemctl status tmx-init`; as an immediate
  stop, run `tmx-init` with a small Python/evdev call or restart the monitor.
- **Only vibration, no steering resistance in ETS2** — make sure no old
  `tmx-ff-wrapper.sh` shim is in the Steam launch options. The verified path
  uses `hid-t150` directly.
- **Old `tmdrv` process at 100% CPU** — remove the obsolete
  `/etc/udev/rules.d/99-tmx-autoload.rules` and reload udev.

## Implementation notes

- Mode switch: `0x41/83/wValue=0x0001` (GIP → generic) and
  `0x41/83/wValue=0x0007` (generic → full). The wheel resets USB while
  processing the request, so EPIPE/ENODEV is expected.
- `hid-t150` provides the evdev joystick and force feedback. The userspace
  monitor never claims the interface in full mode.
- The monitor clears `ABS_X flat/fuzz` after udev has applied the input ACL.
- The monitor saves the current FF gain before muting an idle wheel and
  restores it when a game opens the device.
- The `LD_PRELOAD` direction shim in `tools/` was an investigation; it is not
  used because ETS2 carries steering force on directions `0x4000`/`0xC000`,
  which the original driver already handles. The wrapper only loads it when
  `TMX_FF_SHIM=1`.

## License

GPL-3.0. See [LICENSE](LICENSE).
