"""Main window for the Speculum preservation launcher."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from speculum.launcher_settings import (
    LauncherConfig,
    index_path,
    settings_path,
)
import speculum.launcher_settings as launcher_settings
from speculum.link_pack import LinkPacker
from speculum.link_runner import LinkRunner, LinkSession, link_name
from speculum.pack_library import PackCatalog, PackInfo
from speculum.pack_runner import LaunchSession, PackRunner, read_log_tail
from speculum.ui.theme import (
    make_app_icon,
    make_link_icon,
    make_search_icon,
    make_svg_icon,
)
from speculum.ui.widgets import (
    DetailsPanel,
    EntryPickDialog,
    LinkLaunchDialog,
    PackCard,
    SettingsDialog,
    format_bytes,
    format_datetime,
)
from speculum.ui.workers import (
    LaunchWorker,
    LinkLaunchWorker,
    LinkPackWorker,
    ScanWorker,
    VerifyWorker,
)


FILTERS = [
    ("all", "全部收藏"),
    ("runtime", "动态注入启动"),
    ("swf", "直接启动 SWF"),
    ("choose", "需要选择 SWF"),
    ("unverified", "未校验"),
]


class MainWindow(QMainWindow):
    def __init__(
        self,
        config: LauncherConfig | None = None,
        link_runner: LinkRunner | None = None,
        link_packer: LinkPacker | None = None,
    ):
        super().__init__()
        self.config = config or LauncherConfig.load()
        self.catalog = PackCatalog(index_path())
        self.runner = PackRunner(self.config)
        self.link_runner = link_runner or LinkRunner(self.config)
        self.link_packer = link_packer or LinkPacker()
        self.packs: list[PackInfo] = []
        self._scan_errors: list[tuple[str, str]] = []
        self._visible_packs: list[PackInfo] = []
        self._selected_path = ""
        self._filter_key = "all"
        self._cards: dict[str, PackCard] = {}
        self._session: LaunchSession | None = None
        self._link_session: LinkSession | None = None
        self._last_session: LaunchSession | None = None
        self._scan_thread: ScanWorker | None = None
        self._verify_thread: VerifyWorker | None = None
        self._launch_thread: LaunchWorker | None = None
        self._link_thread: LinkLaunchWorker | None = None
        self._pack_thread: LinkPackWorker | None = None
        self._auto_pack_refresh = False
        self._auto_pack_notice = ""
        self._pending_select_pack = ""
        self._pending_select_name = ""
        self._filter_items: dict[str, QListWidgetItem] = {}
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(500)
        self._poll_timer.timeout.connect(self._poll_session)

        self.setWindowTitle("Speculum 4399 · 游戏收藏启动器")
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(1160, 700)
        screen = QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            self.resize(
                min(1360, max(1160, available.width() - 40)),
                min(840, max(700, available.height() - 60)),
            )
        else:
            self.resize(1360, 840)

        self._build_ui()
        self._update_filter_counts()
        self._update_busy_ui()
        QTimer.singleShot(0, self.start_scan)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_topbar())

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_center())
        splitter.addWidget(self._build_details())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([212, 800, 344])
        outer.addWidget(splitter, 1)

        status = QStatusBar()
        status.setSizeGripEnabled(False)
        self.setStatusBar(status)
        self.status_label = QLabel("准备就绪")
        self.status_label.setMinimumWidth(150)
        status.addWidget(self.status_label, 1)
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setFixedWidth(140)
        self.busy_bar.setVisible(False)
        status.addPermanentWidget(self.busy_bar)
        self.running_label = QLabel("")
        self.running_label.setStyleSheet("color: #7dcfff; font-weight: 600;")
        status.addPermanentWidget(self.running_label)
        self.stop_button = QPushButton("停止游戏")
        self.stop_button.setObjectName("StopButton")
        self.stop_button.setIcon(make_svg_icon("square", "#f7768e"))
        self.stop_button.setIconSize(QSize(14, 14))
        self.stop_button.setVisible(False)
        self.stop_button.clicked.connect(self.stop_game)
        status.addPermanentWidget(self.stop_button)

        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.activated.connect(self.search_edit.setFocus)

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(24, 14, 24, 14)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(make_app_icon().pixmap(44, 44))
        logo.setFixedSize(44, 44)
        layout.addWidget(logo)

        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("SPECULUM 收藏启动器")
        title.setObjectName("AppTitle")
        subtitle = QLabel("4399 SWF 收藏 · 动态注入运行时 · 一键启动")
        subtitle.setObjectName("AppSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        layout.addLayout(titles)
        layout.addStretch(1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SearchBox")
        self.search_edit.setPlaceholderText("搜索游戏、备注、来源、文件名…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(300)
        self.search_edit.setFixedHeight(38)
        self.search_edit.addAction(
            make_search_icon(), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search_edit.textChanged.connect(self._apply_filters)
        layout.addWidget(self.search_edit)

        self.sort_combo = QComboBox()
        self.sort_combo.addItem("按打包时间", "recent")
        self.sort_combo.addItem("按名称", "name")
        self.sort_combo.addItem("按体积", "size")
        self.sort_combo.setFixedWidth(116)
        self.sort_combo.setFixedHeight(38)
        self.sort_combo.currentIndexChanged.connect(self._apply_filters)
        layout.addWidget(self.sort_combo)

        self.scan_button = QPushButton("重新扫描")
        self.scan_button.setObjectName("ToolbarButton")
        self.scan_button.setIcon(make_svg_icon("refresh-cw", "#a9b1d6"))
        self.scan_button.setIconSize(QSize(16, 16))
        self.scan_button.setFixedHeight(38)
        self.scan_button.clicked.connect(self.start_scan)
        layout.addWidget(self.scan_button)

        self.add_button = QPushButton("添加目录")
        self.add_button.setObjectName("ToolbarButton")
        self.add_button.setIcon(make_svg_icon("folder-plus", "#a9b1d6"))
        self.add_button.setIconSize(QSize(16, 16))
        self.add_button.setFixedHeight(38)
        self.add_button.clicked.connect(self.add_library_directory)
        layout.addWidget(self.add_button)

        self.settings_button = QPushButton("设置")
        self.settings_button.setObjectName("ToolbarButton")
        self.settings_button.setIcon(make_svg_icon("settings", "#a9b1d6"))
        self.settings_button.setIconSize(QSize(16, 16))
        self.settings_button.setFixedHeight(38)
        self.settings_button.clicked.connect(self.open_settings)
        layout.addWidget(self.settings_button)
        return bar

    def _build_sidebar(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("SideCard")
        panel.setMinimumWidth(204)
        panel.setMaximumWidth(240)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(12)

        title = QLabel("收藏库")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        filters = QListWidget()
        filters.setObjectName("FilterList")
        filters.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for key, label in FILTERS:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            filters.addItem(item)
            self._filter_items[key] = item
        filters.setCurrentRow(0)
        filters.currentItemChanged.connect(self._on_filter_changed)
        layout.addWidget(filters, 1)
        self.filter_list = filters

        self.sidebar_hint = QLabel()
        self.sidebar_hint.setObjectName("MutedLabel")
        self.sidebar_hint.setWordWrap(True)
        layout.addWidget(self.sidebar_hint)
        return panel

    def _build_center(self) -> QWidget:
        center = QWidget()
        center.setMinimumWidth(540)
        layout = QVBoxLayout(center)
        layout.setContentsMargins(16, 18, 14, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        title = QLabel("收藏包")
        title.setObjectName("SectionTitle")
        header.addWidget(title)
        self.count_label = QLabel()
        self.count_label.setObjectName("CountLabel")
        header.addWidget(self.count_label)
        header.addStretch(1)
        self.link_button = QPushButton("链接启动")
        self.link_button.setObjectName("LinkButton")
        self.link_button.setIcon(make_link_icon())
        self.link_button.setIconSize(QSize(17, 17))
        self.link_button.setFixedHeight(36)
        self.link_button.setToolTip(
            "输入 4399 游戏页面链接，按项目原有的 Python/SWFUtil 动态注入流程初始化并启动"
        )
        self.link_button.clicked.connect(self.launch_link)
        header.addWidget(self.link_button)
        layout.addLayout(header)

        self.link_progress_panel = QFrame()
        self.link_progress_panel.setObjectName("LinkProgressPanel")
        progress_layout = QVBoxLayout(self.link_progress_panel)
        progress_layout.setContentsMargins(14, 10, 14, 10)
        progress_layout.setSpacing(6)
        progress_top = QHBoxLayout()
        progress_top.setSpacing(10)
        self.link_progress_label = QLabel("准备通过链接启动…")
        self.link_progress_label.setObjectName("LinkProgressLabel")
        self.link_progress_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.link_progress_percent = QLabel("0%")
        self.link_progress_percent.setObjectName("LinkProgressPercent")
        progress_top.addWidget(self.link_progress_label, 1)
        progress_top.addWidget(self.link_progress_percent)
        progress_layout.addLayout(progress_top)
        self.link_progress_bar = QProgressBar()
        self.link_progress_bar.setObjectName("LinkProgressBar")
        self.link_progress_bar.setRange(0, 100)
        self.link_progress_bar.setValue(0)
        self.link_progress_bar.setTextVisible(False)
        progress_layout.addWidget(self.link_progress_bar)
        self.link_progress_detail = QLabel("")
        self.link_progress_detail.setObjectName("LinkProgressDetail")
        self.link_progress_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.link_progress_detail.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        progress_layout.addWidget(self.link_progress_detail)
        self.link_progress_panel.setVisible(False)
        layout.addWidget(self.link_progress_panel)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_host = QWidget()
        self.scroll_host.setObjectName("CardHost")
        self.cards_layout = QVBoxLayout(self.scroll_host)
        self.cards_layout.setContentsMargins(0, 0, 6, 0)
        self.cards_layout.setSpacing(12)
        self.scroll.setWidget(self.scroll_host)
        layout.addWidget(self.scroll, 1)
        return center

    def _build_details(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(320)
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 18, 0, 16)
        self.details = DetailsPanel()
        self.details.launch_requested.connect(self.launch_pack)
        self.details.verify_requested.connect(self.verify_pack)
        self.details.open_folder_requested.connect(self.open_pack_folder)
        self.details.clear_cache_requested.connect(self.clear_pack_cache)
        layout.addWidget(self.details, 1)
        scroll.setWidget(holder)
        self.details_scroll = scroll
        return scroll

    # ------------------------------------------------------------ data / filters
    def _update_filter_counts(self) -> None:
        counts = {
            "all": len(self.packs),
            "runtime": sum(1 for pack in self.packs if pack.launch_mode == "runtime"),
            "swf": sum(1 for pack in self.packs if pack.launch_mode == "swf"),
            "choose": sum(1 for pack in self.packs if pack.launch_mode == "choose"),
            "unverified": sum(1 for pack in self.packs if not pack.verified),
        }
        for key, label in FILTERS:
            item = self._filter_items.get(key)
            if item is not None:
                item.setText(f"{label}   {counts[key]}")
        library_count = len(self.config.library_dirs)
        self.sidebar_hint.setText(
            f"{library_count} 个收藏库目录\n"
            f"共 {len(self.packs)} 个包 · {sum(pack.swf_count for pack in self.packs)} 个 SWF\n"
            "在设置中可添加更多目录"
        )

    def _on_filter_changed(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is not None:
            self._filter_key = current.data(Qt.ItemDataRole.UserRole) or "all"
            self._apply_filters()

    def _apply_filters(self, *_args) -> None:
        query = self.search_edit.text().strip()
        filtered = []
        for pack in self.packs:
            if not pack.matches(query):
                continue
            if self._filter_key == "runtime" and pack.launch_mode != "runtime":
                continue
            if self._filter_key == "swf" and pack.launch_mode != "swf":
                continue
            if self._filter_key == "choose" and pack.launch_mode != "choose":
                continue
            if self._filter_key == "unverified" and pack.verified:
                continue
            filtered.append(pack)
        sort_key = self.sort_combo.currentData() or "recent"
        if sort_key == "name":
            filtered.sort(key=lambda pack: pack.name.casefold())
        elif sort_key == "size":
            filtered.sort(key=lambda pack: pack.archive_size, reverse=True)
        else:
            filtered.sort(
                key=lambda pack: (
                    pack.created_utc or "",
                    pack.created_local or "",
                    pack.name.casefold(),
                ),
                reverse=True,
            )
        self._visible_packs = filtered
        self._render_cards()
        self.count_label.setText(f"显示 {len(filtered)} / {len(self.packs)} 个")

    def _render_cards(self) -> None:
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()
        if not self._visible_packs:
            self.cards_layout.addWidget(self._build_empty_state())
            self.cards_layout.addStretch(1)
            if self._selected_path and not any(
                pack.path == self._selected_path for pack in self._visible_packs
            ):
                self._selected_path = ""
                self.details.set_pack(None)
            return
        for pack in self._visible_packs:
            card = PackCard(pack)
            card.selected.connect(self._on_pack_selected)
            card.launch_requested.connect(self.launch_pack)
            card.set_busy(self._prevent_launch())
            card.set_selected(pack.path == self._selected_path)
            self.cards_layout.addWidget(card)
            self._cards[pack.path] = card
        self.cards_layout.addStretch(1)
        if self._selected_path and self._selected_path not in self._cards:
            self._selected_path = ""
            self.details.set_pack(None)

    def _build_empty_state(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("EmptyState")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(34, 40, 34, 40)
        layout.setSpacing(12)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon = QLabel()
        icon.setPixmap(make_app_icon().pixmap(74, 74))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        title = QLabel("还没有找到收藏包")
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        directories = "\n".join(self.config.library_dirs) or "（未设置收藏目录）"
        body = QLabel(
            "把打包好的 ZIP 放进收藏目录，或点击右上角“添加目录”。\n\n"
            f"{directories}"
        )
        body.setObjectName("EmptyBody")
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(body)

        if self._scan_errors:
            error = QLabel(f"有 {len(self._scan_errors)} 个 ZIP 无法读取，详见扫描结果提示。")
            error.setStyleSheet("color: #f7768e;")
            error.setAlignment(Qt.AlignmentFlag.AlignCenter)
            error.setWordWrap(True)
            layout.addWidget(error)
        return frame

    # ---------------------------------------------------------------- scan
    def start_scan(self) -> None:
        if self._is_working():
            return
        self._set_status("正在扫描收藏目录…")
        worker = ScanWorker(self.config.library_dirs, str(index_path()))
        self._scan_thread = worker
        worker.scan_done.connect(self._on_scan_done)
        worker.finished.connect(
            lambda thread=worker: self._clear_worker("scan", thread)
        )
        worker.start()
        self._update_busy_ui()

    def _on_scan_done(self, packs, errors, catalog) -> None:
        if catalog is not None:
            self.catalog = catalog
        self.packs = list(packs)
        self._scan_errors = list(errors)
        self._update_filter_counts()
        self._apply_filters()
        notice = self._auto_pack_notice
        self._auto_pack_notice = ""
        if notice:
            self._set_status(f"{notice} · 收藏库已刷新（{len(self.packs)} 个包）")
        else:
            self._set_status(
                f"扫描完成：{len(self.packs)} 个收藏包，"
                f"{sum(pack.swf_count for pack in self.packs)} 个 SWF"
            )
        pending_select = self._pending_select_pack
        self._pending_select_pack = ""
        pending_name = self._pending_select_name
        self._pending_select_name = ""
        if pending_select and any(pack.path == pending_select for pack in self.packs):
            self._on_pack_selected_path(pending_select)
        elif pending_name:
            replacement = next(
                (pack for pack in self.packs if pack.name == pending_name), None
            )
            if replacement is not None:
                self._on_pack_selected_path(replacement.path)
            elif self._selected_path:
                self._on_pack_selected_path(self._selected_path)
        elif self._selected_path:
            self._on_pack_selected_path(self._selected_path)
        if self._scan_errors:
            lines = [f"{path}\n  {message}" for path, message in self._scan_errors[:8]]
            more = (
                f"\n… 还有 {len(self._scan_errors) - 8} 个"
                if len(self._scan_errors) > 8
                else ""
            )
            QMessageBox.warning(
                self,
                "发现无法读取的归档",
                "以下 ZIP 没有出现在收藏库中：\n\n" + "\n".join(lines) + more,
            )
        self._update_busy_ui()

    def add_library_directory(self) -> None:
        if self._is_working() or self._game_running():
            return
        chosen = QFileDialog.getExistingDirectory(self, "添加收藏库目录")
        if not chosen:
            return
        if chosen not in self.config.library_dirs:
            self.config.library_dirs.append(chosen)
            self.config.save()
            self._set_status(f"已添加收藏目录：{chosen}")
        self.start_scan()

    def open_settings(self) -> None:
        if self._is_working() or self._game_running():
            return
        dialog = SettingsDialog(self.config, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.config = dialog.config()
        self.config.save()
        self.runner = PackRunner(self.config)
        self.link_runner = LinkRunner(self.config)
        self.start_scan()

    # --------------------------------------------------------- selection/details
    def _on_pack_selected(self, pack: PackInfo) -> None:
        self._on_pack_selected_path(pack.path)

    def _on_pack_selected_path(self, path: str) -> None:
        self._selected_path = path
        for card_path, card in self._cards.items():
            card.set_selected(card_path == path)
        self._refresh_details()

    def _pack_by_path(self, path: str) -> PackInfo | None:
        for pack in self.packs:
            if pack.path == path:
                return pack
        return None

    def _cache_dir_for(self, pack: PackInfo) -> Path | None:
        digest = pack.verified_sha256 or pack.archive_sha256
        if not digest:
            return None
        return self.config.cache_root / digest

    def _refresh_details(self) -> None:
        pack = self._pack_by_path(self._selected_path)
        if pack is None:
            self.details.set_pack(None)
            return
        running = self._session is not None and self._session.pack.path == pack.path
        self.details.set_pack(pack, self._cache_dir_for(pack), running)
        self.details.set_busy(self._is_working() or self._game_running())

    # -------------------------------------------------------------- verification
    def verify_pack(self, pack: PackInfo) -> None:
        if self._is_working() or self._game_running():
            return
        self._set_status(f"正在校验：{pack.name}…")
        worker = VerifyWorker(pack, self.config)
        self._verify_thread = worker
        worker.succeeded.connect(self._on_verify_succeeded)
        worker.failed.connect(self._on_verify_failed)
        worker.finished.connect(
            lambda thread=worker: self._clear_worker("verify", thread)
        )
        worker.start()
        self._update_busy_ui()

    def _on_verify_succeeded(self, pack: PackInfo) -> None:
        if self.catalog is not None:
            self.catalog.mark_fields(pack)
        self._set_status(f"校验通过：{pack.name}")
        self._update_filter_counts()
        self._refresh_after_pack_update(pack.path)

    def _on_verify_failed(self, pack: PackInfo, message: str) -> None:
        pack.verified = False
        pack.error = message
        if self.catalog is not None:
            self.catalog.mark_fields(pack)
        self._set_status(f"校验失败：{pack.name}")
        QMessageBox.critical(
            self,
            "校验失败",
            f"{pack.name}\n\n{message}",
        )
        self._update_filter_counts()
        self._refresh_after_pack_update(pack.path)

    def _refresh_after_pack_update(self, selected_path: str | None = None) -> None:
        self._selected_path = selected_path or self._selected_path
        self._apply_filters()
        self._refresh_details()
        self._update_busy_ui()

    # ------------------------------------------------------------------- launch
    def _prevent_launch(self) -> bool:
        return self._is_working() or self._game_running()

    def _is_working(self) -> bool:
        return any(
            thread is not None
            for thread in (
                self._scan_thread,
                self._verify_thread,
                self._launch_thread,
                self._link_thread,
                self._pack_thread,
            )
        )

    def _game_running(self) -> bool:
        return (self._session is not None and self._session.running) or (
            self._link_session is not None and self._link_session.running
        )

    def _active_session_name(self) -> str:
        if self._session is not None:
            return self._session.pack.name
        if self._link_session is not None:
            return self._link_session.name
        return ""

    def launch_pack(self, pack: PackInfo) -> None:
        if self._is_working():
            return
        if self._game_running():
            QMessageBox.information(
                self, "已有游戏在运行", "请先停止当前游戏，再启动另一个收藏包。"
            )
            return
        if not Path(pack.path).is_file():
            self._selected_path = ""
            self._pending_select_name = pack.name
            self._set_status("收藏包文件已变化，正在重新扫描收藏库…")
            QMessageBox.information(
                self,
                "收藏包已更新",
                "这个收藏包文件已经被移动或替换。\n"
                "正在重新扫描收藏库，请从列表中选择最新的收藏包。",
            )
            self.start_scan()
            return
        if pack.launch_mode == "none" or pack.error:
            QMessageBox.information(self, "无法启动", "这个收藏包没有可用的启动入口。")
            return

        entry_override: str | None = None
        saved = self.config.manual_entries.get(pack.path)
        if saved and saved in pack.launch_candidates:
            entry_override = saved
        if pack.launch_mode == "choose" and entry_override is None:
            dialog = EntryPickDialog(pack.launch_candidates, saved, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            entry_override = dialog.selected_entry
            self.config.manual_entries[pack.path] = entry_override
            self.config.save()

        self._on_pack_selected(pack)
        self._set_status(f"正在校验并准备：{pack.name}…")
        worker = LaunchWorker(pack, self.config, entry_override)
        self._launch_thread = worker
        worker.succeeded.connect(self._on_launch_succeeded)
        worker.failed.connect(self._on_launch_failed)
        worker.finished.connect(
            lambda thread=worker: self._clear_worker("launch", thread)
        )
        worker.start()
        self._update_busy_ui()

    def launch_link(self) -> None:
        if self._is_working():
            return
        if self._game_running():
            QMessageBox.information(
                self, "已有游戏在运行", "请先停止当前游戏，再通过链接启动。"
            )
            return
        dialog = LinkLaunchDialog(self.config.last_link_url, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        url = dialog.url()
        refresh = dialog.refresh_requested()
        self.config.last_link_url = url
        self.config.save()
        self.start_link_launch(url, refresh)

    def start_link_launch(self, url: str, refresh: bool = False) -> None:
        if self._is_working() or self._game_running():
            return
        self._reset_link_progress()
        self.link_progress_panel.setVisible(True)
        self._set_status(f"准备通过链接启动：{url}")
        worker = LinkLaunchWorker(self.link_runner, url, refresh)
        self._link_thread = worker
        worker.progress.connect(self._on_link_progress)
        worker.stage.connect(self._on_link_stage)
        worker.succeeded.connect(self._on_link_launch_succeeded)
        worker.failed.connect(self._on_link_launch_failed)
        worker.finished.connect(
            lambda thread=worker: self._clear_worker("link", thread)
        )
        worker.start()
        self._update_busy_ui()

    def _reset_link_progress(self) -> None:
        self.link_progress_bar.setValue(0)
        self.link_progress_percent.setText("0%")
        self.link_progress_label.setText("准备通过链接启动…")
        self.link_progress_detail.setText("")
        self.link_progress_detail.setToolTip("")

    def _on_link_stage(self, percent: int, text: str) -> None:
        value = max(0, min(100, int(percent)))
        self.link_progress_bar.setValue(value)
        self.link_progress_percent.setText(f"{value}%")
        self.link_progress_label.setText(text)
        self._set_status(f"链接启动：{text}")

    def _on_link_progress(self, text: str) -> None:
        line = " ".join(text.split())
        if not line:
            return
        display = line if len(line) <= 110 else line[:107] + "…"
        self.link_progress_detail.setText(display)
        self.link_progress_detail.setToolTip(line)

    def _on_link_launch_succeeded(self, session: LinkSession) -> None:
        self._link_session = session
        self.link_progress_panel.setVisible(False)
        self._poll_timer.start()
        self._set_status(f"已启动：{session.name}")
        self._refresh_details()
        self._update_busy_ui()

    def _on_link_launch_failed(self, url: str, message: str, log_path: str) -> None:
        self.link_progress_panel.setVisible(False)
        self._set_status(f"链接启动失败：{link_name(url)}")
        detail = f"{url}\n\n{message}"
        if log_path and "最近日志" not in message:
            tail = read_log_tail(Path(log_path), 2500)
            if tail.strip():
                detail += "\n\n最近日志：\n" + tail
        QMessageBox.critical(self, "链接启动失败", detail)
        self._refresh_details()
        self._update_busy_ui()

    def _on_launch_succeeded(self, session: LaunchSession) -> None:
        self._session = session
        self._last_session = session
        if self.catalog is not None:
            self.catalog.mark_fields(session.pack)
        self._poll_timer.start()
        self._set_status(f"已启动：{session.pack.name}")
        self._update_filter_counts()
        self._selected_path = session.pack.path
        self._apply_filters()
        self._refresh_details()
        self._update_busy_ui()

    def _on_launch_failed(self, pack: PackInfo, message: str) -> None:
        self._set_status(f"启动失败：{pack.name}")
        if "完整性校验失败" in message:
            pack.verified = False
            pack.error = message
            if self.catalog is not None:
                self.catalog.mark_fields(pack)
            self._update_filter_counts()
            self._refresh_after_pack_update(pack.path)
        log_tail = ""
        if self._cache_dir_for(pack) is not None:
            log_tail = read_log_tail(self._cache_dir_for(pack) / "launch.log", 2000)
        detail = f"{pack.name}\n\n{message}"
        if log_tail:
            detail += "\n\n最近日志：\n" + log_tail
        QMessageBox.critical(self, "启动失败", detail)
        self._refresh_details()

    def _poll_session(self) -> None:
        if self._session is None and self._link_session is None:
            self._poll_timer.stop()
            return
        if self._session is not None:
            session = self._session
            code = session.process.poll()
            if code is None:
                return
            self._last_session = session
            self._session = None
            self._poll_timer.stop()
            self._finish_session(session.pack.name, session, code)
            return
        link_session = self._link_session
        code = link_session.process.poll()
        if code is None:
            return
        self._link_session = None
        self._poll_timer.stop()
        self._finish_session(link_session.name, link_session, code)

    def _finish_session(self, name: str, session, code: int) -> None:
        if session.stop_requested:
            self._set_status(f"已停止：{name}")
        else:
            self._set_status(
                f"游戏已退出：{name}" + (f"（退出码 {code}）" if code else "")
            )
            if code:
                log_tail = read_log_tail(session.log_path, 2000)
                if log_tail:
                    QMessageBox.warning(
                        self,
                        "游戏进程已退出",
                        f"{name} 的进程返回了 {code}。\n\n最近日志：\n{log_tail}",
                    )
        self._refresh_details()
        self._update_busy_ui()
        if isinstance(session, LinkSession):
            self._maybe_auto_pack(session)

    def _maybe_auto_pack(self, session: LinkSession) -> None:
        if self._pack_thread is not None:
            return
        self._set_status(f"正在自动打包：{session.name}…")
        worker = LinkPackWorker(
            self.link_packer,
            session.workspace,
            session.url,
            session.name,
        )
        self._pack_thread = worker
        worker.succeeded.connect(self._on_auto_pack_succeeded)
        worker.failed.connect(self._on_auto_pack_failed)
        worker.finished.connect(
            lambda thread=worker: self._on_auto_pack_finished(thread)
        )
        worker.start()
        self._update_busy_ui()

    def _on_auto_pack_succeeded(self, result) -> None:
        self._auto_pack_refresh = True
        self._auto_pack_notice = f"已自动打包：{result.name}"
        self._pending_select_pack = str(result.archive_path)
        self._set_status(self._auto_pack_notice)

    def _on_auto_pack_failed(self, message: str) -> None:
        self._set_status("自动打包失败")
        QMessageBox.warning(self, "自动打包失败", message)

    def _on_auto_pack_finished(self, worker) -> None:
        refresh = self._auto_pack_refresh
        self._auto_pack_refresh = False
        self._clear_worker("pack", worker)
        if refresh:
            self.start_scan()

    def stop_game(self) -> None:
        if self._session is not None and self._session.running:
            session = self._session
            self._set_status(f"正在停止：{session.pack.name}…")
            self.runner.stop(session)
            self._poll_session()
            return
        if self._link_session is not None and self._link_session.running:
            session = self._link_session
            self._set_status(f"正在停止：{session.name}…")
            self.link_runner.stop(session)
            self._poll_session()
            return

    def _clear_worker(self, kind: str, worker) -> None:
        attribute = f"_{kind}_thread"
        if getattr(self, attribute, None) is worker:
            setattr(self, attribute, None)
        worker.deleteLater()
        self._update_busy_ui()

    def _update_busy_ui(self) -> None:
        working = self._is_working()
        game_running = self._game_running()
        self.busy_bar.setVisible(working and self._link_thread is None)
        self.scan_button.setEnabled(not working and not game_running)
        self.add_button.setEnabled(not working and not game_running)
        self.settings_button.setEnabled(not working and not game_running)
        self.link_button.setEnabled(not working and not game_running)
        prevent = working or game_running
        for card in self._cards.values():
            card.set_busy(prevent)
        self.details.set_busy(working or game_running)
        self.stop_button.setVisible(game_running)
        self.stop_button.setEnabled(game_running)
        if game_running:
            self.running_label.setText(f"正在运行：{self._active_session_name()}")
        else:
            self.running_label.setText("")

    # -------------------------------------------------------------- other actions
    def open_pack_folder(self, pack: PackInfo) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(pack.path).parent)))

    def clear_pack_cache(self, pack: PackInfo) -> None:
        cache_dir = self._cache_dir_for(pack)
        if cache_dir is None or not cache_dir.is_dir():
            QMessageBox.information(self, "清理缓存", "这个收藏包没有可清理的缓存。")
            return
        if self._session is not None and self._session.cache_dir == cache_dir:
            QMessageBox.information(self, "清理缓存", "请先停止正在运行的游戏。")
            return
        answer = QMessageBox.question(
            self,
            "清理缓存",
            f"删除这个收藏包的运行时缓存？\n\n{cache_dir}\n\n不会修改收藏 ZIP。",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            shutil.rmtree(cache_dir)
        except OSError as exc:
            QMessageBox.critical(self, "清理缓存", f"删除失败：{exc}")
            return
        self._set_status("缓存已清理")
        self._refresh_details()

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.status_label.setToolTip(text)

    # ------------------------------------------------------------------ shutdown
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._is_working():
            QMessageBox.information(
                self,
                "正在处理",
                "收藏校验、启动准备、链接初始化或自动打包还在进行，请稍候再退出。",
            )
            event.ignore()
            return
        if self._game_running():
            answer = QMessageBox.question(
                self,
                "退出启动器",
                "游戏仍在运行，退出启动器会同时停止游戏进程。"
                "通过链接启动的游戏在停止后会自动打包到 packs\\。继续退出？",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            if self._session is not None:
                self.runner.stop(self._session)
            elif self._link_session is not None:
                link_session = self._link_session
                self.link_runner.stop(link_session)
                self._auto_pack_before_close(link_session)
        self._poll_timer.stop()
        self.config.save()
        super().closeEvent(event)

    def _auto_pack_before_close(self, session: LinkSession) -> None:
        """Pack synchronously when the window closes with a link game running."""
        try:
            result = self.link_packer.pack(
                session.workspace,
                session.url,
                fallback_name=None,
                fetch_title=False,
            )
        except Exception as exc:
            QMessageBox.warning(self, "自动打包失败", f"{session.name}\n\n{exc}")
            return
        if result is not None:
            self._set_status(f"已自动打包：{result.name}")
