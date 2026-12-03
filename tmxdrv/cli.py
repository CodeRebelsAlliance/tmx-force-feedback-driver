"""Command-line interface for the TMX userspace tools."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time

import usb1

from . import PID_FULL, __version__
from .fftest import main as fftest_main
from .init import initialize, monitor
from .status import doctor, format_status, get_status
from .usb import DeviceNotFound, InitializationError, TmxError, find_wheels, permission_hint

log = logging.getLogger(__name__)


def _print_error(exc: BaseException) -> None:
    if isinstance(exc, usb1.USBError):
        print(f"error: {permission_hint(exc)}", file=sys.stderr)
    else:
        print(f"error: {exc}", file=sys.stderr)


def cmd_init(args: argparse.Namespace) -> int:
    deadline = time.monotonic() + args.wait
    while True:
        try:
            result = initialize(timeout=args.timeout, retries=args.retries)
        except DeviceNotFound as exc:
            if time.monotonic() < deadline:
                time.sleep(0.5)
                continue
            print(f"error: {exc}", file=sys.stderr)
            return 1
        except (InitializationError, TmxError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        except usb1.USBError as exc:
            _print_error(exc)
            return 1

        if args.json:
            print(
                json.dumps(
                    {
                        "changed": result.changed,
                        "pid": result.device.pid,
                        "product": result.device.product,
                        "input": result.input_node,
                        "driver": result.driver,
                        "firmware": result.firmware,
                        "notes": result.notes,
                    },
                    indent=2,
                )
            )
        elif not args.quiet:
            print(result.summary())
            for note in result.notes:
                print(f"warning: {note}", file=sys.stderr)
        return 0


def cmd_status(args: argparse.Namespace) -> int:
    status = get_status()
    if args.json:
        print(status.to_json())
    else:
        print(format_status(status))
    return 0 if status.present else 1


def cmd_monitor(args: argparse.Namespace) -> int:
    try:
        monitor(
            interval=args.interval,
            once=args.once,
            active_gain=args.active_gain,
            idle_gain=args.idle_gain,
        )
    except usb1.USBError as exc:
        _print_error(exc)
        return 1
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    ok, lines = doctor()
    for line in lines:
        print(line)
    return 0 if ok else 1


def cmd_inputtest(args: argparse.Namespace) -> int:
    from .inputtest import run

    return run(args.device, args.seconds, args.json)


def cmd_tune(args: argparse.Namespace) -> int:
    from .init import clear_steering_deadzone

    result = clear_steering_deadzone(args.device)
    if result is None:
        return 1
    for name, (flat, fuzz) in result.items():
        print(f"{name}: flat={flat} fuzz={fuzz}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tmx-init",
        description="Initialize and inspect a Thrustmaster TMX on Linux",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="increase log verbosity"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="switch the wheel to full PC mode")
    p_init.add_argument("--timeout", type=float, default=12.0, help="mode-switch timeout (s)")
    p_init.add_argument("--retries", type=int, default=2, help="attempts (default: 2)")
    p_init.add_argument("--wait", type=float, default=0.0, help="wait up to N s for the wheel")
    p_init.add_argument("--json", action="store_true", help="machine-readable output")
    p_init.add_argument("-q", "--quiet", action="store_true", help="only print errors")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("status", help="show USB/input/FF status")
    p_status.add_argument("--json", action="store_true", help="machine-readable output")
    p_status.set_defaults(func=cmd_status)

    p_mon = sub.add_parser("monitor", help="initialize the wheel whenever it appears")
    p_mon.add_argument("--interval", type=float, default=0.5, help="poll interval (s)")
    p_mon.add_argument("--once", action="store_true", help="run one pass and exit")
    p_mon.add_argument(
        "--active-gain",
        type=lambda s: int(s, 0),
        default=0xBFFE,
        help="FF gain while a game has the wheel open (default: 0xBFFE)",
    )
    p_mon.add_argument(
        "--idle-gain",
        type=lambda s: int(s, 0),
        default=0,
        help="FF gain when no game has the wheel open (default: 0)",
    )
    p_mon.set_defaults(func=cmd_monitor)

    p_doc = sub.add_parser("doctor", help="diagnose common problems")
    p_doc.set_defaults(func=cmd_doctor)

    p_input = sub.add_parser(
        "inputtest", help="record steering/pedals/buttons (no motor movement)"
    )
    p_input.add_argument(
        "-d",
        "--device",
        default="/dev/input/by-id/usb-Thrustmaster_Thrustmaster_TMX_Racing_Wheel-event-joystick",
        help="evdev event node",
    )
    p_input.add_argument("--seconds", type=float, default=20.0, help="capture duration")
    p_input.add_argument("--json", action="store_true", help="machine-readable output")
    p_input.set_defaults(func=cmd_inputtest)

    p_tune = sub.add_parser(
        "tune", help="clear the artificial ABS_X flat/fuzz steering deadzone"
    )
    p_tune.add_argument(
        "-d",
        "--device",
        default="/dev/input/by-id/usb-Thrustmaster_Thrustmaster_TMX_Racing_Wheel-event-joystick",
        help="evdev event node",
    )
    p_tune.set_defaults(func=cmd_tune)

    p_ff = sub.add_parser("fftest", help="upload/play evdev force-feedback effects")
    from .fftest import add_arguments as add_ff_arguments

    add_ff_arguments(p_ff)
    p_ff.set_defaults(func=lambda a: fftest_main(_ff_argv(a)))

    return parser


def _ff_argv(args: argparse.Namespace) -> list[str]:
    # Reconstruct the arguments understood by fftest.main.  Keeping the
    # subparser's defaults in one place avoids duplicating them.
    argv: list[str] = []
    argv += ["--device", args.device, "--effect", args.effect]
    if args.play:
        argv.append("--play")
    if args.upload_only:
        argv.append("--upload-only")
    if args.enable_motion:
        argv.append("--enable-motion")
    if args.pause:
        argv.append("--pause")
    argv += ["--gain", str(args.gain), "--restore-gain", str(args.restore_gain)]
    argv += ["--level", str(args.level), "--coeff", str(args.coeff)]
    argv += ["--duration", str(args.duration), "--period", str(args.period)]
    argv += ["--direction", str(args.direction)]
    return argv


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    level = logging.WARNING
    if args.verbose == 1:
        level = logging.INFO
    elif args.verbose >= 2:
        level = logging.DEBUG
    logging.basicConfig(level=level, format="%(levelname)s: %(message)s")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
