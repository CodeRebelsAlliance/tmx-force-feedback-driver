"""Small, explicit evdev force-feedback exerciser for the TMX.

The tool uploads one effect at a time and, only when ``--play`` is given,
starts it for a short duration.  Every path (including Ctrl-C) stops and
erases the effect, so the wheel cannot be left with a stuck motor command.
"""

from __future__ import annotations

import argparse
import logging
import math
import signal
import sys
import time
from dataclasses import dataclass

import evdev
from evdev import ecodes, ff

log = logging.getLogger(__name__)

# Linux FF direction is a 16-bit angle: 0 = right, 0x4000 = down/forward.
DIRECTION_FORWARD = 0x4000


@dataclass
class Uploaded:
    name: str
    effect_id: int


def _base_effect(effect_type: int, length_ms: int, direction: int = 0) -> ff.Effect:
    effect = ff.Effect()
    effect.type = effect_type
    effect.id = -1
    effect.direction = direction
    effect.ff_trigger.button = 0
    effect.ff_trigger.interval = 0
    effect.ff_replay.length = length_ms
    effect.ff_replay.delay = 0
    return effect


def constant_effect(level: int, length_ms: int, direction: int = DIRECTION_FORWARD) -> ff.Effect:
    effect = _base_effect(ecodes.FF_CONSTANT, length_ms, direction)
    effect.u.ff_constant_effect.level = level
    return effect


def periodic_effect(
    waveform: int, magnitude: int, period_ms: int, length_ms: int
) -> ff.Effect:
    effect = _base_effect(ecodes.FF_PERIODIC, length_ms)
    periodic = effect.u.ff_periodic_effect
    periodic.waveform = waveform
    periodic.period = period_ms
    periodic.magnitude = magnitude
    periodic.offset = 0
    periodic.phase = 0
    return effect


def condition_effect(effect_type: int, coeff: int, length_ms: int) -> ff.Effect:
    effect = _base_effect(effect_type, length_ms)
    # The t150 driver currently consumes condition[0] for both axes.
    for index in (0, 1):
        cond = effect.u.ff_condition_effect[index]
        cond.right_saturation = 0xFFFF
        cond.left_saturation = 0xFFFF
        cond.right_coeff = coeff
        cond.left_coeff = coeff
        cond.deadband = 0
        cond.center = 0
    return effect


def ff_name(code: int) -> str:
    name = ecodes.FF.get(code) if hasattr(ecodes, "FF") else None
    if isinstance(name, tuple):
        name = name[0]
    return str(name) if name else f"0x{code:04x}"


def play(dev: evdev.InputDevice, effect_id: int, value: int) -> None:
    dev.write_event(evdev.InputEvent(0, 0, ecodes.EV_FF, effect_id, value))
    dev.syn()


def set_gain(dev: evdev.InputDevice, gain: int) -> None:
    gain = max(0, min(0xFFFF, gain))
    dev.write_event(evdev.InputEvent(0, 0, ecodes.EV_FF, ecodes.FF_GAIN, gain))
    dev.syn()


def _angle_to_direction(degrees: float) -> int:
    return int(round((degrees % 360.0) / 360.0 * 0x10000)) & 0xFFFF


def build_effects(args: argparse.Namespace) -> list[tuple[str, ff.Effect]]:
    direction = _angle_to_direction(args.direction)
    effects: list[tuple[str, ff.Effect]] = []
    if args.effect in ("constant", "all"):
        effects.append(
            ("constant", constant_effect(args.level, args.duration_ms, direction))
        )
    if args.effect in ("sine", "all"):
        effects.append(
            (
                "sine",
                periodic_effect(ecodes.FF_SINE, args.level, args.period_ms, args.duration_ms),
            )
        )
    if args.effect in ("saw-up", "all"):
        effects.append(
            (
                "saw-up",
                periodic_effect(ecodes.FF_SAW_UP, args.level, args.period_ms, args.duration_ms),
            )
        )
    if args.effect in ("saw-down", "all"):
        effects.append(
            (
                "saw-down",
                periodic_effect(ecodes.FF_SAW_DOWN, args.level, args.period_ms, args.duration_ms),
            )
        )
    if args.effect in ("spring", "all"):
        effects.append(("spring", condition_effect(ecodes.FF_SPRING, args.coeff, args.duration_ms)))
    if args.effect in ("damper", "all"):
        effects.append(("damper", condition_effect(ecodes.FF_DAMPER, args.coeff, args.duration_ms)))
    return effects


def run(args: argparse.Namespace) -> int:
    if not args.play and not args.upload_only:
        print("Refusing to do nothing: pass --upload-only or --play", file=sys.stderr)
        return 2
    if args.play and not args.enable_motion:
        print(
            "Refusing to move the motors without --enable-motion. "
            "Start with a low --gain and a short --duration.",
            file=sys.stderr,
        )
        return 2

    dev = evdev.InputDevice(args.device)
    uploaded: list[Uploaded] = []
    interrupted = False
    old_handlers: dict[int, object] = {}

    def _stop(signum, frame):  # noqa: ANN001
        nonlocal interrupted
        interrupted = True
        raise KeyboardInterrupt

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            old_handlers[sig] = signal.signal(sig, _stop)
        except (ValueError, OSError):
            pass

    try:
        caps = dev.capabilities()
        ff_codes = [
            item[0] if isinstance(item, tuple) else item
            for item in caps.get(ecodes.EV_FF, [])
        ]
        print(f"device: {dev.path} {dev.name}")
        print(f"ff capabilities: {', '.join(ff_name(c) for c in ff_codes)}")
        if not ff_codes:
            print("ERROR: device exposes no force-feedback effects", file=sys.stderr)
            return 1

        set_gain(dev, args.gain)
        print(f"gain set to {args.gain}/65535 ({args.gain / 65535 * 100:.1f}%)")

        for name, effect in build_effects(args):
            print(f"\n[{name}] uploading (length={effect.ff_replay.length} ms)")
            effect_id = dev.upload_effect(effect)
            uploaded.append(Uploaded(name, effect_id))
            print(f"[{name}] uploaded as effect id {effect_id}")

            if args.play:
                if args.pause:
                    input(f"[{name}] press Enter to play for {args.duration_ms} ms...")
                print(f"[{name}] PLAY value=1")
                play(dev, effect_id, 1)
                time.sleep(args.duration_ms / 1000.0)
                print(f"[{name}] STOP value=0")
                play(dev, effect_id, 0)
                time.sleep(0.2)

            dev.erase_effect(effect_id)
            uploaded.pop()
            print(f"[{name}] erased")

        if args.play:
            # Return gain to a safe neutral value and leave the wheel stopped.
            set_gain(dev, args.restore_gain)
            print(f"gain restored to {args.restore_gain}/65535")
        return 0
    except KeyboardInterrupt:
        print("\ninterrupted: stopping and erasing effects", file=sys.stderr)
        return 130
    finally:
        # Stop every effect that is still known to be active.  This is the
        # same path a game/driver takes when it closes.
        for item in uploaded:
            try:
                play(dev, item.effect_id, 0)
            except OSError as exc:
                print(f"stop {item.name}: {exc}", file=sys.stderr)
        for item in uploaded:
            try:
                dev.erase_effect(item.effect_id)
            except OSError as exc:
                print(f"erase {item.name}: {exc}", file=sys.stderr)
        try:
            set_gain(dev, args.restore_gain)
        except OSError:
            pass
        dev.close()
        for sig, handler in old_handlers.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
        if interrupted:
            print("cleanup complete", file=sys.stderr)


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-d",
        "--device",
        default="/dev/input/by-id/usb-Thrustmaster_Thrustmaster_TMX_Racing_Wheel-event-joystick",
        help="evdev event node (default: stable by-id link)",
    )
    parser.add_argument(
        "-e",
        "--effect",
        choices=("constant", "sine", "saw-up", "saw-down", "spring", "damper", "all"),
        default="constant",
        help="effect to upload (default: constant)",
    )
    parser.add_argument(
        "--play",
        action="store_true",
        help="actually play the effect (requires --enable-motion)",
    )
    parser.add_argument(
        "--upload-only",
        action="store_true",
        help="upload and erase without moving the motors",
    )
    parser.add_argument(
        "--enable-motion",
        action="store_true",
        help="confirm that the wheel is free to move and motor tests are approved",
    )
    parser.add_argument(
        "--gain",
        type=lambda s: int(s, 0),
        default=0x2000,
        help="test gain 0..65535 (default: 0x2000, about 12.5%%)",
    )
    parser.add_argument(
        "--restore-gain",
        type=lambda s: int(s, 0),
        default=0xBFFE,
        help="gain written on exit (default: 0xBFFE, the hid-t150 default)",
    )
    parser.add_argument(
        "--level",
        type=lambda s: int(s, 0),
        default=0x2000,
        help="constant/periodic magnitude (default: 0x2000)",
    )
    parser.add_argument(
        "--coeff",
        type=lambda s: int(s, 0),
        default=0x2000,
        help="spring/damper coefficient (default: 0x2000)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=1.0,
        help="play duration in seconds (default: 1.0)",
    )
    parser.add_argument(
        "--period",
        type=float,
        default=100.0,
        help="periodic period in ms (default: 100)",
    )
    parser.add_argument(
        "--direction",
        type=float,
        default=90.0,
        help="constant-force direction in degrees (default: 90 = forward)",
    )
    parser.add_argument(
        "--pause",
        action="store_true",
        help="wait for Enter before each effect (useful for feel tests)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    args = parser.parse_args(argv)
    args.duration_ms = max(50, int(args.duration * 1000))
    args.period_ms = max(1, int(args.period))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    return run(args)
