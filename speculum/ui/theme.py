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
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QWidget


ACCENT = "#f0b35d"
ACCENT_STRONG = "#ffc56e"
AVATAR_COLORS = [
    ("#1b5d70", "#4dc4c7"),
    ("#513a72", "#c4a2ff"),
    ("#70452a", "#ffb36b"),
    ("#315b42", "#7fe3a6"),
    ("#5b3850", "#ff9ccf"),
    ("#3d4d78", "#a8c3ff"),
]


QSS = """
QWidget {
    color: #e8eef7;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QWidget#Root {
    background: #10151f;
}
QMainWindow {
    background: #10151f;
}
QFrame#TopBar {
    background: #111925;
    border-bottom: 1px solid #202d41;
}
QLabel#AppTitle {
    color: #f8fbff;
    font-size: 17pt;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#AppSubtitle {
    color: #7f91aa;
    font-size: 9pt;
}
QLabel#SectionTitle {
    color: #f5f8fd;
    font-size: 12pt;
    font-weight: 600;
}
QLabel#MutedLabel {
    color: #8293aa;
    font-size: 9pt;
}
QLabel#CountLabel {
    color: #91a2b8;
    font-size: 9pt;
}
QLabel#FieldLabel {
    color: #7f91aa;
    font-size: 9pt;
}
QLabel#FieldValue {
    color: #dce6f4;
    font-size: 10pt;
}
QLabel#EmptyTitle {
    color: #d5e0ed;
    font-size: 14pt;
    font-weight: 600;
}
QLabel#EmptyBody {
    color: #8091a8;
    font-size: 10pt;
}
QLabel[badge] {
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 8.5pt;
}
QLabel[badge="runtime"] {
    background: #143c33;
    color: #84ebc4;
}
QLabel[badge="swf"] {
    background: #15334d;
    color: #8ecbff;
}
QLabel[badge="choose"] {
    background: #3c2c16;
    color: #ffc876;
}
QLabel[badge="none"] {
    background: #2b3140;
    color: #9aa8bb;
}
QLabel[badge="injection"] {
    background: #2b2648;
    color: #c5b2ff;
}
QLabel[badge="verified"] {
    background: #163c31;
    color: #83e8bf;
}
QLabel[badge="unverified"] {
    background: #3a2d17;
    color: #ffc875;
}
QLabel[badge="invalid"] {
    background: #442025;
    color: #ff9da8;
}
QLabel[badge="neutral"] {
    background: #252f3f;
    color: #a9b9cc;
}
QLineEdit, QComboBox {
    background: #172131;
    color: #e8eef7;
    border: 1px solid #28374d;
    border-radius: 9px;
    padding: 8px 11px;
    selection-background-color: #2b4a63;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #e7a741;
}
QLineEdit#SearchBox {
    background: #131c2a;
    border-radius: 11px;
    padding-left: 14px;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: #172131;
    border: 1px solid #2b3a50;
    selection-background-color: #263a52;
    outline: none;
}
QPushButton {
    background: #1c2839;
    color: #dbe5f2;
    border: 1px solid #2a3a50;
    border-radius: 9px;
    padding: 8px 14px;
    text-align: center;
}
QPushButton:hover {
    background: #25354a;
    border-color: #3b516d;
}
QPushButton:pressed {
    background: #182334;
}
QPushButton:disabled {
    color: #56677d;
    background: #18212e;
    border-color: #222e3f;
}
QPushButton#PrimaryButton {
    background: #eab05a;
    color: #1d1406;
    border: 1px solid #f1bd6c;
    font-weight: 700;
}
QPushButton#PrimaryButton:hover {
    background: #f4bd6c;
}
QPushButton#PrimaryButton:pressed {
    background: #d89c47;
}
QPushButton#CardLaunchButton {
    background: #eab05a;
    color: #1b1204;
    border: 1px solid #f2be70;
    font-weight: 700;
    padding: 8px 18px;
    border-radius: 10px;
}
QPushButton#CardLaunchButton:hover {
    background: #f4bd6c;
}
QPushButton#CardLaunchButton:disabled {
    background: #2a2a31;
    color: #696b76;
    border-color: #33333c;
}
QPushButton#ToolbarButton {
    background: #182332;
    border-color: #26364c;
    padding: 8px 12px;
}
QPushButton#ToolbarButton:hover {
    background: #223248;
}
QPushButton#LinkButton {
    background: #1c3f51;
    border-color: #2f6479;
    color: #c9f1fb;
    font-weight: 600;
}
QPushButton#LinkButton:hover {
    background: #245066;
    border-color: #3b7b93;
}
QPushButton#LinkButton:pressed {
    background: #173444;
}
QPushButton#LinkButton:disabled {
    background: #18212e;
    border-color: #222e3f;
    color: #56677d;
}
QPushButton#StopButton {
    background: #4b2027;
    border-color: #6c3039;
    color: #ffabb4;
}
QPushButton#StopButton:hover {
    background: #60262f;
}
QFrame#SideCard, QFrame#DetailsPanel {
    background: #141d2b;
    border: 1px solid #223046;
    border-radius: 14px;
}
QFrame#PackCard {
    background: #182233;
    border: 1px solid #28384f;
    border-radius: 14px;
}
QFrame#PackCard:hover {
    background: #1b283b;
    border-color: #3a506c;
}
QFrame#PackCard[selected="true"] {
    background: #1d2b40;
    border: 1px solid #e6aa4f;
}
QFrame#EmptyState {
    background: #131c29;
    border: 1px dashed #2c3f57;
    border-radius: 16px;
}
QListWidget {
    background: #111a27;
    border: 1px solid #26364c;
    border-radius: 9px;
    outline: none;
    padding: 4px;
}
QListWidget::item {
    padding: 6px 8px;
    border-radius: 6px;
    color: #c9d6e7;
}
QListWidget::item:hover {
    background: #1c2a3c;
}
QListWidget::item:selected {
    background: #263951;
    color: #ffe1ad;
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
    color: #aebdd0;
    margin: 2px 0;
}
QListWidget#FilterList::item:hover {
    background: #1c2a3c;
    color: #eff5fc;
}
QListWidget#FilterList::item:selected {
    background: #263951;
    color: #ffe1ad;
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
    background: #2f4057;
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #415977;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QPlainTextEdit {
    background: #0e1520;
    color: #a9bbd0;
    border: 1px solid #223046;
    border-radius: 9px;
    selection-background-color: #2d4a64;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 8.5pt;
}
QSplitter::handle {
    background: #1e2a3b;
}
QStatusBar {
    background: #0e141e;
    border-top: 1px solid #1d2a3c;
    color: #8fa1b7;
}
QStatusBar QLabel {
    color: #8fa1b7;
    font-size: 9pt;
}
QProgressBar {
    background: #1a2636;
    border: none;
    border-radius: 4px;
    height: 6px;
    max-height: 6px;
}
QProgressBar::chunk {
    background: #eab05a;
    border-radius: 4px;
}
QFrame#LinkProgressPanel {
    background: #142132;
    border: 1px solid #2b425a;
    border-radius: 12px;
}
QLabel#LinkProgressLabel {
    color: #e3eefb;
    font-weight: 600;
}
QLabel#LinkProgressPercent {
    color: #f0b35d;
    font-weight: 700;
}
QLabel#LinkProgressDetail {
    color: #7f93ac;
    font-size: 9pt;
}
QProgressBar#LinkProgressBar {
    background: #0f1926;
    border: 1px solid #23344a;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
}
QProgressBar#LinkProgressBar::chunk {
    background: #eab05d;
    border-radius: 5px;
}
QDialog {
    background: #101722;
}
QCheckBox {
    color: #c9d6e7;
    spacing: 8px;
}
QGroupBox {
    border: 1px solid #233348;
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 12px;
    color: #aebdd0;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
}
QToolTip {
    background: #1a2536;
    color: #eef4fb;
    border: 1px solid #405570;
    padding: 5px;
}
"""


def make_app_icon() -> QIcon:
    pixmap = QPixmap(256, 256)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(10, 10, 236, 236)

    gradient = QLinearGradient(QPointF(30, 20), QPointF(220, 236))
    gradient.setColorAt(0.0, QColor("#1e4d63"))
    gradient.setColorAt(0.55, QColor("#152c40"))
    gradient.setColorAt(1.0, QColor("#0f1a29"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(rect, 54, 54)

    # Scope body.
    painter.setBrush(QColor(15, 27, 42, 210))
    painter.setPen(QPen(QColor("#62d6d1"), 7))
    painter.drawEllipse(QRectF(60, 60, 136, 136))
    painter.setPen(QPen(QColor("#f0b35d"), 8))
    painter.drawLine(QPointF(128, 68), QPointF(128, 102))
    painter.drawLine(QPointF(128, 154), QPointF(128, 188))
    painter.drawLine(QPointF(68, 128), QPointF(102, 128))
    painter.drawLine(QPointF(154, 128), QPointF(188, 128))

    # Target dot.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#f05d67"))
    painter.drawEllipse(QRectF(117, 117, 22, 22))
    painter.setPen(QPen(QColor(255, 255, 255, 90), 3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QRectF(108, 108, 40, 40))
    painter.end()
    return QIcon(pixmap)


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
