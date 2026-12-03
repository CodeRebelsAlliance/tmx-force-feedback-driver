# Hardware test log

Observations from the physical TMX on this machine.  Upload success alone is
not counted as a force-feedback pass.

## Environment

| Item | Value |
|---|---|
| Date | 2026-12-03 |
| Kernel | `7.3.6-3-cachyos` |
| Distribution | CachyOS (rolling) |
| Wheel | Thrustmaster TMX |
| USB IDs | `044f:b67e` → `044f:b65d` → `044f:b67f` |
| Firmware | v20 (`56 14 00 00`) |
| Input driver | `hid-t150` (DKMS, already installed) |
| Game | Euro Truck Simulator 2, app 227300, native Linux |

## Mode switch

| Test | Result | Evidence |
|---|---|---|
| Cold attach | `b67e` then `b65d`, no evdev | `lsusb`, `/proc/bus/input/devices` |
| Manual libusb switch | `b65d` → `b67f` | `lsusb`, `tmxdrv status` |
| Automatic init after replug | pass | monitor log: `b67e` → 0x0001 → `b65d` → 0x0007 → `b67f`, `hid-t150`, fw 20 |
| Deadzone retry after permission race | pass | reset `flat=4095/fuzz=255`; monitor cleared to 0 within 0.5 s |
| Automatic init after reboot | pending final reboot | systemd service to be enabled |

## Input

| Control | Expected | Observed |
|---|---|---|
| Steering | full left/right, monotonic | `ABS_X` 0..65426, 3621 events |
| Clutch/brake/throttle | 0..1023 | `ABS_Y`, `ABS_RZ`, `ABS_THROTTLE` all 0..1023 |
| Buttons | all press/release | 13 buttons (0x120..0x12c), all seen |
| D-pad | four directions | `ABS_HAT0X/Y` −1..1 |
| Range 270/900 | readback and feel | 270 ↔ 900 readback verified |
| Steering deadzone | immediate response | `flat 4095 → 0`, `fuzz 255 → 0`; ETS2 log confirms `flat: 0`; user confirmed fixed |

## Force feedback (driver-level)

| Effect | Upload | Playback felt | Notes |
|---|---|---|---|
| Constant 90° | pass | clear pull left | 75% gain, level 0x7FFF, 1 s |
| Constant 270° | pass | clear pull right | direction reverses correctly |
| Sine | pass | clear vibration | 10 Hz, 75% gain |
| Spring | pass | resistance grows with angle | 5 s, coeff 0x7FFF |
| Damper | pass | resistance grows with speed | 5 s, coeff 0x7FFF |
| Gain change | pass | 12.5% imperceptible; 75% clear | expected threshold behaviour |
| Stop on Ctrl-C | pass | stopped immediately at ~1.5 s | `interrupted` cleanup logged |
| Game FFB | pass | steady steering resistance | ETS2, 50+ km/h |
| Stop on game exit | pass | wheel went light | monitor watchdog logged gain 0 |

## In-game (ETS2)

| Check | Result |
|---|---|
| Game sees exactly one wheel | pass: `Using '/dev/input/event15@usb-044f:b67f...' as ui_joy` |
| Steering/pedals/buttons mapped | pass |
| Force feedback in a drive | pass: steady resistance, speed/turn dependent |
| Wheel stops when game exits | pass: monitor watchdog set gain 0 |
| Reconnect restores operation | pass: replug → `b67f`, FFB pulse felt |

### ETS2 profile values used

`c_ff_enabled 1.0`, `c_ff_gain 8.0` (160%), `c_ff_hi_spd 1.0`,
`c_ff_lo_spd 1.0`, `c_ff_fricton 1.0`, `c_ff_engine 0.0`,
`c_ff_surface 0.0`, `c_ff_bumps 0.0`, `c_ff_collis 0.5`,
`c_ff_gearbox 0.32`, `c_ff_undrstr 1.0`, `c_ff_assist 1.0`,
`c_stm_simple 0.0`.

## Deployment status

* System-wide install and reboot were **not applied**: the user deferred them.
* The checkout runs the verified monitor manually; the wheel is in `b67f`.
* The packaging was validated in a temporary prefix:
  `make install-user USER_LIB=... USER_BIN=... USER_UNIT=...` installed the
  package and wrapper, the installed wrapper reported the wheel correctly,
  and `make uninstall-user` removed it.  No system files were changed.
* To deploy when approved:
  `sudo make install-system`
  `sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=usb`
  `sudo systemctl daemon-reload && sudo systemctl enable --now tmx-init.service`
  then reboot and run `python3 -m tmxdrv doctor` (or `/usr/local/bin/tmx-init doctor`).

## Remaining gaps

* Final reboot test (service enabled at boot) — deferred with the install.
* The driver’s `input_close` does not stop effects; the userspace monitor
  watchdog compensates by setting gain 0 when the last game closes.  A
  one-line kernel fix would be cleaner but is not required for the verified
  setup.
* Pure-uinput FF was not implemented; the existing `hid-t150` driver is used
  for the standard evdev/FF interface.
