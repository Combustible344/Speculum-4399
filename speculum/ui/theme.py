"""Dark visual theme and generated application icon."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget


ACCENT = "#d9ae66"
ACCENT_STRONG = "#e7bf80"
AVATAR_COLORS = [
    ("#26473f", "#79b3a3"),
    ("#3a3153", "#a99ac4"),
    ("#4a3625", "#d6a56d"),
    ("#2c4031", "#8cba94"),
    ("#462d3a", "#c994a9"),
    ("#2b3b50", "#8fa9c4"),
]


QSS = """
QWidget {
    color: #f1e9dc;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QWidget#Root {
    background: #0e0d0b;
}
QMainWindow {
    background: #0e0d0b;
}
QFrame#TopBar {
    background: #14120f;
    border-bottom: 1px solid #2a241d;
}
QLabel#AppTitle {
    color: #f8f2e7;
    font-size: 17pt;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#AppSubtitle {
    color: #9a8e7b;
    font-size: 9pt;
}
QLabel#SectionTitle {
    color: #f7f0e3;
    font-size: 12pt;
    font-weight: 600;
}
QLabel#MutedLabel {
    color: #a09481;
    font-size: 9pt;
}
QLabel#CountLabel {
    color: #c9bda9;
    background: #211d17;
    border: 1px solid #3a3226;
    border-radius: 11px;
    padding: 2px 9px;
    font-size: 9pt;
}
QLabel#CardTitle {
    color: #f7f1e4;
    font-size: 13pt;
    font-weight: 700;
    background: transparent;
}
QLabel#CardMeta {
    color: #9a8e7b;
    font-size: 9pt;
}
QLabel#CardNote {
    color: #a89b87;
    font-size: 9pt;
}
QLabel#FieldLabel {
    color: #948875;
    font-size: 9pt;
}
QLabel#FieldValue {
    color: #e2d8c7;
    font-size: 10pt;
}
QLabel#EmptyTitle {
    color: #e9dfcf;
    font-size: 14pt;
    font-weight: 600;
}
QLabel#EmptyBody {
    color: #a49885;
    font-size: 10pt;
}
QLabel[badge] {
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 8.5pt;
}
QLabel[badge="runtime"] {
    background: #1b332c;
    color: #9bd9be;
}
QLabel[badge="swf"] {
    background: #1c2e3b;
    color: #a2c9df;
}
QLabel[badge="choose"] {
    background: #382c1b;
    color: #e5bf7f;
}
QLabel[badge="none"] {
    background: #2a2620;
    color: #ada391;
}
QLabel[badge="injection"] {
    background: #2e293a;
    color: #c9b9e0;
}
QLabel[badge="verified"] {
    background: #1f362e;
    color: #9bd9be;
}
QLabel[badge="unverified"] {
    background: #392d1b;
    color: #e5bf7f;
}
QLabel[badge="invalid"] {
    background: #3f2425;
    color: #e7a6a8;
}
QLabel[badge="neutral"] {
    background: #2a2620;
    color: #b9af9f;
}
QLineEdit, QComboBox {
    background: #211d17;
    color: #f0e7d8;
    border: 1px solid #3a3226;
    border-radius: 9px;
    padding: 8px 11px;
    selection-background-color: #5a4829;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #d9ae66;
}
QLineEdit#SearchBox {
    background: #1d1914;
    border-radius: 11px;
    padding-left: 14px;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: #211d17;
    border: 1px solid #3a3226;
    selection-background-color: #3d3223;
    outline: none;
}
QPushButton {
    background: #25211b;
    color: #e7ddcc;
    border: 1px solid #3b3327;
    border-radius: 9px;
    padding: 8px 14px;
    text-align: center;
}
QPushButton:hover {
    background: #302a21;
    border-color: #554732;
}
QPushButton:pressed {
    background: #1d1915;
}
QPushButton:disabled {
    color: #6b6152;
    background: #1b1813;
    border-color: #2b251d;
}
QPushButton#PrimaryButton {
    background: #d9ae66;
    color: #1c1408;
    border: 1px solid #e4bd7c;
    font-weight: 700;
}
QPushButton#PrimaryButton:hover {
    background: #e6be7c;
}
QPushButton#PrimaryButton:pressed {
    background: #c39750;
}
QPushButton#CardLaunchButton {
    background: #d9ae66;
    color: #1b1307;
    border: 1px solid #e4bd7c;
    font-weight: 700;
    padding: 8px 18px;
    border-radius: 10px;
}
QPushButton#CardLaunchButton:hover {
    background: #e6be7c;
}
QPushButton#CardLaunchButton:disabled {
    background: #28241e;
    color: #746958;
    border-color: #332d24;
}
QPushButton#ToolbarButton {
    background: #221e18;
    border-color: #362f25;
    padding: 8px 12px;
}
QPushButton#ToolbarButton:hover {
    background: #2e2820;
}
QPushButton#LinkButton {
    background: #1d423d;
    border-color: #34665e;
    color: #d3ebe5;
    font-weight: 600;
}
QPushButton#LinkButton:hover {
    background: #28554e;
    border-color: #477d74;
}
QPushButton#LinkButton:pressed {
    background: #16332f;
}
QPushButton#LinkButton:disabled {
    background: #1b1813;
    border-color: #2b251d;
    color: #6b6152;
}
QPushButton#StopButton {
    background: #442326;
    border-color: #66383c;
    color: #efb2b5;
}
QPushButton#StopButton:hover {
    background: #552a2d;
}
QFrame#SideCard, QFrame#DetailsPanel {
    background: #191713;
    border: 1px solid #312a20;
    border-radius: 14px;
}
QFrame#PackCard {
    background: #1e1b16;
    border: 1px solid #352f25;
    border-radius: 14px;
}
QFrame#PackCard:hover {
    background: #24201a;
    border-color: #4a3e2d;
}
QFrame#PackCard[selected="true"] {
    background: #282219;
    border: 1px solid #d9ae66;
}
QFrame#EmptyState {
    background: #171411;
    border: 1px dashed #3d3427;
    border-radius: 16px;
}
QListWidget {
    background: #15120f;
    border: 1px solid #362f25;
    border-radius: 9px;
    outline: none;
    padding: 4px;
}
QListWidget::item {
    padding: 6px 8px;
    border-radius: 6px;
    color: #d8cfbf;
}
QListWidget::item:hover {
    background: #28231c;
}
QListWidget::item:selected {
    background: #362f23;
    color: #f0d6a7;
}
QListWidget#FilterList {
    background: transparent;
    border: none;
    outline: none;
    padding: 0;
}
QListWidget#FilterList::item {
    border-radius: 9px;
    padding: 10px 12px;
    color: #b6aa97;
    margin: 2px 0;
}
QListWidget#FilterList::item:hover {
    background: #28231c;
    color: #f5eddf;
}
QListWidget#FilterList::item:selected {
    background: #2e2920;
    color: #f0d6a7;
}
QScrollArea {
    border: none;
    background: transparent;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #3e3529;
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #574936;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QPlainTextEdit {
    background: #100e0b;
    color: #b8ab96;
    border: 1px solid #312a20;
    border-radius: 9px;
    selection-background-color: #4d3c24;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 8.5pt;
}
QSplitter::handle {
    background: #2a241c;
}
QStatusBar {
    background: #0c0b09;
    border-top: 1px solid #241f18;
    color: #978b78;
}
QStatusBar QLabel {
    color: #978b78;
    font-size: 9pt;
}
QProgressBar {
    background: #262018;
    border: none;
    border-radius: 4px;
    height: 6px;
    max-height: 6px;
}
QProgressBar::chunk {
    background: #d9ae66;
    border-radius: 4px;
}
QFrame#LinkProgressPanel {
    background: #1b1813;
    border: 1px solid #3a3126;
    border-radius: 12px;
}
QLabel#LinkProgressLabel {
    color: #f0e8db;
    font-weight: 600;
}
QLabel#LinkProgressPercent {
    color: #ddb36f;
    font-weight: 700;
}
QLabel#LinkProgressDetail {
    color: #9b8f7c;
    font-size: 9pt;
}
QProgressBar#LinkProgressBar {
    background: #12100d;
    border: 1px solid #342d23;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
}
QProgressBar#LinkProgressBar::chunk {
    background: #d9ae66;
    border-radius: 5px;
}
QDialog {
    background: #12100d;
}
QCheckBox {
    color: #d8cfbf;
    spacing: 8px;
}
QGroupBox {
    border: 1px solid #342c22;
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 12px;
    color: #b9ad9a;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
}
QToolTip {
    background: #25201a;
    color: #f5eddf;
    border: 1px solid #5a4b34;
    padding: 5px;
}
"""


def _icon_from_painter(sizes, painter_fn, reference_size: float) -> QIcon:
    """Build a crisp multi-size icon from one vector painter routine."""
    icon = QIcon()
    for size in sizes:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        ratio = size / reference_size
        painter.scale(ratio, ratio)
        painter_fn(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def _paint_app_icon(painter: QPainter) -> None:
    """A brass-rimmed lens with a play triangle, for a preservation launcher."""
    rect = QRectF(10, 10, 236, 236)
    gradient = QLinearGradient(QPointF(34, 12), QPointF(222, 246))
    gradient.setColorAt(0.0, QColor("#31271b"))
    gradient.setColorAt(0.46, QColor("#1a1612"))
    gradient.setColorAt(1.0, QColor("#0b0a08"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(rect, 56, 56)

    # Soft light from the upper-left; clipped to the rounded tile.
    painter.save()
    clip = QPainterPath()
    clip.addRoundedRect(rect, 56, 56)
    painter.setClipPath(clip)
    sheen = QLinearGradient(QPointF(28, 10), QPointF(196, 196))
    sheen.setColorAt(0.0, QColor(255, 233, 196, 38))
    sheen.setColorAt(0.48, QColor(255, 233, 196, 0))
    sheen.setColorAt(1.0, QColor(0, 0, 0, 42))
    painter.fillRect(rect, sheen)
    painter.restore()

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(232, 192, 132, 45), 3))
    painter.drawRoundedRect(QRectF(15, 15, 226, 226), 52, 52)

    # Glass lens with a brass rim.
    lens = QRectF(54, 54, 148, 148)
    glass = QRadialGradient(QPointF(94, 86), 172)
    glass.setColorAt(0.0, QColor("#3b5e5a"))
    glass.setColorAt(0.42, QColor("#223b3b"))
    glass.setColorAt(0.78, QColor("#132426"))
    glass.setColorAt(1.0, QColor("#0c1719"))
    rim = QLinearGradient(QPointF(62, 58), QPointF(198, 208))
    rim.setColorAt(0.0, QColor("#f8e1b1"))
    rim.setColorAt(0.45, QColor("#d9ae66"))
    rim.setColorAt(1.0, QColor("#99703e"))
    painter.setBrush(QBrush(glass))
    painter.setPen(QPen(QBrush(rim), 9))
    painter.drawEllipse(lens)

    # A small reflection on the upper-left glass.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(QColor(255, 244, 222, 86), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    )
    painter.drawArc(QRectF(70, 66, 118, 118), 110 * 16, 46 * 16)

    # Ivory play triangle, rounded with a matching stroke.
    triangle = QPainterPath()
    triangle.moveTo(101, 86)
    triangle.lineTo(101, 170)
    triangle.lineTo(178, 128)
    triangle.closeSubpath()
    shadow = QPainterPath(triangle)
    shadow.translate(0, 5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(3, 8, 9, 90))
    painter.drawPath(shadow)

    play_gradient = QLinearGradient(QPointF(104, 84), QPointF(182, 172))
    play_gradient.setColorAt(0.0, QColor("#fff9ed"))
    play_gradient.setColorAt(1.0, QColor("#e8c896"))
    painter.setBrush(QBrush(play_gradient))
    painter.setPen(
        QPen(
            QColor("#f2dcb3"),
            12,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(triangle)


def make_app_icon() -> QIcon:
    return _icon_from_painter(
        (16, 20, 24, 32, 40, 48, 64, 96, 128, 256),
        _paint_app_icon,
        256,
    )


def _paint_link_icon(painter: QPainter) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            QColor("#d3ebe5"),
            2.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.translate(12, 12)
    painter.rotate(-45)
    painter.drawRoundedRect(QRectF(-8.6, -4.2, 10.4, 8.4), 4.2, 4.2)
    painter.drawRoundedRect(QRectF(-1.8, -4.2, 10.4, 8.4), 4.2, 4.2)


def make_link_icon() -> QIcon:
    return _icon_from_painter((16, 20, 24, 32, 40, 48), _paint_link_icon, 24)


def _paint_search_icon(painter: QPainter) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(
        QPen(
            QColor("#a09481"),
            2.0,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawEllipse(QRectF(4.5, 4.5, 11, 11))
    painter.drawLine(QPointF(14.0, 14.0), QPointF(20.0, 20.0))


def make_search_icon() -> QIcon:
    return _icon_from_painter((16, 20, 24, 32, 40, 48), _paint_search_icon, 24)


def enable_dark_titlebar(window: QWidget) -> None:
    """Ask Windows 10/11 DWM to use a dark title bar, when available."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(window.winId())
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI")
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(QSS)
    app.setWindowIcon(make_app_icon())
