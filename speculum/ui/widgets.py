"""Reusable widgets and dialogs for the preservation launcher."""

from __future__ import annotations

import copy
import hashlib
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from speculum.launcher_settings import LauncherConfig
from speculum.link_runner import LinkLaunchError, normalize_link
from speculum.pack_library import PackInfo
from speculum.pack_runner import read_log_tail
from speculum.ui.theme import AVATAR_COLORS, make_app_icon, make_svg_icon


def format_bytes(size: int) -> str:
    value = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def format_datetime(value: str, fallback_timestamp: float | None = None) -> str:
    if value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime(
                "%Y-%m-%d %H:%M"
            )
        except ValueError:
            return value[:16].replace("T", " ")
    if fallback_timestamp is not None:
        return datetime.fromtimestamp(fallback_timestamp).strftime("%Y-%m-%d %H:%M")
    return "—"


def badge(text: str, kind: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("badge", kind)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return label


def avatar_pixmap(name: str, size: int = 58) -> QPixmap:
    digest = hashlib.sha1(name.encode("utf-8", errors="ignore")).digest()
    dark, bright = AVATAR_COLORS[digest[0] % len(AVATAR_COLORS)]
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size * 2, size * 2)
    gradient.setColorAt(0.0, QColor(bright))
    gradient.setColorAt(1.0, QColor(dark))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(0, 0, size * 2, size * 2, 28, 28)
    painter.setPen(QColor(255, 255, 255, 235))
    font = QFont("Microsoft YaHei UI", 22)
    font.setBold(True)
    painter.setFont(font)
    initial = next((char.upper() for char in name.strip() if char.isalnum()), "?")
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, initial)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap


class ElidedLabel(QLabel):
    """Single-line label that elides to its actual layout width."""

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        mode: Qt.TextElideMode = Qt.TextElideMode.ElideRight,
    ):
        super().__init__(parent)
        self._full_text = ""
        self._mode = mode
        self.setWordWrap(False)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt API
        self._full_text = text
        self._refresh()

    def fullText(self) -> str:
        return self._full_text

    def _refresh(self) -> None:
        width = max(0, self.width() - 1)
        elided = self.fontMetrics().elidedText(self._full_text, self._mode, width)
        super().setText(elided)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._refresh()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().minimumSizeHint()
        return QSize(0, hint.height())


class PackCard(QFrame):
    selected = Signal(object)
    launch_requested = Signal(object)

    def __init__(self, pack: PackInfo, parent: QWidget | None = None):
        super().__init__(parent)
        self.pack = pack
        self.setObjectName("PackCard")
        self.setProperty("selected", "false")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(118)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)

        avatar = QLabel()
        avatar.setFixedSize(56, 56)
        avatar.setPixmap(avatar_pixmap(pack.name, 56))
        avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        column = QVBoxLayout()
        column.setSpacing(6)

        title = ElidedLabel(pack.name)
        title.setObjectName("CardTitle")
        title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        title.setToolTip(pack.name)
        column.addWidget(title)

        meta_text = (
            f"{format_datetime(pack.created_local, pack.archive_mtime)}  ·  "
            f"{format_bytes(pack.archive_size)}  ·  {pack.archive_name}"
        )
        meta = ElidedLabel(meta_text)
        meta.setObjectName("CardMeta")
        meta.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        meta.setToolTip(meta_text)
        column.addWidget(meta)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(7)
        kind = pack.launch_mode if pack.launch_mode in ("runtime", "swf", "choose", "none") else "none"
        badge_row.addWidget(badge(pack.launch_label, kind))
        if pack.injection_bundled:
            badge_row.addWidget(badge("Python 动态注入", "injection"))
        badge_row.addWidget(badge(f"SWF × {pack.swf_count}", "neutral"))
        if pack.error:
            badge_row.addWidget(badge("启动配置异常", "invalid"))
        elif pack.verified:
            badge_row.addWidget(badge("已验证", "verified"))
        else:
            badge_row.addWidget(badge("未校验", "unverified"))
        badge_row.addStretch(1)
        column.addLayout(badge_row)

        extra = pack.note or pack.source_url
        if extra:
            note = QLabel(extra)
            note.setObjectName("CardNote")
            note.setWordWrap(True)
            note.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            note.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            note.setToolTip(extra)
            column.addWidget(note)

        layout.addLayout(column, 1)

        self.launch_button = QPushButton("启动")
        self.launch_button.setObjectName("CardLaunchButton")
        self.launch_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.launch_button.setFixedSize(92, 36)
        self.launch_button.setIcon(make_svg_icon("play", "#15161e"))
        self.launch_button.setIconSize(QSize(16, 16))
        self.launch_button.setEnabled(pack.launch_mode != "none" and not pack.error)
        self.launch_button.setToolTip(
            "从归档校验、解包并启动游戏"
            if pack.launch_mode != "none"
            else "包内没有可启动的 SWF"
        )
        self.launch_button.clicked.connect(self._on_launch_clicked)
        layout.addWidget(self.launch_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def _on_launch_clicked(self) -> None:
        self.selected.emit(self.pack)
        self.launch_requested.emit(self.pack)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.pack)
        super().mousePressEvent(event)

    def set_selected(self, value: bool) -> None:
        self.setProperty("selected", "true" if value else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_busy(self, busy: bool) -> None:
        self.launch_button.setEnabled(
            not busy and self.pack.launch_mode != "none" and not self.pack.error
        )


class DetailsPanel(QFrame):
    launch_requested = Signal(object)
    verify_requested = Signal(object)
    open_folder_requested = Signal(object)
    clear_cache_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsPanel")
        self.pack: PackInfo | None = None
        self._busy = False
        self._running = False
        self._has_cache = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(0)

        self.empty = QWidget()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setContentsMargins(10, 24, 10, 24)
        empty_layout.setSpacing(12)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addStretch(1)
        empty_icon = QLabel()
        empty_icon.setPixmap(make_app_icon().pixmap(76, 76))
        empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(
            empty_icon, 0, Qt.AlignmentFlag.AlignHCenter
        )
        empty_title = QLabel("还没有选中收藏包")
        empty_title.setObjectName("EmptyTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_body = QLabel("从中间的收藏列表选择一个游戏\n查看详情、校验或启动。")
        empty_body.setObjectName("EmptyBody")
        empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_body.setWordWrap(True)
        empty_layout.addWidget(empty_body)
        empty_layout.addStretch(1)
        outer.addWidget(self.empty, 1)

        self.body = QWidget()
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        self.title = QLabel("还没有选中收藏包")
        self.title.setObjectName("SectionTitle")
        self.title.setWordWrap(True)
        layout.addWidget(self.title)

        self.subtitle = QLabel("从中间的收藏列表选择一个游戏，查看详情并启动。")
        self.subtitle.setObjectName("MutedLabel")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        self.badge_row = QHBoxLayout()
        self.badge_row.setSpacing(7)
        layout.addLayout(self.badge_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        self.values: dict[str, QLabel] = {}
        rows = [
            ("打包时间", "created"),
            ("归档文件", "archive"),
            ("游戏内容", "content"),
            ("动态注入", "injection"),
            ("启动方式", "mode"),
            ("校验状态", "verified"),
            ("来源", "source"),
            ("备注", "note"),
            ("归档路径", "path"),
        ]
        for row, (label_text, key) in enumerate(rows):
            label = QLabel(label_text)
            label.setObjectName("FieldLabel")
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            value = QLabel("—")
            value.setObjectName("FieldValue")
            value.setWordWrap(True)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(label, row, 0)
            grid.addWidget(value, row, 1)
            self.values[key] = value
        layout.addLayout(grid)

        button_grid = QGridLayout()
        button_grid.setSpacing(8)
        self.launch_button = QPushButton("启动")
        self.launch_button.setObjectName("PrimaryButton")
        self.launch_button.setMinimumHeight(40)
        self.launch_button.setIcon(make_svg_icon("play", "#15161e"))
        self.launch_button.setIconSize(QSize(16, 16))
        self.launch_button.clicked.connect(self._launch)
        button_grid.addWidget(self.launch_button, 0, 0, 1, 2)

        self.verify_button = QPushButton("重新校验")
        self.verify_button.setObjectName("ToolbarButton")
        self.verify_button.setIcon(make_svg_icon("shield-check", "#a9b1d6"))
        self.verify_button.setIconSize(QSize(16, 16))
        self.verify_button.clicked.connect(self._verify)
        button_grid.addWidget(self.verify_button, 1, 0)

        self.open_button = QPushButton("打开位置")
        self.open_button.setObjectName("ToolbarButton")
        self.open_button.setIcon(make_svg_icon("folder-open", "#a9b1d6"))
        self.open_button.setIconSize(QSize(16, 16))
        self.open_button.clicked.connect(self._open_folder)
        button_grid.addWidget(self.open_button, 1, 1)

        self.clear_button = QPushButton("清理缓存")
        self.clear_button.setObjectName("ToolbarButton")
        self.clear_button.setIcon(make_svg_icon("trash", "#a9b1d6"))
        self.clear_button.setIconSize(QSize(16, 16))
        self.clear_button.clicked.connect(self._clear)
        button_grid.addWidget(self.clear_button, 2, 0, 1, 2)
        layout.addLayout(button_grid)

        self.log_title = QLabel("最近启动日志")
        self.log_title.setObjectName("MutedLabel")
        layout.addWidget(self.log_title)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(150)
        self.log_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.log_box)
        layout.addStretch(1)
        outer.addWidget(self.body, 1)
        self.set_pack(None)

    def _clear_badges(self) -> None:
        while self.badge_row.count():
            item = self.badge_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _add_badges(self, items: list[tuple[str, str]]) -> None:
        self._clear_badges()
        for text, kind in items:
            self.badge_row.addWidget(badge(text, kind))
        self.badge_row.addStretch(1)

    def set_pack(
        self,
        pack: PackInfo | None,
        cache_dir: Path | None = None,
        running: bool = False,
    ) -> None:
        self.pack = pack
        self._running = running
        if pack is None:
            self.empty.setVisible(True)
            self.body.setVisible(False)
            self.title.setText("还没有选中收藏包")
            self.subtitle.setText("从中间的收藏列表选择一个游戏，查看详情并启动。")
            self._begin_badges()
            for value in self.values.values():
                value.setText("—")
            self._has_cache = False
            self.log_box.clear()
            self.log_box.setVisible(False)
            self.log_title.setVisible(False)
            self._update_buttons()
            return

        self.empty.setVisible(False)
        self.body.setVisible(True)
        self.title.setText(pack.name)
        self.subtitle.setText(f"{pack.archive_name}  ·  {format_bytes(pack.archive_size)}")
        self._add_badges(
            [
                (pack.launch_label, pack.launch_mode if pack.launch_mode in ("runtime", "swf", "choose", "none") else "none"),
                (
                    "Python 动态注入" if pack.injection_bundled else "无动态注入",
                    "injection" if pack.injection_bundled else "neutral",
                ),
                (
                    "已验证" if pack.verified else ("配置异常" if pack.error else "未校验"),
                    "verified" if pack.verified else ("invalid" if pack.error else "unverified"),
                ),
            ]
        )
        self.values["created"].setText(format_datetime(pack.created_local, pack.archive_mtime))
        self.values["archive"].setText(pack.archive_name)
        self.values["content"].setText(
            f"{pack.game_files} 个游戏文件，{pack.swf_count} 个 SWF"
        )
        self.values["injection"].setText(
            f"{pack.injection_files} 个文件 · {pack.injection_label}"
        )
        self.values["mode"].setText(pack.launch_label)
        if pack.verified:
            verified = "已验证"
            if pack.verified_at:
                verified += f"（{pack.verified_at[:19].replace('T', ' ')}）"
        elif pack.error:
            verified = "异常：" + pack.error
        else:
            verified = "未校验"
        self.values["verified"].setText(verified)
        self.values["source"].setText(
            (pack.source_url or "—").replace("/", "/\u200b")
        )
        self.values["note"].setText(pack.note or "—")
        self.values["path"].setText(
            pack.path.replace("\\", "\\\u200b").replace("/", "/\u200b")
        )

        self._has_cache = bool(cache_dir and cache_dir.is_dir())
        self.log_box.setVisible(self._has_cache)
        self.log_title.setVisible(self._has_cache)
        if self._has_cache and cache_dir is not None:
            self.log_box.setPlainText(read_log_tail(cache_dir / "launch.log"))
        else:
            self.log_box.clear()
        self._update_buttons()

    def _begin_badges(self) -> None:
        self._clear_badges()
        self.badge_row.addStretch(1)

    def _update_buttons(self) -> None:
        has = self.pack is not None and not self._busy
        self.launch_button.setVisible(self.pack is not None)
        self.verify_button.setVisible(self.pack is not None)
        self.open_button.setVisible(self.pack is not None)
        self.clear_button.setVisible(self.pack is not None)
        if self.pack is None:
            return
        self.launch_button.setEnabled(
            has and self.pack.launch_mode != "none" and not self.pack.error and not self._running
        )
        self.launch_button.setText("运行中" if self._running else "启动")
        self.verify_button.setEnabled(has and not self._running)
        self.open_button.setEnabled(has)
        self.clear_button.setEnabled(has and self._has_cache and not self._running)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._update_buttons()

    def _launch(self) -> None:
        if self.pack is not None:
            self.launch_requested.emit(self.pack)

    def _verify(self) -> None:
        if self.pack is not None:
            self.verify_requested.emit(self.pack)

    def _open_folder(self) -> None:
        if self.pack is not None:
            self.open_folder_requested.emit(self.pack)

    def _clear(self) -> None:
        if self.pack is not None:
            self.clear_cache_requested.emit(self.pack)


class SettingsDialog(QDialog):
    def __init__(self, config: LauncherConfig, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("启动器设置")
        self.setModal(True)
        self.resize(680, 610)
        self._config = copy.deepcopy(config)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 20)
        layout.setSpacing(14)

        title = QLabel("启动器设置")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)

        self.flash_edit = QLineEdit(config.flash_player_path)
        self.flash_edit.setPlaceholderText("tools\\flashplayer_32_sa.exe")
        form.addRow("Flash Player", self._browse_row(self.flash_edit, file_mode=True))

        self.cache_edit = QLineEdit(config.runtime_cache_dir)
        form.addRow("运行时缓存", self._browse_row(self.cache_edit, file_mode=False))

        self.flex_edit = QLineEdit(config.flex_path)
        self.flex_edit.setPlaceholderText("通过链接启动首次初始化时需要")
        form.addRow("Flex SDK", self._browse_row(self.flex_edit, file_mode=False))

        self.playerglobal_edit = QLineEdit(config.playerglobal_home)
        self.playerglobal_edit.setPlaceholderText("可选，playerglobal.swc 所在目录")
        form.addRow("PLAYERGLOBAL_HOME", self._browse_row(self.playerglobal_edit, file_mode=False))
        layout.addLayout(form)

        section = QLabel("收藏库目录")
        section.setObjectName("MutedLabel")
        layout.addWidget(section)
        self.dir_list = QListWidget()
        self.dir_list.setMinimumHeight(130)
        for value in config.library_dirs:
            self.dir_list.addItem(value)
        layout.addWidget(self.dir_list, 1)

        dir_buttons = QHBoxLayout()
        add_button = QPushButton("添加目录")
        add_button.setObjectName("ToolbarButton")
        add_button.clicked.connect(self._add_directory)
        remove_button = QPushButton("移除选中")
        remove_button.setObjectName("ToolbarButton")
        remove_button.clicked.connect(self._remove_directory)
        dir_buttons.addWidget(add_button)
        dir_buttons.addWidget(remove_button)
        dir_buttons.addStretch(1)
        layout.addLayout(dir_buttons)

        hint = QLabel(
            "压缩包和运行时缓存是分开的；启动器不会写入 out\\ 或修改 ZIP。"
            "通过链接启动的初始化环境也放在运行时缓存下。"
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_row(self, edit: QLineEdit, *, file_mode: bool) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(edit, 1)
        button = QPushButton("浏览…")
        button.setObjectName("ToolbarButton")
        button.setFixedWidth(76)
        button.clicked.connect(
            lambda _=False, target=edit, is_file=file_mode: self._browse(target, is_file)
        )
        row.addWidget(button)
        return widget

    def _browse(self, edit: QLineEdit, file_mode: bool) -> None:
        current = edit.text().strip()
        start = current if Path(current).exists() else ""
        if file_mode:
            chosen, _ = QFileDialog.getOpenFileName(
                self, "选择文件", start, "Flash Player (*.exe);;所有文件 (*.*)"
            )
        else:
            chosen = QFileDialog.getExistingDirectory(self, "选择目录", start)
        if chosen:
            edit.setText(chosen)

    def _add_directory(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "添加收藏库目录")
        if not chosen:
            return
        existing = [
            self.dir_list.item(index).text() for index in range(self.dir_list.count())
        ]
        if chosen not in existing:
            self.dir_list.addItem(chosen)

    def _remove_directory(self) -> None:
        row = self.dir_list.currentRow()
        if row >= 0:
            self.dir_list.takeItem(row)

    def _on_save(self) -> None:
        dirs = [
            self.dir_list.item(index).text() for index in range(self.dir_list.count())
        ]
        if not dirs:
            QMessageBox.warning(self, "设置", "至少需要保留一个收藏库目录。")
            return
        cache = self.cache_edit.text().strip()
        if not cache:
            QMessageBox.warning(self, "设置", "运行时缓存目录不能为空。")
            return
        self._config.library_dirs = dirs
        self._config.runtime_cache_dir = str(Path(cache).expanduser())
        self._config.flash_player_path = self.flash_edit.text().strip()
        self._config.flex_path = self.flex_edit.text().strip()
        self._config.playerglobal_home = self.playerglobal_edit.text().strip()
        self.accept()

    def config(self) -> LauncherConfig:
        return self._config


class LinkLaunchDialog(QDialog):
    """Ask for a game page URL and start the original dynamic init pipeline."""

    def __init__(self, last_url: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("通过链接启动")
        self.setModal(True)
        self.resize(680, 390)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        title = QLabel("通过链接启动")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        intro = QLabel(
            "粘贴 4399 游戏页面链接。启动器会在独立的缓存工作区里调用项目原有的"
            " Python/SWFUtil 动态注入流程：解析页面 → 下载 SWF → 构建拦截器/loader → "
            "注入 → 启动本地代理和 Flash Player。"
        )
        intro.setObjectName("MutedLabel")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        label = QLabel("游戏页面链接")
        layout.addWidget(label)

        self.url_edit = QLineEdit(last_url)
        self.url_edit.setPlaceholderText("https://www.4399.com/flash/130396.htm")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.setMinimumHeight(42)
        layout.addWidget(self.url_edit)

        self.refresh_check = QCheckBox("重新下载并初始化（不勾选则复用该链接已准备好的环境）")
        self.refresh_check.setChecked(False)
        layout.addWidget(self.refresh_check)

        hint = QLabel(
            "初始化环境保存在 runtime_cache\\links\\ 下，不会写入项目 out\\，"
            "也不会修改或生成收藏包。\n"
            "首次初始化需要网络连接、Java、Flex SDK 和 Playwright Chromium，"
            "构建拦截器可能需要一点时间；成功后再启动同一链接会直接复用缓存。"
        )
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_button.setText("启动游戏")
        ok_button.setObjectName("PrimaryButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.url_edit.returnPressed.connect(self._on_accept)

    def _on_accept(self) -> None:
        try:
            url = normalize_link(self.url_edit.text())
        except LinkLaunchError as exc:
            QMessageBox.warning(self, "链接格式不正确", str(exc))
            self.url_edit.setFocus()
            self.url_edit.selectAll()
            return
        self.url_edit.setText(url)
        self.accept()

    def url(self) -> str:
        return normalize_link(self.url_edit.text())

    def refresh_requested(self) -> bool:
        return self.refresh_check.isChecked()


class EntryPickDialog(QDialog):
    def __init__(
        self,
        entries: list[str],
        current: str | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("选择启动入口")
        self.setModal(True)
        self.resize(560, 390)
        self.selected_entry = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 20)
        layout.setSpacing(12)
        title = QLabel("这个收藏包里有多个 SWF")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)
        description = QLabel("请选择要启动的入口。选择会记住，下次点击启动不再询问。")
        description.setObjectName("MutedLabel")
        description.setWordWrap(True)
        layout.addWidget(description)

        self.list = QListWidget()
        for entry in entries:
            item = QListWidgetItem(entry)
            self.list.addItem(item)
            if entry == current:
                self.list.setCurrentItem(item)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _item: self._accept())
        layout.addWidget(self.list, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("使用这个入口")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.selected_entry = item.text()
        self.accept()
