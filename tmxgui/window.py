"""Main window and tray for TMX Control."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import (
    QProcess,
    QProcessEnvironment,
    QSettings,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QPainter,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from tmxdrv import PID_FULL, __version__
from tmxdrv.updater import UpdateInfo, install_mode

from .backend import (
    InitWorker,
    InstallUpdateWorker,
    UpdateCheckWorker,
    WheelMonitor,
    set_autocenter_percent,
    set_enable_autocenter,
    set_gain_percent,
    set_range,
)
from .icons import STATE_COLORS, app_icon, state_icon, state_pixmap, wheel_pixmap

STATE_TEXT = {
    "disconnected": "Wheel disconnected",
    "initializing": "Initializing…",
    "ready": "Ready",
    "error": "Error",
}


def _mix(foreground: str, background: str, alpha: float) -> str:
    """Blend two colours like the CSS rgba() borders and soft accents."""

    fg = QColor(foreground)
    bg = QColor(background)
    return QColor(
        round(fg.red() * alpha + bg.red() * (1 - alpha)),
        round(fg.green() * alpha + bg.green() * (1 - alpha)),
        round(fg.blue() * alpha + bg.blue() * (1 - alpha)),
    ).name()


class Card(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")


class MetricTile(QWidget):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.title = QLabel(title)
        self.title.setObjectName("metricTitle")
        self.value = QLabel("—")
        self.value.setObjectName("metricValue")
        self.detail = QLabel("")
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.detail)

    def set(self, value: str, detail: str = "") -> None:
        self.value.setText(value)
        self.detail.setText(detail)


class AxisBar(QWidget):
    def __init__(
        self,
        *,
        maximum: int = 65535,
        centered: bool = False,
        inverted: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._maximum = max(1, maximum)
        self._value = 0
        self._centered = centered
        self._inverted = inverted
        self.setMinimumHeight(18)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, value: int) -> None:
        value = max(0, min(self._maximum, int(value)))
        if value != self._value:
            self._value = value
            self.update()

    def _fraction(self) -> float:
        fraction = self._value / self._maximum
        return 1.0 - fraction if self._inverted else fraction

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        palette = self.palette()
        track = QColor(palette.mid().color())
        track.setAlpha(120)
        accent = QColor(palette.highlight().color())
        rect = self.rect().adjusted(0, 2, -1, -2)
        painter.setPen(QPen(track, 1))
        painter.setBrush(track)
        painter.drawRect(rect)

        fraction = self._fraction()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        if self._centered:
            middle = rect.center().x()
            target = rect.left() + fraction * rect.width()
            left = min(middle, target)
            width = max(2.0, abs(target - middle))
            painter.drawRect(int(left), rect.top(), int(width), rect.height())
            painter.setPen(QPen(QColor(palette.windowText().color()), 1))
            painter.drawLine(middle, rect.top() + 2, middle, rect.bottom() - 2)
        else:
            width = max(2.0, fraction * rect.width())
            painter.drawRect(rect.left(), rect.top(), int(width), rect.height())
        painter.end()


class ButtonGrid(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._buttons: set[int] = set()
        self._hat = (0, 0)
        self.setFixedHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, buttons: set[int], hat: tuple[int, int]) -> None:
        self._buttons = set(buttons)
        self._hat = hat
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        palette = self.palette()
        text = QColor(palette.windowText().color())
        muted = QColor(palette.placeholderText().color())
        accent = QColor(palette.highlight().color())
        accent_text = QColor(palette.highlightedText().color())
        base = QColor(palette.base().color())
        border = QColor(palette.mid().color())

        count = 13
        gap = 6
        button_width = max(22, (self.width() - 180 - gap * (count - 1)) // count)
        button_height = 30
        y = 4
        font = QFont(self.font())
        font.setPointSizeF(max(7.0, font.pointSizeF() - 1.0))
        painter.setFont(font)
        for index in range(count):
            code = 288 + index
            x = index * (button_width + gap)
            rect = (x, y, button_width, button_height)
            pressed = code in self._buttons
            painter.setPen(QPen(accent if pressed else border, 1))
            painter.setBrush(accent if pressed else base)
            painter.drawRect(*rect)
            painter.setPen(accent_text if pressed else text)
            painter.drawText(
                x,
                y,
                button_width,
                button_height,
                Qt.AlignmentFlag.AlignCenter,
                str(index + 1),
            )

        # D-pad on the right.
        cx = self.width() - 82
        cy = self.height() / 2
        size = 20
        for dx, dy, label in (
            (0, -size - 3, "▲"),
            (0, size + 3, "▼"),
            (-size - 3, 0, "◀"),
            (size + 3, 0, "▶"),
        ):
            active = (
                (dx == 0 and dy < 0 and self._hat[1] < 0)
                or (dx == 0 and dy > 0 and self._hat[1] > 0)
                or (dx < 0 and dy == 0 and self._hat[0] < 0)
                or (dx > 0 and dy == 0 and self._hat[0] > 0)
            )
            painter.setPen(QPen(accent if active else border, 1))
            painter.setBrush(accent if active else base)
            painter.drawRect(int(cx + dx - 13), int(cy + dy - 13), 26, 26)
            painter.setPen(accent_text if active else muted)
            painter.drawText(
                int(cx + dx - 13),
                int(cy + dy - 13),
                26,
                26,
                Qt.AlignmentFlag.AlignCenter,
                label,
            )
        painter.end()


class BannerWidget(QFrame):
    """Small dark hero banner, matching the CDN app-details banner."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(235, 72)
        self._dark = False

    def set_dark(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#1f1f1f" if self._dark else "#292929"))
        painter.drawPixmap(14, 11, wheel_pixmap(50, "#87ceeb", outline="#111111"))
        painter.setPen(QColor("#87ceeb"))
        font = QFont(self.font())
        font.setPointSize(20)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(78, 46, "TMX")
        painter.setPen(QColor("#d9d9d9"))
        font.setPointSize(9)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(79, 61, "FORCE FEEDBACK")
        painter.end()


class MainWindow(QMainWindow):
    def __init__(self, *, no_tray: bool = False, start_minimized: bool = False) -> None:
        super().__init__()
        self.setWindowTitle("TMX Control")
        self.setWindowIcon(app_icon())
        self.resize(980, 820)
        self.setMinimumSize(820, 600)

        self._settings = QSettings("CodeRebelsAlliance", "TMXControl")
        self._no_tray = no_tray
        self._start_minimized = start_minimized
        self._quitting = False
        self._status = None
        self._state = "disconnected"
        self._init_worker: InitWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._install_worker: InstallUpdateWorker | None = None
        self._update_info: UpdateInfo | None = None
        self._ff_process: QProcess | None = None
        self._settings_dirty = False
        self._motor_confirmed = False
        self._tray_message_shown = False
        self._auto_init_attempted = False
        self._shutting_down = False

        self._build_ui()
        self._apply_theme()
        self._build_tray()
        self._start_monitor()
        QApplication.instance().aboutToQuit.connect(self._shutdown)

        QTimer.singleShot(700, self._maybe_auto_update)
        QTimer.singleShot(300, self._initial_present)

    # ------------------------------------------------------------------ UI

    def _make_card(self, title: str, meta: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = QFrame()
        head.setObjectName("panelHead")
        head_layout = QHBoxLayout(head)
        head_layout.setContentsMargins(11, 7, 11, 7)
        head_layout.setSpacing(8)
        title_label = QLabel(title)
        title_label.setObjectName("panelTitle")
        meta_label = QLabel(meta)
        meta_label.setObjectName("panelMeta")
        head_layout.addWidget(title_label)
        head_layout.addStretch(1)
        head_layout.addWidget(meta_label)
        outer.addWidget(head)
        body = QWidget()
        body.setObjectName("panelBody")
        body.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(14, 14, 14, 14)
        body_layout.setSpacing(10)
        outer.addWidget(body)
        return card, body_layout

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(40)
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(14, 0, 14, 0)
        top_layout.setSpacing(8)
        brand_icon = QLabel()
        brand_icon.setPixmap(app_icon().pixmap(21, 21))
        brand_icon.setFixedSize(21, 21)
        brand = QLabel("CodeRebelsAlliance")
        brand.setObjectName("topbarBrand")
        divider = QFrame()
        divider.setObjectName("topbarDivider")
        divider.setFrameShape(QFrame.Shape.VLine)
        divider.setFixedHeight(14)
        section = QLabel("TMX Control")
        section.setObjectName("topbarSection")
        top_layout.addWidget(brand_icon)
        top_layout.addWidget(brand)
        top_layout.addWidget(divider)
        top_layout.addWidget(section)
        top_layout.addStretch(1)
        self._refresh_button = QPushButton("Refresh")
        self._refresh_button.setObjectName("topbarButton")
        self._refresh_button.clicked.connect(self._refresh_now)
        self._minimize_button = QPushButton("Hide")
        self._minimize_button.setObjectName("topbarButton")
        self._minimize_button.clicked.connect(self._hide_to_tray)
        top_layout.addWidget(self._refresh_button)
        top_layout.addWidget(self._minimize_button)
        root.addWidget(topbar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        root.addWidget(scroll)

        content = QWidget()
        content.setObjectName("content")
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22, 16, 22, 18)
        layout.setSpacing(14)

        # Hero card, following the CDN app-details hero.
        hero = QFrame()
        hero.setObjectName("heroCard")
        hero.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(15, 14, 15, 14)
        hero_layout.setSpacing(15)
        self._header_icon = QLabel()
        self._header_icon.setFixedSize(72, 72)
        self._header_icon.setPixmap(state_pixmap("disconnected", 72))
        hero_layout.addWidget(self._header_icon, 0, Qt.AlignmentFlag.AlignTop)

        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(3)
        title = QLabel("TMX Control")
        title.setObjectName("title")
        subtitle = QLabel("Thrustmaster TMX Force Feedback Linux Driver")
        subtitle.setObjectName("subtitle")
        hero_copy.addWidget(title)
        hero_copy.addWidget(subtitle)

        tag_row = QHBoxLayout()
        tag_row.setSpacing(4)
        for tag_text in ("Linux", "hid-t150", "FFB", f"v{__version__}"):
            tag = QLabel(tag_text)
            tag.setObjectName("appTag")
            tag_row.addWidget(tag)
        tag_row.addStretch(1)
        hero_copy.addLayout(tag_row)

        hero_actions = QHBoxLayout()
        hero_actions.setSpacing(7)
        self._status_chip = QLabel(STATE_TEXT["disconnected"])
        self._status_chip.setObjectName("statusChip")
        hero_actions.addWidget(self._status_chip)
        self._initialize_button = QPushButton("Initialize wheel")
        self._initialize_button.setObjectName("primary")
        self._initialize_button.clicked.connect(self._initialize)
        hero_actions.addWidget(self._initialize_button)
        self._update_button = QPushButton("Check for updates")
        self._update_button.clicked.connect(self._check_updates)
        hero_actions.addWidget(self._update_button)
        self._hero_note = QLabel("")
        self._hero_note.setObjectName("muted")
        hero_actions.addWidget(self._hero_note, 1)
        hero_copy.addLayout(hero_actions)
        hero_layout.addLayout(hero_copy, 1)
        self._banner = BannerWidget()
        hero_layout.addWidget(self._banner, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(hero)

        # Status metrics panel.
        status_card, status_body = self._make_card(
            "Wheel status", "USB · firmware · driver · input"
        )
        metrics = QGridLayout()
        metrics.setHorizontalSpacing(24)
        metrics.setVerticalSpacing(10)
        self._metric_connection = MetricTile("Connection")
        self._metric_firmware = MetricTile("Firmware")
        self._metric_driver = MetricTile("Driver")
        self._metric_input = MetricTile("Input")
        for index, metric in enumerate(
            (
                self._metric_connection,
                self._metric_firmware,
                self._metric_driver,
                self._metric_input,
            )
        ):
            metrics.addWidget(metric, 0, index)
        status_body.addLayout(metrics)
        layout.addWidget(status_card)

        # Live input
        live, live_layout = self._make_card(
            "Live input", "Steering · pedals · buttons · D-pad"
        )

        steer_row = QHBoxLayout()
        steer_row.setSpacing(10)
        steer_label = QLabel("Steering")
        steer_label.setFixedWidth(70)
        self._steer_value = QLabel("—")
        self._steer_value.setFixedWidth(64)
        self._steer_value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._steer_bar = AxisBar(maximum=65535, centered=True)
        steer_row.addWidget(steer_label)
        steer_row.addWidget(self._steer_bar, 1)
        steer_row.addWidget(self._steer_value)
        live_layout.addLayout(steer_row)

        pedal_grid = QGridLayout()
        pedal_grid.setHorizontalSpacing(18)
        pedal_grid.setVerticalSpacing(6)
        self._pedal_bars: dict[str, AxisBar] = {}
        self._pedal_values: dict[str, QLabel] = {}
        for row, (key, title) in enumerate(
            (("ABS_THROTTLE", "Throttle"), ("ABS_RZ", "Brake"), ("ABS_Y", "Clutch"))
        ):
            label = QLabel(title)
            label.setFixedWidth(70)
            value = QLabel("—")
            value.setFixedWidth(56)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            bar = AxisBar(maximum=1023, inverted=True)
            pedal_grid.addWidget(label, row, 0)
            pedal_grid.addWidget(bar, row, 1)
            pedal_grid.addWidget(value, row, 2)
            self._pedal_bars[key] = bar
            self._pedal_values[key] = value
            bar.set_value(1023)
            value.setText("  0.0%")
        self._steer_bar.set_value(32767)
        self._steer_value.setText(" 50.0%")
        live_layout.addLayout(pedal_grid)

        buttons_label = QLabel("Buttons")
        buttons_label.setObjectName("muted")
        live_layout.addWidget(buttons_label)
        self._button_grid = ButtonGrid()
        live_layout.addWidget(self._button_grid)
        layout.addWidget(live)

        # Settings
        settings_card, settings_layout = self._make_card(
            "Wheel settings", "hid-t150 sysfs controls"
        )

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self._range_slider = QSlider(Qt.Orientation.Horizontal)
        self._range_slider.setRange(270, 900)
        self._range_slider.setSingleStep(10)
        self._range_spin = QSpinBox()
        self._range_spin.setRange(270, 900)
        self._range_spin.setSuffix("°")
        self._range_spin.setFixedWidth(84)
        self._range_slider.valueChanged.connect(self._range_spin.setValue)
        self._range_spin.valueChanged.connect(self._range_slider.setValue)
        self._range_slider.valueChanged.connect(self._mark_settings_dirty)
        grid.addWidget(QLabel("Rotation range"), 0, 0)
        grid.addWidget(self._range_slider, 0, 1)
        grid.addWidget(self._range_spin, 0, 2)

        self._gain_slider = QSlider(Qt.Orientation.Horizontal)
        self._gain_slider.setRange(0, 100)
        self._gain_spin = QSpinBox()
        self._gain_spin.setRange(0, 100)
        self._gain_spin.setSuffix("%")
        self._gain_spin.setFixedWidth(84)
        self._gain_slider.valueChanged.connect(self._gain_spin.setValue)
        self._gain_spin.valueChanged.connect(self._gain_slider.setValue)
        self._gain_slider.valueChanged.connect(self._mark_settings_dirty)
        grid.addWidget(QLabel("Force feedback gain"), 1, 0)
        grid.addWidget(self._gain_slider, 1, 1)
        grid.addWidget(self._gain_spin, 1, 2)

        self._autocenter_slider = QSlider(Qt.Orientation.Horizontal)
        self._autocenter_slider.setRange(0, 100)
        self._autocenter_spin = QSpinBox()
        self._autocenter_spin.setRange(0, 100)
        self._autocenter_spin.setSuffix("%")
        self._autocenter_spin.setFixedWidth(84)
        self._autocenter_slider.valueChanged.connect(self._autocenter_spin.setValue)
        self._autocenter_spin.valueChanged.connect(self._autocenter_slider.setValue)
        self._autocenter_slider.valueChanged.connect(self._mark_settings_dirty)
        grid.addWidget(QLabel("Autocenter force"), 2, 0)
        grid.addWidget(self._autocenter_slider, 2, 1)
        grid.addWidget(self._autocenter_spin, 2, 2)

        self._autocenter_check = QCheckBox("Enable autocenter")
        self._autocenter_check.toggled.connect(self._mark_settings_dirty)
        grid.addWidget(self._autocenter_check, 3, 1, 1, 2)
        grid.setColumnStretch(1, 1)
        settings_layout.addLayout(grid)

        settings_actions = QHBoxLayout()
        self._apply_button = QPushButton("Apply")
        self._apply_button.setObjectName("primary")
        self._apply_button.clicked.connect(self._apply_settings)
        self._reset_button = QPushButton("Reset defaults")
        self._reset_button.clicked.connect(self._reset_settings)
        self._settings_status = QLabel("")
        self._settings_status.setObjectName("muted")
        settings_actions.addWidget(self._apply_button)
        settings_actions.addWidget(self._reset_button)
        settings_actions.addWidget(self._settings_status, 1)
        settings_layout.addLayout(settings_actions)
        self._autostart_check = QCheckBox("Start TMX Control at login")
        self._autostart_check.setChecked(self._autostart_enabled())
        self._autostart_check.toggled.connect(self._set_autostart)
        settings_layout.addWidget(self._autostart_check)
        layout.addWidget(settings_card)

        # FFB tests
        test_card, test_layout = self._make_card(
            "Force feedback test", "1-second low-gain effects"
        )
        warning = QLabel("Motor tests move the wheel — keep hands clear")
        warning.setObjectName("warning")
        test_layout.addWidget(warning)

        self._motor_check = QCheckBox("Enable motor tests")
        self._motor_check.toggled.connect(self._motor_toggled)
        test_layout.addWidget(self._motor_check)

        test_buttons = QHBoxLayout()
        test_buttons.setSpacing(8)
        self._test_buttons: list[QPushButton] = []
        for label, effect, direction in (
            ("Constant left", "constant", 90),
            ("Constant right", "constant", 270),
            ("Sine", "sine", None),
            ("Spring", "spring", None),
            ("Damper", "damper", None),
        ):
            button = QPushButton(label)
            button.setEnabled(False)
            button.clicked.connect(
                lambda _checked=False, e=effect, d=direction: self._run_ff_test(e, d)
            )
            test_buttons.addWidget(button)
            self._test_buttons.append(button)
        test_layout.addLayout(test_buttons)

        self._test_log = QPlainTextEdit()
        self._test_log.setReadOnly(True)
        self._test_log.setFixedHeight(78)
        self._test_log.setPlaceholderText("FFB test output will appear here.")
        test_layout.addWidget(self._test_log)
        layout.addWidget(test_card)

        # Updates
        update_card, update_layout = self._make_card(
            "Updates", f"Version {__version__}"
        )

        self._auto_check = QCheckBox("Check for updates automatically")
        self._auto_check.setChecked(self._setting_bool("auto_check", True))
        self._auto_check.toggled.connect(self._save_update_prefs)
        self._auto_install = QCheckBox("Install updates automatically")
        self._auto_install.setChecked(self._setting_bool("auto_install", False))
        self._auto_install.toggled.connect(self._save_update_prefs)
        update_layout.addWidget(self._auto_check)
        update_layout.addWidget(self._auto_install)

        update_actions = QHBoxLayout()
        self._check_button = QPushButton("Check now")
        self._check_button.clicked.connect(self._check_updates)
        self._install_button = QPushButton("Install update")
        self._install_button.setObjectName("primary")
        self._install_button.setVisible(False)
        self._install_button.clicked.connect(self._install_update)
        self._update_status = QLabel("")
        self._update_status.setObjectName("muted")
        update_actions.addWidget(self._check_button)
        update_actions.addWidget(self._install_button)
        update_actions.addWidget(self._update_status, 1)
        update_layout.addLayout(update_actions)
        layout.addWidget(update_card)

        # Footer
        footer = QHBoxLayout()
        self._footer = QLabel("")
        self._footer.setObjectName("muted")
        footer.addWidget(self._footer, 1)
        self._quit_button = QPushButton("Quit")
        self._quit_button.clicked.connect(self._quit)
        footer.addWidget(self._quit_button)
        layout.addLayout(footer)
        layout.addStretch(1)

    # --------------------------------------------------------------- theme

    def _apply_theme(self) -> None:
        app = QApplication.instance()
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            dark = True
        elif scheme == Qt.ColorScheme.Light:
            dark = False
        else:
            dark = app.palette().window().color().lightness() < 128

        background = "#222222" if dark else "#f4f4f4"
        surface = "#2b2b2b" if dark else "#ffffff"
        surface_alt = "#323232" if dark else "#f6f6f6"
        text = "#c8c8c8" if dark else "#333333"
        secondary = "#969696" if dark else "#666666"
        primary = text
        contrast = "#000000" if dark else "#ffffff"
        accent = "#4682b4" if dark else "#87ceeb"
        accent_strong = "#8fc6ea" if dark else "#1b698d"
        accent_ink = "#ffffff" if dark else "#0a2634"
        success = "#7ed6a0" if dark else "#2c8653"
        danger = "#ff8f8f" if dark else "#b03030"
        warning = "#ffd166" if dark else "#c98a00"
        border = _mix(text, background, 0.24)
        border_strong = _mix(text, background, 0.48)
        accent_soft = _mix(accent, surface, 0.20)
        accent_softer = _mix(accent, surface, 0.10)
        contrast_muted = _mix(contrast, primary, 0.70)
        contrast_hover = _mix(contrast, primary, 0.12)

        self._theme = {
            "dark": dark,
            "background": background,
            "surface": surface,
            "surface_alt": surface_alt,
            "text": text,
            "secondary": secondary,
            "accent": accent,
            "accent_strong": accent_strong,
            "accent_ink": accent_ink,
            "accent_soft": accent_soft,
            "success": success,
            "danger": danger,
            "warning": warning,
            "border": border,
            "border_strong": border_strong,
        }

        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(background))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(text))
        palette.setColor(QPalette.ColorRole.Base, QColor(surface))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(surface_alt))
        palette.setColor(QPalette.ColorRole.Text, QColor(text))
        palette.setColor(QPalette.ColorRole.Button, QColor(surface_alt))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(text))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(accent))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(accent_ink))
        palette.setColor(QPalette.ColorRole.Mid, QColor(border_strong))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(secondary))
        palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(surface))
        palette.setColor(QPalette.ColorRole.ToolTipText, QColor(text))
        app.setPalette(palette)
        self.setPalette(palette)

        if hasattr(self, "_banner"):
            self._banner.set_dark(dark)

        self.setStyleSheet(
            f"""
            QMainWindow, QWidget#content {{
                background: {background};
                color: {text};
            }}
            QScrollArea, QScrollArea > QWidget > QWidget {{
                background: transparent;
                border: none;
            }}
            QFrame#topbar {{
                background: {primary};
            }}
            QLabel#topbarBrand {{
                color: {contrast};
                font-size: 13px;
                font-weight: 600;
            }}
            QLabel#topbarSection {{
                color: {contrast_muted};
                font-size: 12px;
            }}
            QFrame#topbarDivider {{
                background: {contrast_muted};
                border: none;
                max-width: 1px;
            }}
            QPushButton#topbarButton {{
                background: transparent;
                border: none;
                color: {contrast};
                min-height: 29px;
                padding: 0 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton#topbarButton:hover {{
                background: {contrast_hover};
            }}
            QFrame#heroCard {{
                background: {surface};
                border: 1px solid {border_strong};
                border-left: 4px solid {accent};
            }}
            QLabel#title {{
                font-size: 28px;
                font-weight: 700;
            }}
            QLabel#subtitle {{
                color: {secondary};
                font-size: 13px;
            }}
            QLabel#appTag {{
                color: {accent_strong};
                background: {accent_softer};
                border: 1px solid {border};
                padding: 1px 5px;
                font-size: 9px;
                font-weight: 600;
            }}
            QFrame#card {{
                background: {surface};
                border: 1px solid {border_strong};
            }}
            QFrame#panelHead {{
                background: {primary};
                border: none;
            }}
            QLabel#panelTitle {{
                color: {contrast};
                font-size: 13px;
                font-weight: 700;
            }}
            QLabel#panelMeta {{
                color: {contrast_muted};
                font-size: 10px;
            }}
            QWidget#panelBody {{
                background: {surface};
            }}
            QLabel#metricTitle {{
                color: {secondary};
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 0.7px;
                text-transform: uppercase;
            }}
            QLabel#metricValue {{
                color: {text};
                font-size: 15px;
                font-weight: 700;
            }}
            QLabel#muted {{
                color: {secondary};
            }}
            QLabel#warning {{
                color: {warning};
                font-weight: 600;
            }}
            QPushButton {{
                background: {surface_alt};
                color: {text};
                border: 1px solid {border};
                min-height: 32px;
                padding: 0 12px;
                font-size: 11px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                border-color: {border_strong};
                background: {accent_softer};
            }}
            QPushButton:disabled {{
                color: {secondary};
                background: {surface_alt};
            }}
            QPushButton#primary {{
                background: {accent};
                color: {accent_ink};
                border: 1px solid {accent};
            }}
            QPushButton#primary:hover {{
                background: {_mix(accent, surface, 0.84)};
            }}
            QSlider::groove:horizontal {{
                height: 4px;
                background: {border};
                border: 1px solid {border};
            }}
            QSlider::sub-page:horizontal {{
                background: {accent};
            }}
            QSlider::handle:horizontal {{
                background: {accent};
                border: 1px solid {accent_strong};
                width: 12px;
                margin: -5px 0;
            }}
            QSpinBox {{
                background: {surface};
                color: {text};
                border: 1px solid {border};
                padding: 4px 6px;
            }}
            QPlainTextEdit {{
                background: {surface_alt};
                color: {text};
                border: 1px solid {border};
                font-family: Consolas, "Liberation Mono", monospace;
                font-size: 10px;
            }}
            QCheckBox {{
                spacing: 6px;
            }}
            QToolTip {{
                background: {surface};
                color: {text};
                border: 1px solid {border_strong};
            }}
            QScrollBar:vertical {{
                background: {background};
                width: 10px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: {border_strong};
                min-height: 24px;
            }}
            QScrollBar::add-line, QScrollBar::sub-line {{
                height: 0;
            }}
            """
        )
        self._update_status_chip()

    def _update_status_chip(self) -> None:
        theme = getattr(self, "_theme", None)
        if theme is None:
            return
        semantic = {
            "disconnected": theme["danger"],
            "initializing": theme["warning"],
            "ready": theme["success"],
            "error": theme["danger"],
        }
        color = semantic.get(self._state, theme["danger"])
        background = _mix(color, theme["surface"], 0.18)
        self._status_chip.setText(STATE_TEXT.get(self._state, "Unknown"))
        self._status_chip.setStyleSheet(
            f"background: {background}; color: {color}; border: 1px solid {color};"
            "padding: 3px 7px; font-size: 10px; font-weight: 700;"
        )

    # --------------------------------------------------------------- tray

    def _build_tray(self) -> None:
        self._tray: QSystemTrayIcon | None = None
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(550)
        self._blink_timer.timeout.connect(self._blink)
        self._blink_on = False
        if self._no_tray or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        menu = QMenu()
        show_action = menu.addAction("Show TMX Control")
        show_action.triggered.connect(self._show_from_tray)
        init_action = menu.addAction("Initialize wheel")
        init_action.triggered.connect(self._initialize)
        update_action = menu.addAction("Check for updates")
        update_action.triggered.connect(self._check_updates)
        menu.addSeparator()
        quit_action = menu.addAction("Quit")
        quit_action.triggered.connect(self._quit)
        tray.setContextMenu(menu)
        tray.setIcon(state_icon(self._state))
        tray.setToolTip("TMX Control — wheel disconnected")
        tray.activated.connect(self._tray_activated)
        tray.show()
        self._tray = tray
        if self._start_minimized:
            self.hide()

    def _tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible():
                self.hide()
            else:
                self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def _hide_to_tray(self) -> None:
        if self._tray is None:
            self.showMinimized()
            return
        self.hide()
        if not self._tray_message_shown:
            self._tray_message_shown = True
            self._tray.showMessage(
                "TMX Control",
                "Still running in the tray. Use the tray menu to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )

    def _blink(self) -> None:
        if self._state != "error" or self._tray is None:
            self._blink_timer.stop()
            return
        self._blink_on = not self._blink_on
        self._tray.setIcon(
            QIcon(state_pixmap("error", 64, dim=self._blink_on))
        )

    def _update_tray(self) -> None:
        if self._tray is None:
            return
        self._tray.setIcon(state_icon(self._state))
        detail = STATE_TEXT.get(self._state, "Unknown")
        if self._status is not None and self._status.present:
            detail += f" · {self._status.mode}"
            if self._status.firmware is not None:
                detail += f" · fw {self._status.firmware}"
        self._tray.setToolTip(f"TMX Control — {detail}")
        if self._state == "error":
            if not self._blink_timer.isActive():
                self._blink_timer.start()
        else:
            self._blink_timer.stop()
            self._blink_on = False

    # ------------------------------------------------------------ monitor

    def _start_monitor(self) -> None:
        self._monitor = WheelMonitor(self)
        self._monitor.status_changed.connect(self._on_status)
        self._monitor.input_changed.connect(self._on_input)
        self._monitor.error.connect(self._on_error)
        self._monitor.start()

    def _initial_present(self) -> None:
        if self._status is not None:
            self._on_status(self._status)

    def _on_status(self, status) -> None:
        self._status = status
        if self._init_worker is not None and self._init_worker.isRunning():
            state = "initializing"
        elif not status.present:
            state = "disconnected"
        elif status.usb_pid != PID_FULL:
            state = "initializing"
        elif status.hid_driver == "hid-t150" and status.input_node:
            state = "ready"
        else:
            state = "error"
        self._set_state(state)

        if status.present:
            self._metric_connection.set(
                "Connected",
                f"{status.product or 'TMX'} · {status.mode}",
            )
        else:
            self._metric_connection.set("Not found", "Plug in the wheel or press Initialize")
        if status.firmware is not None:
            self._metric_firmware.set(f"v{status.firmware}", "reported by hid-t150")
        else:
            self._metric_firmware.set("—", "not available")
        if status.hid_driver:
            self._metric_driver.set(status.hid_driver, "evdev / force feedback")
        else:
            self._metric_driver.set("—", "not bound")
        if status.input_node:
            self._metric_input.set(
                os.path.basename(status.input_node), status.input_name or ""
            )
        else:
            self._metric_input.set("—", "no evdev node")

        if status.present and status.usb_pid == PID_FULL:
            self._auto_init_attempted = False
        elif (
            status.present
            and status.usb_pid != PID_FULL
            and not self._auto_init_attempted
            and self._init_worker is None
        ):
            self._auto_init_attempted = True
            QTimer.singleShot(500, self._initialize)

        if status.range is not None and not self._settings_dirty:
            self._set_settings_from_status(status)
        self._footer.setText(
            f"TMX Control {__version__} · kernel {os.uname().release}"
            + (f" · firmware v{status.firmware}" if status.firmware else "")
        )
        self._update_tray()

    def _set_settings_from_status(self, status) -> None:
        controls = (
            (self._range_slider, status.range or 900),
            (self._range_spin, status.range or 900),
            (
                self._gain_slider,
                round((status.gain or 0) * 100 / 0xFFFF),
            ),
            (
                self._gain_spin,
                round((status.gain or 0) * 100 / 0xFFFF),
            ),
            (
                self._autocenter_slider,
                round((status.autocenter or 0) * 100 / 0xFFFF),
            ),
            (
                self._autocenter_spin,
                round((status.autocenter or 0) * 100 / 0xFFFF),
            ),
        )
        for control, value in controls:
            control.blockSignals(True)
            control.setValue(int(value))
            control.blockSignals(False)
        if status.enable_autocenter is not None:
            self._autocenter_check.blockSignals(True)
            self._autocenter_check.setChecked(bool(status.enable_autocenter))
            self._autocenter_check.blockSignals(False)

    def _on_input(self, payload) -> None:
        axes = payload.get("axes", {})
        if "ABS_X" in axes:
            value = axes["ABS_X"]
            self._steer_bar.set_value(value)
            self._steer_value.setText(f"{value / 65535 * 100:5.1f}%")
        for key, bar in self._pedal_bars.items():
            if key in axes:
                value = axes[key]
                bar.set_value(value)
                pressed = max(0.0, min(100.0, (1023 - value) / 1023 * 100))
                self._pedal_values[key].setText(f"{pressed:5.1f}%")
        self._button_grid.set_state(payload.get("buttons", set()), payload.get("hat", (0, 0)))

    def _on_error(self, message: str) -> None:
        self._set_state("error")
        self._hero_note.setText(message)
        self._update_tray()

    def _set_state(self, state: str) -> None:
        changed = state != self._state
        self._state = state
        self._update_status_chip()
        self._header_icon.setPixmap(state_pixmap(state, 72))
        if changed:
            self._hero_note.setText("")
        self._initialize_button.setEnabled(state != "initializing")
        self._update_tray()

    # ----------------------------------------------------------- settings

    def _mark_settings_dirty(self) -> None:
        self._settings_dirty = True

    def _apply_settings(self) -> None:
        try:
            set_range(self._range_spin.value())
            set_gain_percent(self._gain_spin.value())
            set_autocenter_percent(self._autocenter_spin.value())
            set_enable_autocenter(self._autocenter_check.isChecked())
            self._settings_status.setText("Applied.")
            self._settings_dirty = False
            QTimer.singleShot(300, self._refresh_now)
        except Exception as exc:
            self._settings_status.setText(f"Failed: {exc}")
            self._on_error(str(exc))

    def _reset_settings(self) -> None:
        self._range_spin.setValue(900)
        self._gain_spin.setValue(75)
        self._autocenter_spin.setValue(50)
        self._autocenter_check.setChecked(False)
        self._apply_settings()

    def _autostart_path(self) -> Path:
        config = QStandardPaths.writableLocation(QStandardPaths.ConfigLocation)
        return Path(config) / "autostart" / "tmx-gui.desktop"

    def _autostart_enabled(self) -> bool:
        return self._autostart_path().is_file()

    def _set_autostart(self, enabled: bool) -> None:
        path = self._autostart_path()
        if not enabled:
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                QMessageBox.warning(self, "Autostart", f"Could not remove {path}: {exc}")
            return
        candidate = shutil.which("tmx-gui")
        if not candidate:
            candidate = str(Path(__file__).resolve().parent.parent / "bin" / "tmx-gui")
        if not Path(candidate).exists():
            QMessageBox.warning(
                self,
                "Autostart",
                "Could not find the tmx-gui launcher. Install TMX Control first.",
            )
            self._autostart_check.blockSignals(True)
            self._autostart_check.setChecked(False)
            self._autostart_check.blockSignals(False)
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=TMX Control\n"
                "Comment=Thrustmaster TMX configuration and tray app\n"
                f"Exec={candidate} --minimized\n"
                "Icon=tmx-gui\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        except OSError as exc:
            QMessageBox.warning(self, "Autostart", f"Could not write {path}: {exc}")
            self._autostart_check.blockSignals(True)
            self._autostart_check.setChecked(False)
            self._autostart_check.blockSignals(False)

    # ------------------------------------------------------------ actions

    def _initialize(self) -> None:
        if self._init_worker is not None and self._init_worker.isRunning():
            return
        self._set_state("initializing")
        self._hero_note.setText("Switching the wheel to full PC mode…")
        worker = InitWorker(self)
        self._init_worker = worker
        worker.finished_ok.connect(self._init_finished)
        worker.failed.connect(self._init_failed)
        worker.finished.connect(self._init_done)
        worker.start()

    def _init_finished(self, result) -> None:
        self._hero_note.setText(result.summary())
        self._refresh_now()

    def _init_failed(self, message: str) -> None:
        self._hero_note.setText(message)
        self._set_state("error")

    def _init_done(self) -> None:
        self._init_worker = None

    def _refresh_now(self) -> None:
        try:
            from tmxdrv.status import get_status

            self._on_status(get_status())
        except Exception as exc:
            self._on_error(str(exc))

    # ------------------------------------------------------------- FFB test

    def _motor_toggled(self, enabled: bool) -> None:
        if enabled and not self._motor_confirmed:
            answer = QMessageBox.warning(
                self,
                "Motor test",
                "The wheel will move. Keep hands clear of the rim and make "
                "sure the wheel is free to turn.\n\nEnable motor tests?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._motor_check.setChecked(False)
                return
            self._motor_confirmed = True
        for button in self._test_buttons:
            button.setEnabled(enabled)

    def _run_ff_test(self, effect: str, direction: int | None) -> None:
        if self._ff_process is not None:
            return
        if not self._motor_check.isChecked():
            QMessageBox.information(
                self, "Motor test", "Enable motor tests first."
            )
            return
        args = [
            "-m",
            "tmxdrv",
            "fftest",
            "--effect",
            effect,
            "--play",
            "--enable-motion",
            "--gain",
            "0xBFFE",
            "--level",
            "0x7FFF",
            "--duration",
            "1",
        ]
        if effect == "constant" and direction is not None:
            args += ["--direction", str(direction)]
        if effect == "spring" or effect == "damper":
            args += ["--coeff", "0x7FFF"]

        env = QProcessEnvironment.systemEnvironment()
        env.remove("TMX_GUI")
        process = QProcess(self)
        process.setProcessEnvironment(env)
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.setProgram(sys.executable)
        process.setArguments(args)
        process.readyReadStandardOutput.connect(
            lambda: self._append_test_log(
                bytes(process.readAllStandardOutput()).decode("utf-8", "replace")
            )
        )
        process.finished.connect(self._ff_finished)
        process.errorOccurred.connect(
            lambda _error: self._append_test_log("Could not start the FFB test process.")
        )
        self._ff_process = process
        self._append_test_log(f"$ tmxdrv fftest --effect {effect}\n")
        for button in self._test_buttons:
            button.setEnabled(False)
        process.start()

    def _append_test_log(self, text: str) -> None:
        if not text:
            return
        self._test_log.appendPlainText(text.rstrip())
        self._test_log.verticalScrollBar().setValue(
            self._test_log.verticalScrollBar().maximum()
        )

    def _ff_finished(self, exit_code: int, _status) -> None:
        self._append_test_log(f"FFB test exited with {exit_code}.")
        self._ff_process = None
        for button in self._test_buttons:
            button.setEnabled(self._motor_check.isChecked())

    # -------------------------------------------------------------- updates

    def _setting_bool(self, key: str, default: bool) -> bool:
        value = self._settings.value(key, default)
        if isinstance(value, bool):
            return value
        return str(value).lower() in ("1", "true", "yes", "on")

    def _save_update_prefs(self) -> None:
        self._settings.setValue("auto_check", self._auto_check.isChecked())
        self._settings.setValue("auto_install", self._auto_install.isChecked())

    def _maybe_auto_update(self) -> None:
        if self._auto_check.isChecked():
            self._check_updates()

    def _check_updates(self) -> None:
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self._check_button.setEnabled(False)
        self._update_status.setText("Checking…")
        worker = UpdateCheckWorker(__version__, self)
        self._update_worker = worker
        worker.found.connect(self._update_found)
        worker.up_to_date.connect(self._update_none)
        worker.failed.connect(self._update_failed)
        worker.finished.connect(self._update_done)
        worker.start()

    def _update_found(self, info: UpdateInfo) -> None:
        self._update_info = info
        self._update_status.setText(f"Version {info.version} is available.")
        self._install_button.setVisible(True)
        self._install_button.setEnabled(True)
        if self._auto_install.isChecked():
            self._install_update()

    def _update_none(self) -> None:
        self._update_status.setText("You are up to date.")
        self._install_button.setVisible(False)

    def _update_failed(self, message: str) -> None:
        self._update_status.setText(f"Update check failed: {message}")
        self._install_button.setVisible(False)

    def _update_done(self) -> None:
        self._update_worker = None
        self._check_button.setEnabled(True)

    def _install_update(self) -> None:
        if self._update_info is None:
            return
        if self._install_worker is not None and self._install_worker.isRunning():
            return
        self._install_button.setEnabled(False)
        self._update_status.setText("Downloading and installing…")
        mode = install_mode()
        worker = InstallUpdateWorker(self._update_info, mode, self)
        self._install_worker = worker
        worker.installed.connect(self._install_finished)
        worker.failed.connect(self._install_failed)
        worker.finished.connect(self._install_done)
        worker.start()

    def _install_finished(self, output: str) -> None:
        self._update_status.setText("Update installed. Restart TMX Control.")
        self._append_test_log(output)
        QMessageBox.information(
            self,
            "Update installed",
            "The update was installed. Restart TMX Control to use it.",
        )

    def _install_failed(self, message: str) -> None:
        self._update_status.setText(f"Update failed: {message}")
        self._install_button.setEnabled(True)

    def _install_done(self) -> None:
        self._install_worker = None

    # --------------------------------------------------------------- quit

    def _shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        if self._ff_process is not None:
            self._ff_process.kill()
            self._ff_process.waitForFinished(1500)
            self._ff_process = None
        self._monitor.stop()
        self._monitor.wait(2000)
        for worker in (
            self._update_worker,
            self._install_worker,
            self._init_worker,
        ):
            if worker is not None and worker.isRunning():
                if not worker.wait(20000):
                    worker.terminate()
                    worker.wait(1000)
        if self._tray is not None:
            self._tray.hide()

    def _quit(self) -> None:
        if self._install_worker is not None and self._install_worker.isRunning():
            QMessageBox.information(
                self,
                "Update in progress",
                "Wait for the update to finish before quitting.",
            )
            return
        self._quitting = True
        self._shutdown()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._quitting or self._tray is None:
            self._quitting = True
            self._shutdown()
            event.accept()
            return
        event.ignore()
        self._hide_to_tray()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_theme()
