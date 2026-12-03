# Thrustmaster TMX on Linux (CachyOS)

Userspace initialization and monitoring for the Thrustmaster TMX racing wheel,
with force feedback through the existing `hid-t150` evdev driver.

The TMX does not switch itself to its full PC personality on Linux.  It first
appears as `044f:b67e` (Xbox/GIP) or `044f:b65d` (generic "Thrustmaster FFB
Wheel"), with no usable wheel input.  This project sends the vendor mode-switch
request over libusb, waits for `044f:b67f` to re-enumerate, and keeps a small
monitor running so the switch also happens after hotplug or reboot.

Once the wheel is in `b67f`, the already-packaged DKMS driver `hid-t150`
provides one evdev joystick with steering, pedals, buttons, range/gain sysfs
controls and force feedback.  This repository does **not** replace or modify
that driver; it supplies the missing userspace initialization and packaging.

## Status

Tested on:

| Item | Value |
|---|---|
| Distribution | CachyOS (Arch-based, rolling) |
| Kernel | `7.3.6-3-cachyos` |
| Wheel | Thrustmaster TMX, USB `044f:b65d` → `044f:b67f` |
| Firmware | v20 (vendor request 86: `56 14 00 00`) |
| Input/FF driver | `hid-t150` (DKMS, already installed) |
| Game | _to be recorded_ |

Verified so far:

* cold attach shows `b67e` then `b65d`; `b65d` has no evdev node
* libusb request `0x41/83/wValue=0x0007` switches `b65d` → `b67f`
* `b67f` binds `hid-t150` automatically and creates `event15`/`js1`
* firmware, range (270/900), gain and autocenter sysfs attributes are present
* `FF_CONSTANT`, `FF_PERIODIC`, `FF_SINE`, `FF_SAW_UP`, `FF_SAW_DOWN`,
  `FF_SPRING`, `FF_DAMPER`, `FF_RUMBLE`, `FF_GAIN` are advertised
* effect upload and erase succeed for all six effect types (no motor playback
  yet)

Pending hardware checks are marked in [Verification](#verification).

## Requirements

Already present on this machine (no installation performed by this project):

* Python 3 with `python-pyusb` and `python-evdev`
* `hid-t150` DKMS module (from `t150_driver-dkms-git`) and its dependencies
* a udev rule or system service that can access `044f:b65d`/`b67e`
* `fftest`/`jstest` from `joyutils` for optional manual checks

The repository ships a udev rule and systemd units; installation is optional
and requires your approval because it writes outside the checkout.

## Quick start from the checkout

```sh
# read-only status
python3 -m tmxdrv status

# switch b65d/b67e -> b67f (idempotent)
python3 -m tmxdrv init

# keep watching and initialize after hotplug
python3 -m tmxdrv monitor

# diagnose
python3 -m tmxdrv doctor
```

If the wheel is already in full mode, `init` prints
`already initialized` and sends nothing.

## Installation

### User-level (no sudo)

```sh
make install-user
systemctl --user daemon-reload
systemctl --user enable --now tmx-init.service
```

This installs:

* `~/.local/share/tmxdrv/` — the Python package
* `~/.local/bin/tmx-init` — the launcher
* `~/.config/systemd/user/tmx-init.service` — the monitor

The user service starts at login.  The wheel must already be accessible to
your user; the repository's udev rule grants that.

### System-wide (root, recommended for boot/hotplug before login)

```sh
sudo make install-system
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb
sudo systemctl daemon-reload
sudo systemctl enable --now tmx-init.service
```

This installs the package under `/usr/local/lib/tmxdrv`, the launcher
`/usr/local/bin/tmx-init`, the system unit, and
`/etc/udev/rules.d/99-tmx-init.rules`.  The system service runs as root, so it
does not depend on a logged-in session and initializes the wheel at boot and
on hotplug.

### Remove obsolete rules

Older attempts on this machine left:

* `/etc/udev/rules.d/99-tmx-autoload.rules` — starts
  `/home/leminegaming/Apps/TMX/tmdrv.py` (the file does not exist) and an old
  `tmdrv-master` copy that can spin at 100% CPU while waiting for `b67f`
* `/etc/udev/rules.d/99-thrustmaster-tmx.rules` — grants `0666` to the USB
  nodes

After installing this project, remove or disable the obsolete autoload rule
(with approval) and reload udev:

```sh
sudo rm /etc/udev/rules.d/99-tmx-autoload.rules
sudo udevadm control --reload-rules
```

Keep a permissions rule for `b65d`/`b67e`; `99-tmx-init.rules` replaces it.

### Uninstall

```sh
make uninstall-user                 # user-level
sudo make uninstall-system          # system-wide
```

Then reload systemd/udev as printed by the target.

## Verification

```sh
python3 -m tmxdrv status
python3 -m tmxdrv doctor
```

Expected full-mode output includes:

```
TMX: Thrustmaster TMX Racing Wheel (044f:b67f, full PC mode)
  firmware: v20
  driver: hid-t150
  input: /dev/input/event15 (Thrustmaster Thrustmaster TMX Racing Wheel)
  range: 900 deg, gain: 49150, autocenter: 32767 (disabled)
  force feedback: FF_RUMBLE, FF_PERIODIC, FF_CONSTANT, FF_SPRING, ...
```

### Steering, pedals, buttons

No motor movement:

```sh
python3 -m tmxdrv inputtest --seconds 20
```

Turn the wheel lock-to-lock, press each pedal fully and press every button.
The report shows min/max per axis and the buttons seen.

### Force feedback

Upload/erase only (no motor movement):

```sh
python3 -m tmxdrv fftest --effect all --upload-only
```

Motor tests require explicit confirmation and a free wheel:

```sh
# Start low and short.  Hold the wheel loosely; it will move.
python3 -m tmxdrv fftest --effect constant --play --enable-motion \
    --gain 0x2000 --level 0x2000 --duration 1
```

Then test `sine`, `spring` and `damper` the same way.  The tool always sends
stop and erase on exit, including Ctrl-C.  Record what is actually felt; an
upload alone is not proof that the motor moved.

### Range

The TMX supports 270..900 degrees:

```sh
HID=$(echo /sys/bus/hid/devices/0003:044F:B67F.*)
echo 270 | sudo tee "$HID/range"
echo 900 | sudo tee "$HID/range"
```

The sysfs file is normally writable by the user via the packaged rule; `sudo`
is only a fallback.

### Game

Launch a game with the wheel in `b67f`, confirm it sees exactly one wheel
(not a generic X-Box pad), map steering/pedals/buttons, and verify force
feedback in a short drive.  Candidate titles installed on this machine:
Euro Truck Simulator 2, American Truck Simulator, Assetto Corsa, Assetto
Corsa Competizione, BeamNG.drive, Forza Horizon 5.

## How it works

```
b67e (GIP) --0x41/83/0x0001--> b65d (generic) --0x41/83/0x0007--> b67f (full)
                                                                    |
                                                          hid-t150 binds
                                                          evdev + FF
```

The initializer is in `tmxdrv/usb.py` and `tmxdrv/init.py`; the monitor is
`tmxdrv/init.py:monitor`.  It uses libusb only for the mode switch.  In full
mode it never claims the interface, so `hid-t150` remains in control.

The protocol details, including the two-packet TMX quirk, firmware request,
sysfs attributes and the `hid-t150` force-feedback packet format, are in
[docs/PROTOCOL.md](docs/PROTOCOL.md).

## Why not a pure-uinput driver?

A pure-userspace evdev/FF device would have to:

1. claim the USB interface (detaching `usbhid`/`hid-t150`),
2. parse the TMX input reports itself,
3. translate evdev FF upload/play/stop requests into the wheel's raw
   interrupt-OUT packets, and
4. acknowledge uinput FF uploads/erases correctly.

Step 3 is a reimplementation of the existing, working `hid-t150` packet
format.  The project therefore keeps the userspace part where it is needed
(the mode switch, which no in-tree driver performs for the TMX) and reuses
the installed driver for the standard evdev/FF interface.  If a no-kernel-module
requirement is added, the protocol notes above are the starting point for a
uinput implementation.

## Safety

* No firmware changes are made.
* `init` only sends the documented mode-switch request.
* `fftest` refuses motor playback unless `--enable-motion` is passed; start
  with a low gain and a short duration, and keep hands clear.
* The wheel is left stopped and effects are erased on normal exit and Ctrl-C.

## Troubleshooting

* `USB access denied` — install `udev/99-tmx-init.rules` (or run the system
  service as root) and reload udev.
* Wheel stays `b65d` — run `python3 -m tmxdrv init -v`; check that the USB
  node is writable.  A USB replug is a safe retry.
* Wheel is `b67f` but no FF — check `readlink
  /sys/bus/hid/devices/0003:044F:B67F.*/driver`; it must be `hid-t150`.
  `sudo modprobe hid-t150` is the fallback.
* Two wheels in a game — remove the old autoload rule and ensure only
  `hid-t150` is bound to `b67f`; do not load `hid-tmff2` for the TMX.
* Old `tmdrv` process at 100% CPU — it is the obsolete udev rule; remove it.
