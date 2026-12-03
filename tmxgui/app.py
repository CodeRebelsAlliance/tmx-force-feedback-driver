"""Application entry point for TMX Control."""

from __future__ import annotations

import argparse
import os
import signal
import sys

from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from tmxdrv import __version__

from .icons import app_icon
from .window import MainWindow


def _parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tmx-gui", description="TMX Control — Thrustmaster TMX configuration and tray app"
    )
    parser.add_argument("--version", action="version", version=f"TMX Control {__version__}")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="start in the system tray instead of showing the window",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="do not create a tray icon (useful for tests/screenshots)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    # The launcher sets this before Python starts; setting it here also helps
    # source runs, where /proc/<pid>/environ is already fixed.
    os.environ.setdefault("TMX_GUI", "1")

    app = QApplication([sys.argv[0]])
    app.setApplicationName("TMX Control")
    app.setApplicationDisplayName("TMX Control")
    app.setOrganizationName("CodeRebelsAlliance")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("tmx-gui")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(args.no_tray)

    cache = QStandardPaths.writableLocation(QStandardPaths.CacheLocation)
    os.makedirs(cache, exist_ok=True)
    lock = QLockFile(os.path.join(cache, "tmx-gui.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.warning(
            None,
            "TMX Control",
            "TMX Control is already running. Use the tray icon to open it.",
        )
        return 1
    app._tmx_lock = lock  # keep the lock alive for the process lifetime

    window = MainWindow(no_tray=args.no_tray, start_minimized=args.minimized)
    if not args.minimized or window._tray is None:
        window.show()

    hints = QGuiApplication.styleHints()
    if hasattr(hints, "colorSchemeChanged"):
        hints.colorSchemeChanged.connect(lambda _scheme: window._apply_theme())

    def _stop(*_args) -> None:
        app.quit()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _stop)
        except (ValueError, OSError):
            pass

    return int(app.exec())
