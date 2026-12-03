"""Runtime-drawn steering-wheel icons for the window and tray.

Keeping the icons vector-drawn avoids shipping a dozen PNGs and lets the tray
state change colour instantly.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)

STATE_COLORS = {
    "disconnected": "#e5484d",
    "initializing": "#f5b301",
    "ready": "#2fbf71",
    "error": "#ff3b30",
}


def wheel_pixmap(
    size: int = 64,
    color: str = "#5aa7ff",
    *,
    background: str | None = None,
    outline: str | None = None,
    alpha: int = 255,
) -> QPixmap:
    """Draw a clean steering-wheel icon at *size* pixels."""

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if background:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(background))
        painter.drawRoundedRect(
            QRectF(0, 0, size, size), size * 0.22, size * 0.22
        )

    centre = QPointF(size / 2.0, size / 2.0)
    rim_radius = size * 0.34
    rim_width = max(1.6, size * 0.085)
    wheel_color = QColor(color)
    wheel_color.setAlpha(alpha)

    if outline:
        outline_color = QColor(outline)
        outline_color.setAlpha(min(255, alpha))
        painter.setPen(
            QPen(
                outline_color,
                rim_width + max(1.0, size * 0.035),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(centre, rim_radius, rim_radius)

    painter.setPen(
        QPen(
            wheel_color,
            rim_width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(centre, rim_radius, rim_radius)

    # Left, right and bottom spokes.
    painter.setPen(
        QPen(
            wheel_color,
            max(1.4, size * 0.062),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
    )
    inner = rim_radius - rim_width * 0.6
    for angle_x, angle_y in ((-1.0, 0.0), (1.0, 0.0), (0.0, 1.0)):
        painter.drawLine(
            centre,
            QPointF(centre.x() + angle_x * inner, centre.y() + angle_y * inner),
        )

    hub_radius = size * 0.105
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(wheel_color)
    painter.drawEllipse(centre, hub_radius, hub_radius)

    if background:
        painter.setBrush(QColor(background))
        painter.drawEllipse(centre, hub_radius * 0.42, hub_radius * 0.42)

    painter.end()
    return pixmap


def state_icon(state: str, size: int = 64) -> QIcon:
    color = STATE_COLORS.get(state, STATE_COLORS["disconnected"])
    icon = QIcon()
    for px in (16, 22, 32, 48, 64, 128, 256):
        icon.addPixmap(wheel_pixmap(px, color, outline="#0b0d12"))
    return icon


def state_pixmap(state: str, size: int = 64, *, dim: bool = False) -> QPixmap:
    color = STATE_COLORS.get(state, STATE_COLORS["disconnected"])
    return wheel_pixmap(
        size,
        color,
        outline="#0b0d12",
        alpha=70 if dim else 255,
    )


def app_icon(size: int = 256) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#1a2436"))
    gradient.setColorAt(1.0, QColor("#0b0f16"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.22, size * 0.22)

    # Soft accent glow behind the wheel.
    glow = QLinearGradient(0, size * 0.2, 0, size * 0.9)
    glow.setColorAt(0.0, QColor(90, 167, 255, 60))
    glow.setColorAt(1.0, QColor(90, 167, 255, 0))
    painter.setBrush(glow)
    painter.drawEllipse(QRectF(size * 0.12, size * 0.12, size * 0.76, size * 0.76))

    painter.end()

    wheel = wheel_pixmap(
        int(size * 0.78),
        "#e8eefc",
        outline="#0b0f16",
    )
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    offset = int(size * 0.11)
    painter.drawPixmap(offset, offset, wheel)
    painter.end()

    icon = QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(pixmap.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return icon
