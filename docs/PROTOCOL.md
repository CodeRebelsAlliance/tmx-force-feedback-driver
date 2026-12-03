# Thrustmaster TMX protocol notes

These notes are the result of inspecting the installed DKMS sources
(`/usr/src/hid-tmff2-*`, `/usr/src/t150-1.0`), the upstream projects, and
read-only USB experiments on the wheel.

## USB personalities

| Product ID | Product string | Meaning |
|---|---|---|
| `044f:b67e` | `Thrustmaster TMX GIP Racing Wheel` | Xbox/GIP mode; generic X-Box pad |
| `044f:b65d` | `Thrustmaster FFB Wheel` | generic/uninitialized HID mode |
| `044f:b67f` | `Thrustmaster TMX Racing Wheel` | full PC mode; correct HID descriptor |

On this machine a cold attach briefly showed `b67e`, then `b65d`; the wheel
did not switch to `b67f` on its own.  `b65d` had no input node and an empty
report descriptor.  `b67f` exposes the real wheel: 16-bit steering, three
10-bit pedals, buttons, D-pad, and force feedback.

## Mode switch

The switch is a vendor control request on interface 0:

```
bmRequestType  bRequest  wValue  wIndex  wLength  data
0x41           0x53 (83) 0x0001  0        0        none   # GIP -> generic
0x41           0x53 (83) 0x0007  0        0        none   # generic -> full PC
```

The wheel resets its USB connection while processing the request, so
`LIBUSB_ERROR_PIPE`, `ENODEV` or `EIO` are expected and are not failures.  The
host must re-enumerate and wait for `b67f`.

This matches:

* `her001/tmdrv`, `tmdrv_devices/thrustmaster_tmx.py`
  (`idProduct = [0xb67e, 0xb65d, 0xb67f]`, values 1 then 7)
* the TMX table in the linked `hid-tminit` initializer
  (`TMX ... switch value 0x0704`, with the note that the TMX needs two
  control packets)
* `scarburato/t150_driver`, which binds the resulting `b67f` device

The in-tree `hid-thrustmaster` driver deliberately does not support the TMX
(the entry is commented out because it needs two packets), and
`hid-tmff2` does not list the TMX either.  `hid-t150` is the driver that
implements TMX input and force feedback.

## Firmware version

Vendor request 86 (`0xc1`, `bRequest=86`, 8 bytes) returns four bytes.  On this
wheel the response was `56 14 00 00`, i.e. firmware **v20**.  The `hid-t150`
driver reports the same value through
`/sys/bus/hid/devices/0003:044F:B67F.*/firmware_version`.

Request 73 (`0xc1`, 16 bytes), used by `hid-tminit` to identify the model,
returned `LIBUSB_ERROR_PIPE` in generic mode on this unit.  The kernel driver
logs the same `-EPIPE`, so model detection is not required for the TMX path.

## Full-mode interface

After the switch, `hid-t150` binds and creates one evdev joystick:

* `ABS_X` steering, 0..65535, fuzz 255, flat 4095
* `ABS_Y`, `ABS_RZ`, `ABS_THROTTLE` pedals, 0..1023
* `ABS_HAT0X/Y` D-pad
* 13 buttons (`BTN_TRIGGER` .. `BTN_BASE6` range)
* FF: `FF_RUMBLE`, `FF_PERIODIC`, `FF_CONSTANT`, `FF_SPRING`,
  `FF_DAMPER`, `FF_SINE`, `FF_SAW_UP`, `FF_SAW_DOWN`, `FF_GAIN`

The driver exposes writable sysfs attributes on the HID device:

* `range` (270..900 degrees for the TMX)
* `gain` (0..65535)
* `autocenter` (0..65535)
* `enable_autocenter` (`y`/`n`)
* `firmware_version` (read-only)

## Force feedback wire format (from hid-t150)

The wheel uses the USB interrupt OUT endpoint, not a HID PID report.  The
driver fragments each effect into three packets:

1. `ff_first` (`f0` = 0x02 constant/periodic or 0x05 condition)
2. `ff_update` (constant 0x03, periodic 0x04, condition 0x05)
3. `ff_commit` (0x4000 constant, 0x4022 sine, 0x4023 saw-up,
   0x4024 saw-down, 0x4040 spring, 0x4041 damper)

Playback/stop is `[0x41, effect_id, mode, times]`; gain is `[0x43, u8]`; range
and autocenter use a `0x40` settings packet.  This is why a userspace
implementation would have to speak the raw interrupt protocol, not the
standard HID PID reports.  The repository uses the existing `hid-t150` driver
for this part and a userspace libusb initializer for the missing mode switch.

## Userspace safety fixes

Two issues are handled outside the kernel driver:

1. **Steering deadzone.** `hid-t150` advertises `ABS_X` with `flat=4095`
   and `fuzz=255`.  Games such as ETS2 honour `flat` as a centre deadzone
   even when their own deadzone is zero.  The initializer clears both fields
   with `EVIOCSABS`; the monitor re-applies this after every hotplug.
2. **Residual force on game exit.**  `hid-t150`'s `input_close` sends input
   mode codes but no global effect stop, so a game that exits mid-effect can
   leave the motor pulling.  The monitor scans for processes holding the
   evdev node and writes `FF_GAIN=0` when none remain; it restores the active
   gain when a game opens the wheel.

ETS2 1.42+ uses a single real-time `FF_CONSTANT` effect.  Its steering force
is carried on directions 0x4000/0xC000 (the directions `hid-t150` already
projects correctly); the rotating 0x0000/0x8000 components are vibration.
A userspace direction shim was tried and rejected: rotating all directions
by −90° turned the steering resistance into pure vibration.

## References

* <https://github.com/her001/tmdrv>
* <https://github.com/scarburato/t150_driver>
* <https://github.com/Kimplul/hid-tmff2/tree/master/deps/hid-tminit>
* <https://github.com/Kimplul/hid-tmff2/issues/3>
* <https://github.com/JacKeTUs/linux-steering-wheels>
