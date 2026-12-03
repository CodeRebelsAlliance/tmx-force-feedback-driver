"""Read-only status reporting for the TMX."""

from __future__ import annotations

import glob
import json
import logging
import os
from dataclasses import asdict, dataclass, field
from typing import Any

import usb1

from . import PID_FULL, PID_GENERIC, PID_GIP, VENDOR_ID
from .init import (
    find_input_node,
    full_hid_dirs,
    hid_attribute,
    hid_driver,
)
from .usb import find_wheels, read_firmware

log = logging.getLogger(__name__)


@dataclass
class Status:
    present: bool
    usb_pid: int | None = None
    mode: str | None = None
    product: str | None = None
    bus: int | None = None
    address: int | None = None
    firmware: int | None = None
    hid_driver: str | None = None
    input_node: str | None = None
    input_name: str | None = None
    axes: dict[str, dict[str, int]] = field(default_factory=dict)
    buttons: list[int] = field(default_factory=list)
    ff_effects: list[str] = field(default_factory=list)
    range: int | None = None
    gain: int | None = None
    autocenter: int | None = None
    enable_autocenter: bool | None = None
    notes: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)


def _read_int(hid_dir: str, name: str) -> int | None:
    value = hid_attribute(hid_dir, name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _ff_names(codes: list[int]) -> list[str]:
    try:
        import evdev

        names = []
        for code in codes:
            name = evdev.ecodes.FF.get(code) if hasattr(evdev.ecodes, "FF") else None
            if isinstance(name, tuple):
                name = name[0]
            names.append(str(name) if name else f"0x{code:04x}")
        return names
    except Exception:
        return [f"0x{code:04x}" for code in codes]


def _axis_names(caps: dict[int, list[Any]]) -> dict[str, dict[str, int]]:
    import evdev

    result: dict[str, dict[str, int]] = {}
    for code, info in caps.get(evdev.ecodes.EV_ABS, []):
        name = evdev.ecodes.ABS.get(code, f"0x{code:04x}")
        result[name] = {
            "value": info.value,
            "min": info.min,
            "max": info.max,
            "fuzz": info.fuzz,
            "flat": info.flat,
        }
    return result


def get_status(ctx: usb1.USBContext | None = None) -> Status:
    own_ctx = ctx is None
    if own_ctx:
        ctx = usb1.USBContext()
    assert ctx is not None
    try:
        wheels = find_wheels(ctx)
        if not wheels:
            return Status(present=False, notes=["wheel is not attached"])

        # Prefer full mode if a transient double-enumeration is visible.
        order = {PID_FULL: 0, PID_GENERIC: 1, PID_GIP: 2}
        wheels.sort(key=lambda w: order.get(w.pid, 99))
        wheel = wheels[0]
        status = Status(
            present=True,
            usb_pid=wheel.pid,
            mode=wheel.mode,
            product=wheel.product,
            bus=wheel.bus,
            address=wheel.address,
        )

        if wheel.pid == PID_FULL:
            hid_dirs = full_hid_dirs()
            if not hid_dirs:
                status.notes.append("b67f is present but no HID device directory was found")
            else:
                hid_dir = hid_dirs[0]
                status.hid_driver = hid_driver(hid_dir)
                status.firmware = _read_int(hid_dir, "firmware_version")
                status.range = _read_int(hid_dir, "range")
                status.gain = _read_int(hid_dir, "gain")
                status.autocenter = _read_int(hid_dir, "autocenter")
                ac = hid_attribute(hid_dir, "enable_autocenter")
                if ac is not None:
                    status.enable_autocenter = ac.lower() in ("y", "1", "yes", "true")
                status.input_node = find_input_node()
                if status.input_node:
                    _fill_evdev(status)
                else:
                    status.notes.append("no evdev node found for full-mode wheel")
                if status.hid_driver != "hid-t150":
                    status.notes.append(
                        "hid-t150 is not bound; force feedback is not available "
                        "(load it with: sudo modprobe hid-t150)"
                    )
        else:
            # Firmware request works before initialization too.
            for dev in ctx.getDeviceList(skip_on_error=True):
                try:
                    if (
                        dev.getVendorID() == VENDOR_ID
                        and dev.getProductID() == wheel.pid
                        and dev.getBusNumber() == wheel.bus
                        and dev.getDeviceAddress() == wheel.address
                    ):
                        status.firmware = read_firmware(dev)
                        break
                except usb1.USBError:
                    continue
            status.notes.append(
                "wheel is not in full PC mode; run 'tmx-init init' to switch it"
            )

        return status
    finally:
        if own_ctx:
            ctx.close()


def _fill_evdev(status: Status) -> None:
    try:
        import evdev

        dev = evdev.InputDevice(status.input_node)
    except Exception as exc:
        status.notes.append(f"could not open evdev node: {exc}")
        return
    try:
        status.input_name = dev.name
        caps = dev.capabilities(absinfo=True)
        status.axes = _axis_names(caps)
        status.buttons = [
            item[0] if isinstance(item, tuple) else item
            for item in caps.get(evdev.ecodes.EV_KEY, [])
        ]
        status.ff_effects = _ff_names(
            [
                item[0] if isinstance(item, tuple) else item
                for item in caps.get(evdev.ecodes.EV_FF, [])
            ]
        )
        if not status.ff_effects:
            status.notes.append("evdev device exposes no force-feedback effects")
    finally:
        dev.close()


def format_status(status: Status) -> str:
    if not status.present:
        return "TMX: not attached"
    lines = [
        f"TMX: {status.product} ({VENDOR_ID:04x}:{status.usb_pid:04x}, {status.mode})",
        f"  USB: bus {status.bus}, address {status.address}",
    ]
    if status.firmware is not None:
        lines.append(f"  firmware: v{status.firmware}")
    if status.hid_driver:
        lines.append(f"  driver: {status.hid_driver}")
    if status.input_node:
        lines.append(f"  input: {status.input_node} ({status.input_name})")
    if status.range is not None:
        lines.append(
            f"  range: {status.range} deg, gain: {status.gain}, "
            f"autocenter: {status.autocenter} "
            f"({'enabled' if status.enable_autocenter else 'disabled'})"
        )
    if status.axes:
        lines.append("  axes:")
        for name, info in status.axes.items():
            lines.append(
                f"    {name}: {info['value']} "
                f"(min {info['min']}, max {info['max']}, "
                f"flat {info['flat']}, fuzz {info['fuzz']})"
            )
    if status.buttons:
        lines.append(f"  buttons: {len(status.buttons)}")
    if status.ff_effects:
        lines.append(f"  force feedback: {', '.join(status.ff_effects)}")
    for note in status.notes:
        lines.append(f"  note: {note}")
    return "\n".join(lines)


def doctor() -> tuple[bool, list[str]]:
    """Check the pieces needed for a working wheel and return (ok, lines)."""

    lines: list[str] = []
    ok = True

    status = get_status()
    lines.append(format_status(status))

    if not status.present:
        return False, lines

    if status.usb_pid != PID_FULL:
        ok = False
        lines.append("FAIL: wheel is not in full PC mode")
    if status.usb_pid == PID_FULL and status.hid_driver != "hid-t150":
        ok = False
        lines.append("FAIL: hid-t150 is not bound; no force feedback")
    if status.usb_pid == PID_FULL and not status.input_node:
        ok = False
        lines.append("FAIL: no evdev input node")
    if status.usb_pid == PID_FULL and not status.ff_effects:
        ok = False
        lines.append("FAIL: evdev device exposes no FF effects")
    if status.usb_pid == PID_FULL:
        steering = status.axes.get("ABS_X")
        if steering and (steering.get("flat", 0) or steering.get("fuzz", 0)):
            ok = False
            lines.append(
                "FAIL: ABS_X still advertises flat=%d fuzz=%d; "
                "games may apply a large centre deadzone"
                % (steering.get("flat", 0), steering.get("fuzz", 0))
            )
        elif steering:
            lines.append("OK: ABS_X flat/fuzz deadzone is cleared")

    # Module and permission diagnostics.
    if os.path.isdir("/sys/module/hid_t150"):
        lines.append("OK: hid_t150 module is loaded")
    else:
        lines.append("WARN: hid_t150 module is not loaded")

    for path in ("/dev/uinput", "/dev/input"):
        if os.path.exists(path):
            lines.append(f"OK: {path} exists")
        else:
            lines.append(f"WARN: {path} is missing")

    # Check access to the wheel's USB node in pre-init mode.
    if status.usb_pid in (PID_GENERIC, PID_GIP):
        try:
            with usb1.USBContext() as ctx:
                for dev in ctx.getDeviceList(skip_on_error=True):
                    if dev.getVendorID() == VENDOR_ID and dev.getProductID() == status.usb_pid:
                        handle = dev.open()
                        handle.close()
                        lines.append("OK: USB device node is writable by this user")
                        break
        except usb1.USBError as exc:
            ok = False
            lines.append(f"FAIL: cannot open USB device: {exc}")

    # Old autoload rule is a common source of a spinning tmdrv process.
    old_rule = "/etc/udev/rules.d/99-tmx-autoload.rules"
    if os.path.exists(old_rule):
        lines.append(
            f"WARN: legacy udev rule present: {old_rule} "
            "(it may start an obsolete tmdrv copy)"
        )

    return ok, lines
