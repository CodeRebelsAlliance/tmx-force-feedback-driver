"""Qt worker threads and sysfs/evdev helpers for TMX Control."""

from __future__ import annotations

import os
import select
import time

import evdev
from PySide6.QtCore import QThread, Signal

from tmxdrv import PID_FULL
from tmxdrv.init import (
    clear_steering_deadzone,
    event_device_openers,
    find_input_node,
    full_hid_dirs,
    set_ff_gain,
)
from tmxdrv.status import get_status
from tmxdrv.updater import UpdateInfo, check_for_update, install_update


def _name(mapping: dict, code: int) -> str:
    value = mapping.get(code)
    if isinstance(value, tuple):
        value = value[0]
    return str(value) if value else f"0x{code:04x}"


def hid_dir() -> str:
    dirs = full_hid_dirs()
    if not dirs:
        raise RuntimeError("wheel is not in full PC mode")
    return dirs[0]


def write_hid_attr(name: str, value: str) -> None:
    path = os.path.join(hid_dir(), name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(str(value))


def set_range(degrees: int) -> None:
    write_hid_attr("range", str(max(270, min(900, int(degrees)))))


def set_gain_percent(percent: float) -> None:
    value = int(max(0.0, min(100.0, percent)) * 0xFFFF / 100.0)
    write_hid_attr("gain", str(value))


def set_autocenter_percent(percent: float) -> None:
    value = int(max(0.0, min(100.0, percent)) * 0xFFFF / 100.0)
    write_hid_attr("autocenter", str(value))


def set_enable_autocenter(enabled: bool) -> None:
    write_hid_attr("enable_autocenter", "y" if enabled else "n")


def set_idle_gain_if_no_game() -> None:
    node = find_input_node()
    if not node:
        return
    if event_device_openers(node) == 0:
        set_ff_gain(node, 0)


class WheelMonitor(QThread):
    status_changed = Signal(object)
    input_changed = Signal(object)
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:  # noqa: C901 - small polling loop
        device = None
        node = None
        axes: dict[str, int] = {}
        buttons: set[int] = set()
        hat = [0, 0]
        last_emit = 0.0
        dirty = False
        next_status = 0.0

        def close_device() -> None:
            nonlocal device, node
            if device is not None:
                try:
                    device.close()
                except OSError:
                    pass
                device = None
            node = None

        while not self._stop:
            now = time.monotonic()
            if now >= next_status:
                next_status = now + 0.5
                try:
                    status = get_status()
                    self.status_changed.emit(status)
                    if (
                        status.present
                        and status.usb_pid == PID_FULL
                        and status.input_node
                    ):
                        if status.input_node != node:
                            close_device()
                            try:
                                device = evdev.InputDevice(status.input_node)
                                node = status.input_node
                                axes = {}
                                buttons = set()
                                hat = [0, 0]
                                for code, info in device.capabilities(
                                    absinfo=True
                                ).get(evdev.ecodes.EV_ABS, []):
                                    axes[_name(evdev.ecodes.ABS, code)] = info.value
                                # hid-t150 can report all-zero absinfo before
                                # the first input report; show a neutral wheel
                                # rather than "all pedals fully pressed".
                                if not any(axes.values()):
                                    axes.update(
                                        {
                                            "ABS_X": 32767,
                                            "ABS_Y": 1023,
                                            "ABS_RZ": 1023,
                                            "ABS_THROTTLE": 1023,
                                            "ABS_HAT0X": 0,
                                            "ABS_HAT0Y": 0,
                                        }
                                    )
                                dirty = True
                                self.input_changed.emit(
                                    {
                                        "node": node,
                                        "axes": dict(axes),
                                        "buttons": set(),
                                        "hat": (0, 0),
                                    }
                                )
                            except OSError as exc:
                                self.error.emit(f"live input: {exc}")
                                close_device()
                    else:
                        close_device()
                except Exception as exc:  # keep the GUI alive on transient USB errors
                    self.error.emit(str(exc))

            if device is not None:
                try:
                    ready, _, _ = select.select([device.fd], [], [], 0.2)
                    if ready:
                        for event in device.read():
                            if event.type == evdev.ecodes.EV_ABS:
                                axes[_name(evdev.ecodes.ABS, event.code)] = event.value
                                if event.code == evdev.ecodes.ABS_HAT0X:
                                    hat[0] = event.value
                                elif event.code == evdev.ecodes.ABS_HAT0Y:
                                    hat[1] = event.value
                                dirty = True
                            elif event.type == evdev.ecodes.EV_KEY and event.value:
                                buttons.add(event.code)
                                dirty = True
                            elif event.type == evdev.ecodes.EV_KEY:
                                buttons.discard(event.code)
                                dirty = True
                            elif event.type == evdev.ecodes.EV_SYN and event.code == evdev.ecodes.SYN_REPORT:
                                now = time.monotonic()
                                if dirty and now - last_emit >= 0.04:
                                    last_emit = now
                                    dirty = False
                                    self.input_changed.emit(
                                        {
                                            "node": node,
                                            "axes": dict(axes),
                                            "buttons": set(buttons),
                                            "hat": tuple(hat),
                                        }
                                    )
                except (OSError, BlockingIOError):
                    close_device()
            else:
                time.sleep(0.1)

        close_device()


class InitWorker(QThread):
    finished_ok = Signal(object)
    failed = Signal(str)

    def run(self) -> None:
        try:
            from tmxdrv.init import initialize

            self.finished_ok.emit(initialize())
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateCheckWorker(QThread):
    found = Signal(object)
    up_to_date = Signal()
    failed = Signal(str)

    def __init__(self, current_version: str, parent=None) -> None:
        super().__init__(parent)
        self.current_version = current_version

    def run(self) -> None:
        try:
            info = check_for_update(self.current_version)
            if isinstance(info, UpdateInfo):
                self.found.emit(info)
            else:
                self.up_to_date.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class InstallUpdateWorker(QThread):
    installed = Signal(str)
    failed = Signal(str)

    def __init__(self, info: UpdateInfo, mode: str, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.mode = mode

    def run(self) -> None:
        try:
            output = install_update(self.info, mode=self.mode)
            self.installed.emit(output)
        except Exception as exc:
            self.failed.emit(str(exc))
