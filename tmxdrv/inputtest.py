"""Guided, non-motor input test for the TMX.

Run this while turning the wheel lock-to-lock, pressing each pedal and pressing
each button.  It prints min/max values for every axis and the buttons seen, which
is enough to verify that steering, pedals and buttons are wired correctly.
"""

from __future__ import annotations

import argparse
import json
import select
import sys
import time
from collections import Counter

import evdev
from evdev import ecodes


def _name(mapping: dict, code: int) -> str:
    value = mapping.get(code)
    if isinstance(value, tuple):
        value = value[0]
    return str(value) if value else f"0x{code:04x}"


def run(device: str, seconds: float, as_json: bool) -> int:
    dev = evdev.InputDevice(device)
    caps = dev.capabilities(absinfo=True)
    axes: dict[int, dict[str, int]] = {}
    for code, info in caps.get(ecodes.EV_ABS, []):
        axes[code] = {
            "min": info.value,
            "max": info.value,
            "first": info.value,
            "last": info.value,
            "events": 0,
        }
    buttons: Counter[int] = Counter()
    dropped = 0

    print(
        f"device: {dev.path} {dev.name}\n"
        f"Recording for {seconds:.0f}s. Please:\n"
        "  1. Turn the wheel slowly from full left to full right and back.\n"
        "  2. Press and release each pedal fully, one at a time.\n"
        "  3. Press every button and move the D-pad.\n",
        file=sys.stderr,
    )

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        timeout = max(0.0, min(0.2, deadline - time.monotonic()))
        ready, _, _ = select.select([dev.fd], [], [], timeout)
        if not ready:
            continue
        for event in dev.read():
            if event.type == ecodes.EV_ABS and event.code in axes:
                info = axes[event.code]
                info["min"] = min(info["min"], event.value)
                info["max"] = max(info["max"], event.value)
                info["last"] = event.value
                info["events"] += 1
            elif event.type == ecodes.EV_KEY and event.value:
                buttons[event.code] += 1
            elif event.type == ecodes.EV_SYN and event.code == ecodes.SYN_DROPPED:
                dropped += 1
    dev.close()

    result = {
        "device": device,
        "name": dev.name,
        "axes": {
            _name(ecodes.ABS, code): info for code, info in sorted(axes.items())
        },
        "buttons": {
            _name(ecodes.KEY, code): count for code, count in sorted(buttons.items())
        },
        "dropped_syn": dropped,
    }
    if as_json:
        print(json.dumps(result, indent=2))
        return 0

    print("axis summary:")
    for code, info in sorted(axes.items()):
        span = info["max"] - info["min"]
        print(
            f"  {_name(ecodes.ABS, code):14s} "
            f"min={info['min']:6d} max={info['max']:6d} "
            f"span={span:6d} events={info['events']}"
        )
    if buttons:
        print("buttons seen:")
        for code, count in sorted(buttons.items()):
            print(f"  {_name(ecodes.KEY, code):20s} pressed {count}x")
    else:
        print("buttons seen: none")
    if dropped:
        print(f"WARNING: kernel dropped {dropped} SYN_REPORT groups", file=sys.stderr)
    return 0


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-d",
        "--device",
        default="/dev/input/by-id/usb-Thrustmaster_Thrustmaster_TMX_Racing_Wheel-event-joystick",
        help="evdev event node",
    )
    parser.add_argument(
        "--seconds", type=float, default=20.0, help="capture duration (default: 20)"
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    args = parser.parse_args(argv)
    return run(args.device, args.seconds, args.json)
