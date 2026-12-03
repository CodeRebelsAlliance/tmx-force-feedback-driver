"""Mode initialization and input-device discovery for the TMX."""

from __future__ import annotations

import glob
import logging
import os
import time
from dataclasses import dataclass, field

import usb1

from . import PID_FULL, PID_GENERIC, PID_GIP, VENDOR_ID
from .usb import (
    DeviceNotFound,
    InitializationError,
    TmxError,
    WheelDevice,
    find_wheels,
    permission_hint,
    read_firmware,
    send_mode_switch,
    wait_for_pid,
)

log = logging.getLogger(__name__)

FULL_HID_GLOB = f"/sys/bus/hid/devices/0003:{VENDOR_ID:04X}:{PID_FULL:04X}.*"
BY_ID_LINK = "/dev/input/by-id/usb-Thrustmaster_Thrustmaster_TMX_Racing_Wheel-event-joystick"


@dataclass
class InitResult:
    """Outcome of an initialization attempt."""

    changed: bool
    device: WheelDevice
    input_node: str | None = None
    driver: str | None = None
    firmware: int | None = None
    notes: list[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [
            f"{'initialized' if self.changed else 'already initialized'}: "
            f"{self.device.product or 'TMX'} "
            f"({VENDOR_ID:04x}:{self.device.pid:04x}, {self.device.mode})"
        ]
        if self.firmware is not None:
            parts.append(f"firmware v{self.firmware}")
        if self.driver:
            parts.append(f"driver {self.driver}")
        if self.input_node:
            parts.append(f"input {self.input_node}")
        return ", ".join(parts)


def full_hid_dirs() -> list[str]:
    """Return sysfs HID directories for a wheel in full PC mode."""

    return sorted(glob.glob(FULL_HID_GLOB))


def _read_text(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return None


def hid_driver(hid_dir: str) -> str | None:
    link = os.path.join(hid_dir, "driver")
    try:
        return os.path.basename(os.readlink(link))
    except OSError:
        return None


def hid_attribute(hid_dir: str, name: str) -> str | None:
    return _read_text(os.path.join(hid_dir, name))


def find_input_node() -> str | None:
    """Find the evdev node created for the full-mode wheel."""

    # The by-id link is stable and is what games/Steam expect.  Prefer it.
    if os.path.exists(BY_ID_LINK):
        try:
            return os.path.realpath(BY_ID_LINK)
        except OSError:
            pass

    for hid_dir in full_hid_dirs():
        for event in sorted(glob.glob(os.path.join(hid_dir, "input", "input*", "event*"))):
            name = os.path.basename(event)
            node = os.path.join("/dev/input", name)
            if os.path.exists(node):
                return node

    # Fallback: inspect evdev names.  This is only used when sysfs globbing
    # failed (for example because the HID device ID has a different suffix).
    try:
        import evdev

        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            try:
                if "TMX Racing Wheel" in dev.name or (
                    dev.info.vendor == VENDOR_ID and dev.info.product == PID_FULL
                ):
                    return path
            finally:
                dev.close()
    except Exception:
        pass
    return None


def wait_for_input_node(timeout: float = 5.0, interval: float = 0.1) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        node = find_input_node()
        if node:
            return node
        time.sleep(interval)
    return None


def _is_gui_process(pid: int) -> bool:
    """True for the TMX Control GUI (its live view must not count as a game).

    The GUI launcher sets ``TMX_GUI=1``; for source runs we also recognise the
    module/command name.  The GUI can therefore keep the event node open for
    live telemetry without defeating the residual-force watchdog.
    """

    try:
        with open(f"/proc/{pid}/environ", "rb") as handle:
            if b"TMX_GUI=1\x00" in handle.read():
                return True
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            command = handle.read()
        return b"tmxgui" in command or b"tmx-gui" in command
    except OSError:
        return False


def event_device_openers(node: str, exclude_pid: int | None = None) -> int:
    """Count processes that have *node* open.

    Used as a safety watchdog: when the last game closes the evdev device,
    hid-t150 can leave a constant effect running (its input_close does not
    send a global stop).  We can stop the motor from userspace by setting
    FF_GAIN to zero, then restore the gain when a process opens it again.
    """

    try:
        target = os.path.realpath(node)
    except OSError:
        return 0
    if exclude_pid is None:
        exclude_pid = os.getpid()
    count = 0
    try:
        pids = os.listdir("/proc")
    except OSError:
        return 0
    for pid_s in pids:
        if not pid_s.isdigit() or int(pid_s) == exclude_pid:
            continue
        pid = int(pid_s)
        if _is_gui_process(pid):
            continue
        fd_dir = f"/proc/{pid_s}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(os.path.join(fd_dir, fd)) == target:
                    count += 1
                    break
            except OSError:
                continue
    return count


def read_driver_gain() -> int | None:
    """Read the hid-t150 gain sysfs value, if the wheel is in full mode."""

    dirs = full_hid_dirs()
    if not dirs:
        return None
    value = hid_attribute(dirs[0], "gain")
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def set_ff_gain(node: str, gain: int) -> bool:
    """Write an FF_GAIN event to *node*; return True on success."""

    gain = max(0, min(0xFFFF, gain))
    try:
        import evdev
    except ImportError:
        log.warning("python-evdev is unavailable; cannot set FF gain")
        return False
    try:
        dev = evdev.InputDevice(node)
    except OSError as exc:
        log.debug("cannot open %s to set gain: %s", node, exc)
        return False
    try:
        dev.write_event(
            evdev.InputEvent(0, 0, evdev.ecodes.EV_FF, evdev.ecodes.FF_GAIN, gain)
        )
        dev.syn()
        return True
    except OSError as exc:
        log.debug("could not set FF gain on %s: %s", node, exc)
        return False
    finally:
        dev.close()


def clear_steering_deadzone(node: str) -> dict[str, tuple[int, int]] | None:
    """Clear the artificial evdev ``flat``/``fuzz`` on the steering axis.

    hid-t150 advertises ``flat=4095`` (about 6.25% of the 900 degree range)
    for ABS_X.  ETS2 honours that as a large centre deadzone even when the
    in-game deadzone is zero.  ``flat`` is advisory metadata, so clearing it
    from userspace is safe and survives until the input device is recreated;
    the monitor re-applies it after every hotplug.

    Returns the new (flat, fuzz) values, or None if the node could not be
    opened or the ioctl is unsupported.
    """

    try:
        import evdev
    except ImportError:
        log.warning("python-evdev is unavailable; cannot clear steering deadzone")
        return None

    try:
        dev = evdev.InputDevice(node)
    except OSError as exc:
        log.warning("cannot open %s to clear deadzone: %s", node, exc)
        return None

    try:
        code = evdev.ecodes.ABS_X
        old = dev.absinfo(code)
        if old.flat or old.fuzz:
            dev.set_absinfo(code, flat=0, fuzz=0)
            log.info(
                "cleared ABS_X deadzone on %s (flat %d -> 0, fuzz %d -> 0)",
                node,
                old.flat,
                old.fuzz,
            )
        new = dev.absinfo(code)
        return {"ABS_X": (new.flat, new.fuzz)}
    except OSError as exc:
        log.warning("could not clear ABS_X deadzone on %s: %s", node, exc)
        return None
    finally:
        dev.close()


def _result_for(device: WheelDevice, changed: bool, notes: list[str] | None = None) -> InitResult:
    result = InitResult(changed=changed, device=device, notes=list(notes or []))
    if device.pid == PID_FULL:
        hid_dirs = full_hid_dirs()
        if hid_dirs:
            result.driver = hid_driver(hid_dirs[0])
            fw = hid_attribute(hid_dirs[0], "firmware_version")
            if fw is not None:
                try:
                    result.firmware = int(fw)
                except ValueError:
                    pass
        result.input_node = wait_for_input_node()
        if result.driver is None:
            result.notes.append("full-mode HID device has no driver bound")
        elif result.driver != "hid-t150":
            result.notes.append(
                f"driver is {result.driver}, not hid-t150; force feedback may be unavailable"
            )
        if result.input_node is None:
            result.notes.append("no evdev node appeared")
        else:
            deadzone = clear_steering_deadzone(result.input_node)
            if deadzone is None:
                result.notes.append(
                    "could not clear the ABS_X flat/fuzz deadzone; "
                    "the game may show a large centre deadzone"
                )
    else:
        # In pre-init mode the firmware request still works; the model request
        # currently returns EPIPE on this hardware, so it is not used.
        for dev in _usb_devices_in_mode(device):
            result.firmware = read_firmware(dev)
            break
    return result


def _usb_devices_in_mode(device: WheelDevice):
    """Yield the live libusb1 device matching a snapshot."""

    with usb1.USBContext() as ctx:
        for dev in ctx.getDeviceList(skip_on_error=True):
            try:
                if (
                    dev.getVendorID() == VENDOR_ID
                    and dev.getProductID() == device.pid
                    and dev.getBusNumber() == device.bus
                    and dev.getDeviceAddress() == device.address
                ):
                    yield dev
            except usb1.USBError:
                continue


def _scan(ctx: usb1.USBContext) -> WheelDevice | None:
    wheels = find_wheels(ctx)
    if not wheels:
        return None
    # Prefer the most advanced mode if several snapshots are visible during a
    # re-enumeration.
    order = {PID_FULL: 0, PID_GENERIC: 1, PID_GIP: 2}
    wheels.sort(key=lambda w: order.get(w.pid, 99))
    return wheels[0]


def _wait_for_any_full_or_generic(
    ctx: usb1.USBContext, timeout: float
) -> WheelDevice | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        full = find_wheels(ctx, (PID_FULL,))
        if full:
            return full[0]
        generic = find_wheels(ctx, (PID_GENERIC,))
        if generic:
            return generic[0]
        time.sleep(0.1)
    return None


def initialize(
    *,
    timeout: float = 12.0,
    retries: int = 2,
    ctx: usb1.USBContext | None = None,
) -> InitResult:
    """Bring the wheel from GIP/generic mode into full PC mode.

    The sequence is the one documented by tmdrv and the t150 driver:

    * GIP (b67e)  -- request 83, wValue 1 --> generic (b65d)
    * generic (b65d) -- request 83, wValue 7 --> full PC (b67f)

    A wheel already in b67f is left alone.  The function is idempotent and
    safe to call from a monitor loop.
    """

    own_ctx = ctx is None
    if own_ctx:
        ctx = usb1.USBContext()
    assert ctx is not None
    try:
        device = _scan(ctx)
        if device is None:
            raise DeviceNotFound("no Thrustmaster TMX (044f:b65d/b67e/b67f) found")
        if device.pid == PID_FULL:
            log.info("wheel is already in full PC mode")
            return _result_for(device, changed=False)

        original = device
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            device = _scan(ctx)
            if device is None:
                raise DeviceNotFound("wheel disappeared before initialization")
            if device.pid == PID_FULL:
                return _result_for(device, changed=True)

            if device.pid == PID_GIP:
                log.info(
                    "attempt %d: GIP mode detected, sending mode request 0x0001",
                    attempt,
                )
                try:
                    _send_to_mode(ctx, PID_GIP, 0x0001)
                except usb1.USBErrorAccess as exc:
                    raise TmxError(permission_hint(exc)) from exc
                except TmxError as exc:
                    last_error = exc
                    log.warning("GIP switch failed: %s", exc)
                    time.sleep(0.5)
                    continue

                nxt = _wait_for_any_full_or_generic(ctx, timeout=5.0)
                if nxt is None:
                    last_error = InitializationError(
                        "wheel left GIP mode but did not enumerate as b65d or b67f"
                    )
                    log.warning("%s", last_error)
                    time.sleep(0.5)
                    continue
                device = nxt
                if device.pid == PID_FULL:
                    log.info("wheel switched directly to full PC mode")
                    return _result_for(device, changed=True)

            if device.pid == PID_GENERIC:
                log.info(
                    "attempt %d: generic HID mode detected, sending mode request 0x0007",
                    attempt,
                )
                try:
                    _send_to_mode(ctx, PID_GENERIC, 0x0007)
                except usb1.USBErrorAccess as exc:
                    raise TmxError(permission_hint(exc)) from exc
                except TmxError as exc:
                    last_error = exc
                    log.warning("generic-mode switch failed: %s", exc)
                    time.sleep(0.5)
                    continue

                full = wait_for_pid(ctx, PID_FULL, timeout=timeout)
                if full is not None:
                    log.info("wheel reached full PC mode: %s", full)
                    return _result_for(full, changed=True)

                last_error = InitializationError(
                    "sent mode request 0x0007 but b67f did not appear"
                )
                log.warning("%s", last_error)
                time.sleep(0.5)

        # One last look: a slow re-enumeration may have completed just after
        # the timeout.
        full = find_wheels(ctx, (PID_FULL,))
        if full:
            return _result_for(full[0], changed=True)

        current = _scan(ctx)
        state = f" (current mode: {current.mode})" if current else " (device absent)"
        raise InitializationError(
            f"could not initialize TMX after {retries} attempt(s){state}: {last_error}"
        )
    finally:
        if own_ctx:
            ctx.close()


def _send_to_mode(ctx: usb1.USBContext, pid: int, value: int) -> None:
    """Open the wheel in *pid* mode and send the mode-switch request."""

    for dev in ctx.getDeviceList(skip_on_error=True):
        try:
            if dev.getVendorID() != VENDOR_ID or dev.getProductID() != pid:
                continue
        except usb1.USBError:
            continue
        try:
            send_mode_switch(dev, value)
        except usb1.USBErrorAccess:
            raise
        except (usb1.USBErrorNoDevice, usb1.USBErrorPipe, usb1.USBErrorIO) as exc:
            # The device reset while processing the request; the caller waits
            # for the new personality to appear.
            log.debug("mode switch raised expected USB error: %s", exc)
        except usb1.USBError as exc:
            raise TmxError(f"USB error during mode switch: {exc}") from exc
        return
    raise DeviceNotFound(f"TMX mode {pid:04x} disappeared before the request")


def monitor(
    *,
    interval: float = 0.5,
    once: bool = False,
    active_gain: int = 0xBFFE,
    idle_gain: int = 0,
    ctx: usb1.USBContext | None = None,
) -> None:
    """Watch for the wheel and initialize it whenever it needs it.

    This is the long-running mode used by the systemd user service.  It uses a
    plain poll rather than udev so it also works without root.

    It also acts as a force-feedback safety watchdog.  hid-t150's input_close
    does not send a global stop, so a game that exits while an effect is
    active can leave the wheel pulling.  When no process has the evdev node
    open we set FF_GAIN to ``idle_gain`` (0 by default); when a game opens it
    we restore ``active_gain``.  The scan excludes this process.
    """

    own_ctx = ctx is None
    if own_ctx:
        ctx = usb1.USBContext()
    assert ctx is not None
    last_state: tuple[int, int, int] | None = None
    next_attempt = 0.0
    watch_node: str | None = None
    last_openers: int | None = None
    deadzone_node: str | None = None
    saved_gain = active_gain
    try:
        while True:
            wheels = find_wheels(ctx)
            state = tuple(sorted((w.pid, w.bus, w.address) for w in wheels))
            if state != last_state:
                if not wheels:
                    log.info("wheel not present")
                else:
                    for w in wheels:
                        log.info("wheel present: %s", w)
                last_state = state

            if (
                wheels
                and not any(w.pid == PID_FULL for w in wheels)
                and time.monotonic() >= next_attempt
            ):
                try:
                    result = initialize(ctx=ctx)
                    log.info("%s", result.summary())
                    for note in result.notes:
                        log.warning("%s", note)
                    last_state = None
                except TmxError as exc:
                    log.error("initialization failed: %s", exc)
                    # Avoid hammering a device that is present but cannot be
                    # switched (permissions, hub problem, firmware state...).
                    next_attempt = time.monotonic() + 5.0

            full = next((w for w in wheels if w.pid == PID_FULL), None)
            if full is None:
                watch_node = None
                last_openers = None
                deadzone_node = None
            else:
                node = find_input_node()
                if node is None:
                    watch_node = None
                    last_openers = None
                    deadzone_node = None
                else:
                    # The input node can appear a fraction of a second before
                    # udev has applied its uaccess ACL.  Retry until the
                    # advisory flat/fuzz values are cleared, rather than
                    # giving up after the first EACCES.
                    if node != deadzone_node:
                        if clear_steering_deadzone(node) is not None:
                            deadzone_node = node

                    openers = event_device_openers(node)
                    current_gain = read_driver_gain()
                    if current_gain is not None and current_gain > 0:
                        saved_gain = current_gain

                    new_node = node != watch_node
                    transition = new_node or (
                        last_openers is not None and openers != last_openers
                    )
                    if transition:
                        if openers > 0:
                            # A game opened the wheel.  Preserve the user's
                            # configured gain if it is currently non-zero;
                            # otherwise restore the last active value.
                            desired = (
                                current_gain
                                if current_gain is not None and current_gain > 0
                                else saved_gain
                            )
                        else:
                            desired = idle_gain
                        if set_ff_gain(node, desired):
                            log.info(
                                "FF gain %d (%s; %d game opener(s))",
                                desired,
                                "active" if openers else "idle",
                                openers,
                            )
                            watch_node = node
                            last_openers = openers

            if once:
                return
            time.sleep(interval)
    except KeyboardInterrupt:
        log.info("monitor stopped")
    finally:
        if own_ctx:
            ctx.close()
