"""Low-level libusb helpers for the Thrustmaster TMX.

The wheel is accessed through libusb only while it is in one of the two
pre-initialization modes.  In full PC mode the kernel ``hid-t150`` driver owns
the interface; this module deliberately does not touch it then.
"""

from __future__ import annotations

import errno
import logging
import time
from dataclasses import dataclass
from typing import Iterable

import usb1

from . import PID_FULL, PID_GENERIC, PID_GIP, USB_PIDS, VENDOR_ID

log = logging.getLogger(__name__)

# Vendor request used for the mode switch.
REQUEST_MODE_SWITCH = 83
REQUEST_MODEL = 73
REQUEST_FIRMWARE = 86

# bmRequestType: host-to-device, vendor, recipient=interface
BM_REQUEST_TYPE_SWITCH = 0x41
# bmRequestType: device-to-host, vendor, recipient=interface
BM_REQUEST_TYPE_READ = 0xC1


class TmxError(RuntimeError):
    """Base error for TMX operations."""


class DeviceNotFound(TmxError):
    """No TMX in the requested mode was found."""


class InitializationError(TmxError):
    """The wheel did not reach full PC mode."""


@dataclass(frozen=True)
class WheelDevice:
    """A snapshot of a TMX USB device."""

    pid: int
    product: str
    bus: int
    address: int
    port: str | None

    @property
    def mode(self) -> str:
        from . import PID_NAMES

        return PID_NAMES.get(self.pid, hex(self.pid))

    def __str__(self) -> str:
        return (
            f"{VENDOR_ID:04x}:{self.pid:04x} {self.product!r} "
            f"(bus {self.bus}, address {self.address})"
        )


def _usb_device_to_wheel(dev: usb1.USBDevice) -> WheelDevice:
    try:
        port = dev.getPortNumberList()
        port_s = ".".join(str(p) for p in port) if port else None
    except usb1.USBError:
        port_s = None
    return WheelDevice(
        pid=dev.getProductID(),
        product=dev.getProduct() or "",
        bus=dev.getBusNumber(),
        address=dev.getDeviceAddress(),
        port=port_s,
    )


def find_wheels(
    ctx: usb1.USBContext, pids: Iterable[int] = USB_PIDS
) -> list[WheelDevice]:
    """Return all attached TMX devices in the given product-ID modes."""

    wanted = set(pids)
    found: list[WheelDevice] = []
    for dev in ctx.getDeviceList(skip_on_error=True):
        try:
            if dev.getVendorID() != VENDOR_ID:
                continue
            if dev.getProductID() not in wanted:
                continue
            found.append(_usb_device_to_wheel(dev))
        except usb1.USBError:
            # A device can disappear between enumeration and inspection.
            continue
    found.sort(key=lambda d: (d.bus, d.address))
    return found


def open_wheel(
    ctx: usb1.USBContext, pid: int
) -> tuple[usb1.USBDevice, usb1.USBDeviceHandle] | None:
    """Open the first wheel with *pid*.

    Returns ``None`` when the device is not present.  Permission errors are
    propagated so the caller can print a useful diagnostic.
    """

    for dev in ctx.getDeviceList(skip_on_error=True):
        try:
            if dev.getVendorID() == VENDOR_ID and dev.getProductID() == pid:
                return dev, dev.open()
        except usb1.USBErrorNoDevice:
            continue
    return None


def wait_for_pid(
    ctx: usb1.USBContext, pid: int, timeout: float, interval: float = 0.1
) -> WheelDevice | None:
    """Wait until a wheel with *pid* appears, without busy-spinning."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        wheels = find_wheels(ctx, (pid,))
        if wheels:
            return wheels[0]
        time.sleep(interval)
    return None


def _ignore_usb_error(what: str, exc: BaseException) -> None:
    log.debug("%s: %s", what, exc)


def send_mode_switch(
    dev: usb1.USBDevice,
    value: int,
    *,
    timeout_ms: int = 2000,
) -> None:
    """Send the vendor request that changes the wheel's personality.

    The wheel acknowledges the request by resetting its USB connection, so an
    EPIPE/ENODEV/IO error is expected and treated as success.  Access errors
    are not swallowed.
    """

    handle: usb1.USBDeviceHandle | None = None
    claimed = False
    try:
        handle = dev.open()
        try:
            handle.setAutoDetachKernelDriver(True)
        except usb1.USBError as exc:
            _ignore_usb_error("setAutoDetachKernelDriver", exc)
        try:
            handle.claimInterface(0)
            claimed = True
        except usb1.USBError as exc:
            # If usbhid refuses to detach we can still try the control
            # transfer; some kernels allow vendor requests without a claim.
            _ignore_usb_error("claimInterface(0)", exc)
        try:
            handle.controlWrite(
                BM_REQUEST_TYPE_SWITCH,
                REQUEST_MODE_SWITCH,
                value,
                0,
                b"",
                timeout=timeout_ms,
            )
            log.debug("mode-switch request wValue=0x%04x completed", value)
        except (
            usb1.USBErrorPipe,
            usb1.USBErrorNoDevice,
            usb1.USBErrorIO,
        ) as exc:
            # Expected: the wheel disconnects while processing the request.
            log.debug("mode-switch request wValue=0x%04x reset device: %s", value, exc)
    finally:
        if handle is not None:
            if claimed:
                try:
                    handle.releaseInterface(0)
                except usb1.USBError as exc:
                    _ignore_usb_error("releaseInterface(0)", exc)
            try:
                handle.close()
            except usb1.USBError as exc:
                _ignore_usb_error("close", exc)


def read_firmware(dev: usb1.USBDevice, *, timeout_ms: int = 1500) -> int | None:
    """Read the firmware version with vendor request 86.

    The response observed on a TMX is ``56 14 00 00`` for firmware v20; the
    second byte is the version.  This works in both b65d and b67f modes.
    """

    handle: usb1.USBDeviceHandle | None = None
    try:
        handle = dev.open()
        data = handle.controlRead(
            BM_REQUEST_TYPE_READ,
            REQUEST_FIRMWARE,
            0,
            0,
            8,
            timeout=timeout_ms,
        )
        if len(data) >= 2:
            return data[1]
        return None
    except usb1.USBError as exc:
        log.debug("firmware request failed: %s", exc)
        return None
    finally:
        if handle is not None:
            try:
                handle.close()
            except usb1.USBError:
                pass


def read_model(dev: usb1.USBDevice, *, timeout_ms: int = 1500) -> bytes | None:
    """Read the model response with vendor request 73.

    On an uninitialized TMX this request currently returns EPIPE (the kernel
    driver logs the same -EPIPE), so it is diagnostic only.  The protocol is
    documented because other Thrustmaster wheels use it to identify themselves.
    """

    handle: usb1.USBDeviceHandle | None = None
    try:
        handle = dev.open()
        return bytes(
            handle.controlRead(
                BM_REQUEST_TYPE_READ,
                REQUEST_MODEL,
                0,
                0,
                16,
                timeout=timeout_ms,
            )
        )
    except usb1.USBError as exc:
        log.debug("model request failed: %s", exc)
        return None
    finally:
        if handle is not None:
            try:
                handle.close()
            except usb1.USBError:
                pass


def permission_hint(exc: BaseException) -> str:
    """Return an actionable hint for common libusb access errors."""

    if isinstance(exc, usb1.USBErrorAccess):
        return (
            "USB access denied.  A udev rule must grant read/write access to "
            "044f:b65d and 044f:b67e (the repository ships "
            "udev/99-tmx-init.rules)."
        )
    if isinstance(exc, usb1.USBErrorBusy):
        return (
            "USB interface is busy.  The kernel HID driver may be holding it; "
            "the initializer asks libusb to detach usbhid automatically."
        )
    if isinstance(exc, usb1.USBErrorNoDevice):
        return "The wheel disappeared during the operation; re-run the initializer."
    return str(exc)


def errno_name(exc: BaseException) -> str:
    """Best-effort errno name for logs."""

    if isinstance(exc, usb1.USBError) and exc.errno is not None:
        try:
            return errno.errorcode.get(exc.errno, str(exc.errno))
        except Exception:
            pass
    return type(exc).__name__
