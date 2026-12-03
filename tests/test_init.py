"""Unit tests for the TMX mode-switch state machine.

These tests do not touch hardware; they use a fake libusb context so the
protocol ordering and timeout behaviour can be checked deterministically.
"""

from __future__ import annotations

import unittest
from unittest import mock

import usb1

from tmxdrv import PID_FULL, PID_GENERIC, PID_GIP, VENDOR_ID
from tmxdrv.init import InitializationError, initialize


class FakeHandle:
    def __init__(self, ctx: "FakeContext") -> None:
        self.ctx = ctx

    def setAutoDetachKernelDriver(self, enable: bool) -> None:
        pass

    def claimInterface(self, interface: int) -> None:
        pass

    def releaseInterface(self, interface: int) -> None:
        pass

    def close(self) -> None:
        pass

    def controlWrite(self, request_type, request, value, index, data, timeout=0):
        self.ctx.writes.append((request_type, request, value, index, bytes(data)))
        if self.ctx.fail_with is not None:
            raise self.ctx.fail_with
        # Simulate the wheel's reset/re-enumeration.
        if value == 0x0001 and self.ctx.pid == PID_GIP:
            self.ctx.pid = PID_GENERIC
        elif value == 0x0007 and self.ctx.pid == PID_GENERIC:
            self.ctx.pid = PID_FULL
        raise usb1.USBErrorPipe()

    def controlRead(self, request_type, request, value, index, length, timeout=0):
        return b"\x56\x14\x00\x00"


class FakeDevice:
    def __init__(self, ctx: "FakeContext") -> None:
        self.ctx = ctx

    def getVendorID(self) -> int:
        return VENDOR_ID

    def getProductID(self) -> int:
        return self.ctx.pid

    def getBusNumber(self) -> int:
        return 1

    def getDeviceAddress(self) -> int:
        return 35

    def getProduct(self) -> str:
        return "Fake TMX"

    def getPortNumberList(self):
        return [6, 4]

    def open(self) -> FakeHandle:
        return FakeHandle(self.ctx)


class FakeContext:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.writes: list[tuple] = []
        self.fail_with: Exception | None = None

    def getDeviceList(self, skip_on_error: bool = False):
        return [FakeDevice(self)]

    def close(self) -> None:
        pass


class InitTests(unittest.TestCase):
    def _patches(self):
        return (
            mock.patch("tmxdrv.init.full_hid_dirs", return_value=[]),
            mock.patch("tmxdrv.init.wait_for_input_node", return_value=None),
        )

    def test_already_full_is_noop(self) -> None:
        ctx = FakeContext(PID_FULL)
        p1, p2 = self._patches()
        with p1, p2:
            result = initialize(ctx=ctx, timeout=0.2, retries=1)
        self.assertFalse(result.changed)
        self.assertEqual(result.device.pid, PID_FULL)
        self.assertEqual(ctx.writes, [])

    def test_generic_to_full(self) -> None:
        ctx = FakeContext(PID_GENERIC)
        p1, p2 = self._patches()
        with p1, p2:
            result = initialize(ctx=ctx, timeout=0.5, retries=1)
        self.assertTrue(result.changed)
        self.assertEqual(result.device.pid, PID_FULL)
        self.assertEqual([w[2] for w in ctx.writes], [0x0007])

    def test_gip_to_generic_to_full(self) -> None:
        ctx = FakeContext(PID_GIP)
        p1, p2 = self._patches()
        with p1, p2:
            result = initialize(ctx=ctx, timeout=0.5, retries=1)
        self.assertTrue(result.changed)
        self.assertEqual(result.device.pid, PID_FULL)
        self.assertEqual([w[2] for w in ctx.writes], [0x0001, 0x0007])

    def test_timeout_raises(self) -> None:
        ctx = FakeContext(PID_GENERIC)
        # Make the mode switch a no-op so the wait times out.

        def noop(self, *args, **kwargs):
            raise usb1.USBErrorPipe()

        p1, p2 = self._patches()
        with p1, p2, mock.patch.object(FakeHandle, "controlWrite", noop):
            with self.assertRaises(InitializationError):
                initialize(ctx=ctx, timeout=0.1, retries=1)

    def test_access_error_is_reported(self) -> None:
        ctx = FakeContext(PID_GENERIC)
        ctx.fail_with = usb1.USBErrorAccess()
        p1, p2 = self._patches()
        with p1, p2:
            with self.assertRaises(Exception) as caught:
                initialize(ctx=ctx, timeout=0.2, retries=1)
        self.assertIn("access denied", str(caught.exception).lower())


if __name__ == "__main__":
    unittest.main()
