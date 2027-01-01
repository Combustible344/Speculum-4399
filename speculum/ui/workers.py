"""Background workers for scanning, verification and game launch."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from speculum.launcher_settings import LauncherConfig
from speculum.link_pack import LinkPacker
from speculum.link_runner import LinkRunner
from speculum.pack_library import PackCatalog, PackInfo
from speculum.pack_runner import PackRunner


class ScanWorker(QThread):
    scan_done = Signal(object, object, object)

    def __init__(
        self,
        library_dirs: list[str],
        cache_path: str,
    ):
        super().__init__()
        self.library_dirs = list(library_dirs)
        self.cache_path = cache_path

    def run(self) -> None:
        try:
            catalog = PackCatalog(self.cache_path)
            result = catalog.scan(self.library_dirs)
            self.scan_done.emit(result.packs, result.errors, catalog)
        except Exception as exc:  # pragma: no cover - defensive UI boundary
            self.scan_done.emit([], [("扫描", str(exc))], None)


class VerifyWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(object, str)

    def __init__(self, pack: PackInfo, config: LauncherConfig):
        super().__init__()
        self.pack = pack
        self.config = config

    def run(self) -> None:
        try:
            PackRunner(self.config).ensure_verified(self.pack, force=True)
        except Exception as exc:
            self.failed.emit(self.pack, str(exc))
            return
        self.succeeded.emit(self.pack)


class LaunchWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(object, str)

    def __init__(
        self,
        pack: PackInfo,
        config: LauncherConfig,
        entry_override: str | None = None,
    ):
        super().__init__()
        self.pack = pack
        self.config = config
        self.entry_override = entry_override

    def run(self) -> None:
        try:
            session = PackRunner(self.config).launch(
                self.pack, entry_override=self.entry_override
            )
        except Exception as exc:
            self.failed.emit(self.pack, str(exc))
            return
        self.succeeded.emit(session)


class LinkLaunchWorker(QThread):
    """Prepare a link workspace (when needed) and start the game process."""

    progress = Signal(str)
    stage = Signal(int, str)
    succeeded = Signal(object)
    failed = Signal(str, str, str)

    def __init__(self, runner: LinkRunner, url: str, refresh: bool = False):
        super().__init__()
        self.runner = runner
        self.url = url
        self.refresh = refresh

    def run(self) -> None:
        try:
            session = self.runner.launch(
                self.url,
                refresh=self.refresh,
                progress=self.progress.emit,
                stage=self.stage.emit,
            )
        except Exception as exc:
            log_path = ""
            try:
                log_path = str(
                    self.runner.log_path_for(self.runner.workspace_for(self.url))
                )
            except Exception:
                pass
            self.failed.emit(self.url, str(exc), log_path)
            return
        self.succeeded.emit(session)


class LinkPackWorker(QThread):
    """Pack a link workspace after its game process has ended."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        packer: LinkPacker,
        workspace: Path,
        url: str,
        fallback_name: str | None = None,
    ):
        super().__init__()
        self.packer = packer
        self.workspace = workspace
        self.url = url
        self.fallback_name = fallback_name

    def run(self) -> None:
        try:
            result = self.packer.pack(
                self.workspace,
                self.url,
                fallback_name=self.fallback_name,
            )
        except Exception as exc:
            self.failed.emit(str(exc))
            return
        self.succeeded.emit(result)
