"""Tokyo Night theme and vector icon helpers."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QWidget


ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"
ACCENT = "#7aa2f7"
ACCENT_STRONG = "#7dcfff"
AVATAR_COLORS = [
    ("#1f3350", "#7aa2f7"),
    ("#2d2550", "#bb9af7"),
    ("#173f45", "#73daca"),
    ("#263f26", "#9ece6a"),
    ("#3f2030", "#f7768e"),
    ("#1d3e4d", "#7dcfff"),
]


QSS = """
QWidget {
    color: #c0caf5;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 10pt;
}
QWidget#Root {
    background: #16161e;
}
QMainWindow {
    background: #16161e;
}
QFrame#TopBar {
    background: #16161e;
    border-bottom: 1px solid #292e42;
}
QLabel#AppTitle {
    color: #c0caf5;
    font-size: 17pt;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#AppSubtitle {
    color: #737aa2;
    font-size: 9pt;
}
QLabel#SectionTitle {
    color: #c0caf5;
    font-size: 12pt;
    font-weight: 600;
}
QLabel#MutedLabel {
    color: #737aa2;
    font-size: 9pt;
}
QLabel#CountLabel {
    color: #a9b1d6;
    background: #1f2335;
    border: 1px solid #292e42;
    border-radius: 11px;
    padding: 2px 9px;
    font-size: 9pt;
}
QLabel#CardTitle {
    color: #c0caf5;
    font-size: 13pt;
    font-weight: 700;
    background: transparent;
}
QLabel#CardMeta {
    color: #737aa2;
    font-size: 9pt;
}
QLabel#CardNote {
    color: #a9b1d6;
    font-size: 9pt;
}
QLabel#FieldLabel {
    color: #737aa2;
    font-size: 9pt;
}
QLabel#FieldValue {
    color: #c0caf5;
    font-size: 10pt;
}
QLabel#EmptyTitle {
    color: #c0caf5;
    font-size: 14pt;
    font-weight: 600;
}
QLabel#EmptyBody {
    color: #737aa2;
    font-size: 10pt;
}
QLabel[badge] {
    border-radius: 7px;
    padding: 3px 8px;
    font-size: 8.5pt;
}
QLabel[badge="runtime"] {
    background: #1f3328;
    color: #9ece6a;
}
QLabel[badge="swf"] {
    background: #1c2a44;
    color: #7dcfff;
}
QLabel[badge="choose"] {
    background: #2b2542;
    color: #bb9af7;
}
QLabel[badge="none"] {
    background: #292e42;
    color: #a9b1d6;
}
QLabel[badge="injection"] {
    background: #262a44;
    color: #bb9af7;
}
QLabel[badge="verified"] {
    background: #1f3328;
    color: #9ece6a;
}
QLabel[badge="unverified"] {
    background: #2f2a4d;
    color: #bb9af7;
}
QLabel[badge="invalid"] {
    background: #3a1f2b;
    color: #f7768e;
}
QLabel[badge="neutral"] {
    background: #292e42;
    color: #a9b1d6;
}
QLineEdit, QComboBox {
    background: #1a1b26;
    color: #c0caf5;
    border: 1px solid #292e42;
    border-radius: 9px;
    padding: 8px 11px;
    selection-background-color: #3d59a1;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #7aa2f7;
}
QLineEdit#SearchBox {
    background: #1a1b26;
    border-radius: 11px;
    padding-left: 14px;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background: #1a1b26;
    border: 1px solid #292e42;
    selection-background-color: #283457;
    outline: none;
}
QPushButton {
    background: #1f2335;
    color: #c0caf5;
    border: 1px solid #292e42;
    border-radius: 9px;
    padding: 8px 14px;
    text-align: center;
}
QPushButton:hover {
    background: #292e42;
    border-color: #3d59a1;
}
QPushButton:pressed {
    background: #1a1b26;
}
QPushButton:disabled {
    color: #565f89;
    background: #16161e;
    border-color: #292e42;
}
QPushButton#PrimaryButton {
    background: #7aa2f7;
    color: #15161e;
    border: 1px solid #8db0ff;
    font-weight: 700;
}
QPushButton#PrimaryButton:hover {
    background: #89b0fb;
}
QPushButton#PrimaryButton:pressed {
    background: #6183bb;
}
QPushButton#CardLaunchButton {
    background: #7aa2f7;
    color: #15161e;
    border: 1px solid #8db0ff;
    font-weight: 700;
    padding: 8px 18px;
    border-radius: 10px;
}
QPushButton#CardLaunchButton:hover {
    background: #89b0fb;
}
QPushButton#CardLaunchButton:disabled {
    background: #292e42;
    color: #565f89;
    border-color: #292e42;
}
QPushButton#ToolbarButton {
    background: #1a1b26;
    border-color: #292e42;
    padding: 8px 12px;
}
QPushButton#ToolbarButton:hover {
    background: #292e42;
}
QPushButton#LinkButton {
    background: #1f2335;
    border-color: #3d59a1;
    color: #7dcfff;
    font-weight: 600;
}
QPushButton#LinkButton:hover {
    background: #24283b;
    border-color: #7aa2f7;
}
QPushButton#LinkButton:pressed {
    background: #1a1b26;
}
QPushButton#LinkButton:disabled {
    background: #16161e;
    border-color: #292e42;
    color: #565f89;
}
QPushButton#StopButton {
    background: #4a272f;
    border-color: #7a3344;
    color: #f7768e;
}
QPushButton#StopButton:hover {
    background: #5a2f38;
}
QFrame#SideCard, QFrame#DetailsPanel {
    background: #1a1b26;
    border: 1px solid #292e42;
    border-radius: 14px;
}
QFrame#PackCard {
    background: #1a1b26;
    border: 1px solid #292e42;
    border-radius: 14px;
}
QFrame#PackCard:hover {
    background: #1f2335;
    border-color: #3d59a1;
}
QFrame#PackCard[selected="true"] {
    background: #24283b;
    border: 1px solid #7aa2f7;
}
QFrame#EmptyState {
    background: #16161e;
    border: 1px dashed #3b4261;
    border-radius: 16px;
}
QListWidget {
    background: #16161e;
    border: 1px solid #292e42;
    border-radius: 9px;
    outline: none;
    padding: 4px;
}
QListWidget::item {
    padding: 6px 8px;
    border-radius: 6px;
    color: #c0caf5;
}
QListWidget::item:hover {
    background: #1f2335;
}
QListWidget::item:selected {
    background: #283457;
    color: #c0caf5;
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
    color: #a9b1d6;
    margin: 2px 0;
}
QListWidget#FilterList::item:hover {
    background: #1f2335;
    color: #c0caf5;
}
QListWidget#FilterList::item:selected {
    background: #283457;
    color: #c0caf5;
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
    background: #3b4261;
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #565f89;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QPlainTextEdit {
    background: #16161e;
    color: #a9b1d6;
    border: 1px solid #292e42;
    border-radius: 9px;
    selection-background-color: #3d59a1;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 8.5pt;
}
QSplitter::handle {
    background: #292e42;
}
QStatusBar {
    background: #16161e;
    border-top: 1px solid #292e42;
    color: #737aa2;
}
QStatusBar QLabel {
    color: #737aa2;
    font-size: 9pt;
}
QProgressBar {
    background: #292e42;
    border: none;
    border-radius: 4px;
    height: 6px;
    max-height: 6px;
}
QProgressBar::chunk {
    background: #7aa2f7;
    border-radius: 4px;
}
QFrame#LinkProgressPanel {
    background: #1a1b26;
    border: 1px solid #3d59a1;
    border-radius: 12px;
}
QLabel#LinkProgressLabel {
    color: #c0caf5;
    font-weight: 600;
}
QLabel#LinkProgressPercent {
    color: #7dcfff;
    font-weight: 700;
}
QLabel#LinkProgressDetail {
    color: #737aa2;
    font-size: 9pt;
}
QProgressBar#LinkProgressBar {
    background: #16161e;
    border: 1px solid #292e42;
    border-radius: 5px;
    min-height: 10px;
    max-height: 10px;
}
QProgressBar#LinkProgressBar::chunk {
    background: #7aa2f7;
    border-radius: 5px;
}
QDialog {
    background: #16161e;
}
QCheckBox {
    color: #c0caf5;
    spacing: 8px;
}
QGroupBox {
    border: 1px solid #292e42;
    border-radius: 10px;
    margin-top: 12px;
    padding-top: 12px;
    color: #a9b1d6;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
}
QToolTip {
    background: #1f2335;
    color: #c0caf5;
    border: 1px solid #3d59a1;
    padding: 5px;
}
"""


def make_svg_icon(
    name: str,
    color: str | None = None,
    *,
    sizes: tuple[int, ...] = (16, 20, 24, 32, 40, 48, 64, 96, 128),
) -> QIcon:
    """Render a vector SVG asset into a multi-size QIcon.

    SVG files can use ``currentColor``; pass ``color`` to tint them for a
    particular control while keeping the original vector source untouched.
    """
    path = ICON_DIR / f"{name}.svg"
    text = path.read_text(encoding="utf-8")
    if color is not None:
        text = text.replace("currentColor", color)
    renderer = QSvgRenderer(QByteArray(text.encode("utf-8")))
    if not renderer.isValid():
        return QIcon()
    icon = QIcon()
    for size in sizes:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def make_app_icon() -> QIcon:
    return make_svg_icon(
        "app-icon",
        sizes=(16, 20, 24, 32, 40, 48, 64, 96, 128, 256),
    )


def make_link_icon() -> QIcon:
    return make_svg_icon("link", "#7dcfff")


def make_search_icon() -> QIcon:
    return make_svg_icon("search", "#737aa2")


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
