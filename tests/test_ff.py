"""Unit tests for evdev FF effect construction (no hardware required)."""

from __future__ import annotations

import unittest

from evdev import ecodes

from tmxdrv.fftest import (
    DIRECTION_FORWARD,
    _angle_to_direction,
    condition_effect,
    constant_effect,
    ff_name,
    periodic_effect,
)


class EffectTests(unittest.TestCase):
    def test_constant_fields(self) -> None:
        effect = constant_effect(0x2000, 750)
        self.assertEqual(effect.type, ecodes.FF_CONSTANT)
        self.assertEqual(effect.id, -1)
        self.assertEqual(effect.direction, DIRECTION_FORWARD)
        self.assertEqual(effect.ff_replay.length, 750)
        self.assertEqual(effect.u.ff_constant_effect.level, 0x2000)

    def test_periodic_fields(self) -> None:
        effect = periodic_effect(ecodes.FF_SINE, 0x1000, 100, 500)
        self.assertEqual(effect.type, ecodes.FF_PERIODIC)
        periodic = effect.u.ff_periodic_effect
        self.assertEqual(periodic.waveform, ecodes.FF_SINE)
        self.assertEqual(periodic.period, 100)
        self.assertEqual(periodic.magnitude, 0x1000)

    def test_condition_sets_both_axes(self) -> None:
        effect = condition_effect(ecodes.FF_SPRING, 0x1234, 900)
        self.assertEqual(effect.type, ecodes.FF_SPRING)
        for index in (0, 1):
            cond = effect.u.ff_condition_effect[index]
            self.assertEqual(cond.right_coeff, 0x1234)
            self.assertEqual(cond.left_coeff, 0x1234)
            self.assertEqual(cond.right_saturation, 0xFFFF)

    def test_direction_mapping(self) -> None:
        self.assertEqual(_angle_to_direction(0), 0)
        self.assertEqual(_angle_to_direction(90), 0x4000)
        self.assertEqual(_angle_to_direction(180), 0x8000)
        self.assertEqual(_angle_to_direction(270), 0xC000)
        self.assertEqual(_angle_to_direction(360), 0)

    def test_ff_name(self) -> None:
        self.assertEqual(ff_name(ecodes.FF_CONSTANT), "FF_CONSTANT")
        self.assertTrue(ff_name(0x7FFF).startswith("0x"))


if __name__ == "__main__":
    unittest.main()
