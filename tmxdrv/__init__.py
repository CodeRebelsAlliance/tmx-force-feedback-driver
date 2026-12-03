"""Userspace support for the Thrustmaster TMX racing wheel.

The TMX has three USB personalities:

* ``044f:b67e`` - Xbox/GIP mode (generic X-Box pad)
* ``044f:b65d`` - uninitialized "Thrustmaster FFB Wheel" HID mode
* ``044f:b67f`` - full PC mode ("Thrustmaster TMX Racing Wheel")

Only the last mode has the correct report descriptor, axes, buttons and
force-feedback endpoint.  The switch from the first two modes is performed by
vendor control request 83 (0x53), which is what this package implements.
"""

__version__ = "0.2.2"

VENDOR_ID = 0x044F
PID_GIP = 0xB67E
PID_GENERIC = 0xB65D
PID_FULL = 0xB67F

USB_PIDS = (PID_GIP, PID_GENERIC, PID_FULL)
PID_NAMES = {
    PID_GIP: "GIP/Xbox mode",
    PID_GENERIC: "generic HID mode",
    PID_FULL: "full PC mode",
}
