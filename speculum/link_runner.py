"""Launch a game from a web page link with the project's dynamic injector.

The launcher never rewrites the game's ActionScript.  For every link it keeps an
isolated workspace under ``runtime_cache/links/<url-hash>/`` that contains a
fresh copy of the project's Python/SWFUtil injection project plus its own
``out/`` directory.  The original ``main.py init <url>`` and ``main.py run``
commands are executed inside that workspace, so the project's own ``out/`` and
any preservation packs are left untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from speculum.archive import (
    INJECTION_DIRS,
    INJECTION_FILES,
    JUNK_DIR_NAMES,
    JUNK_FILE_NAMES,
    JUNK_SUFFIXES,
)
from speculum.launcher_settings import PROJECT_ROOT, LauncherConfig
from speculum.pack_runner import (
    _dotenv_quote,
    _free_port,
    read_log_tail,
    stop_process,
    trust_flash_folder,
)


class LinkLaunchError(RuntimeError):
    """A user-facing link launch error."""


@dataclass
class LinkSession:
    url: str
    name: str
    workspace: Path
    log_path: Path
    process: subprocess.Popen
    started_at: float
    port: int | None = None
    stop_requested: bool = False
    initialized: bool = False

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def running(self) -> bool:
        return self.process.poll() is None

    @property
    def cache_dir(self) -> Path:
        return self.workspace


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
READY_MARKER = ".link-ready.json"
READY_FILES = (
    "main.py",
    "out/game.json",
    "out/Main.swf",
    "out/Game.swf",
    "out/swfutil/swfutil-1.0-jar-with-dependencies.jar",
)

# Log markers emitted by ``main.py init`` mapped to launcher progress stages.
INIT_STAGE_MARKERS = (
    ("Initializing", 10, "开始初始化"),
    ("launching browser", 14, "启动浏览器"),
    ("goto", 18, "打开游戏页面"),
    ("SWF URL not found, trying to resolve", 20, "解析游戏 iframe"),
    ("iframe:", 22, "找到游戏 iframe"),
    ("Resolving relative URL", 24, "解析 SWF 地址"),
    ("Resolve to", 26, "已解析到游戏 SWF"),
    ("Downloading", 32, "下载游戏 SWF"),
    ("Trying to extract", 45, "处理游戏 SWF"),
    ("No 4399 wrapper", 48, "游戏为直接 SWF，继续动态注入"),
    ("Failed to extract", 48, "游戏为直接 SWF，继续动态注入"),
    ("Retrieve necessary informaton", 54, "读取 SWF 信息"),
    ("Building interceptor", 62, "编译动态拦截器"),
    ("Injecting", 76, "注入拦截器"),
    ("Building loader", 86, "编译加载器"),
    ("Saving configuration", 93, "写入运行配置"),
    ("Done", 95, "初始化完成"),
)


def _emit_stage(stage, percent: int, text: str) -> None:
    if stage is not None:
        stage(percent, text)


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def normalize_link(raw: str) -> str:
    """Return a clean http(s) page URL or raise a user-facing error."""
    value = (raw or "").strip().strip('"').strip("'")
    if not value:
        raise LinkLaunchError("请输入游戏页面链接。")
    if any(ch.isspace() for ch in value):
        raise LinkLaunchError("链接中不能包含空格。")
    if "://" not in value:
        value = "https://" + value
    parts = urlsplit(value)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise LinkLaunchError(
            "链接格式不正确，需要以 http:// 或 https:// 开头的完整游戏页面地址。"
        )
    return parts._replace(fragment="", scheme=parts.scheme.lower()).geturl()


def link_name(url: str) -> str:
    """Short display name for a link."""
    host = (urlsplit(url).hostname or "网页").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"链接游戏（{host}）"


def _clean_log_line(raw: str) -> str:
    return ANSI_RE.sub("", raw).strip()


def _decode_output_line(raw: bytes) -> str:
    """Decode child output that mixes UTF-8 (Python) and GBK (Flex on Windows)."""
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


class LinkRunner:
    """Prepare and start games from web links inside isolated cache folders."""

    def __init__(self, config: LauncherConfig, project_root: Path | None = None):
        self.config = config
        self.project_root = (
            Path(project_root).resolve() if project_root is not None else PROJECT_ROOT
        )

    # ----------------------------------------------------------- locations
    def workspace_for(self, url: str) -> Path:
        normalized = normalize_link(url)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]
        return self.config.cache_root / "links" / digest

    @staticmethod
    def log_path_for(workspace: Path) -> Path:
        return workspace / "launch.log"

    def playwright_browsers_dir(self) -> str:
        """Find Playwright's Chromium directory.

        The project keeps its browsers in ``tools/ms-playwright``; setting the
        variable explicitly also makes the origin ``main.py init`` subprocess
        use them when the user has not configured a global installation.
        """
        configured = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
        candidates: list[Path] = []
        if configured:
            candidates.append(Path(configured))
        candidates.append(self.project_root / "tools" / "ms-playwright")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / "ms-playwright")
        for candidate in candidates:
            try:
                if candidate.is_dir():
                    return str(candidate.resolve())
            except OSError:
                continue
        return ""

    def _bundled_java_home(self) -> Path | None:
        candidate = self.project_root / "tools" / "jdk-11"
        executable = candidate / "bin" / ("java.exe" if os.name == "nt" else "java")
        return candidate if executable.is_file() else None

    # ------------------------------------------------------------ template
    @staticmethod
    def _copy_file(source: Path, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    def _copy_injection_template(self, workspace: Path) -> None:
        """Sync the project's dynamic injection project into the workspace."""
        missing: list[str] = []
        for rel in INJECTION_FILES:
            source = self.project_root / rel
            if not source.is_file():
                missing.append(rel)
                continue
            self._copy_file(source, workspace / rel)
        for rel in INJECTION_DIRS:
            source_dir = self.project_root / rel
            if not source_dir.is_dir():
                missing.append(rel + "/")
                continue
            for source in sorted(source_dir.rglob("*")):
                if not source.is_file():
                    continue
                relative = source.relative_to(source_dir)
                if any(part in JUNK_DIR_NAMES for part in relative.parts[:-1]):
                    continue
                if source.name in JUNK_FILE_NAMES or source.suffix.lower() in JUNK_SUFFIXES:
                    continue
                self._copy_file(source, workspace / rel / relative)
        if missing:
            raise LinkLaunchError(
                "项目原生注入工程缺少文件，无法通过链接启动：\n"
                + "\n".join(f"  {item}" for item in missing[:8])
                + ("\n  …" if len(missing) > 8 else "")
                + "\n\n请确认从完整项目目录运行启动器。"
            )

    # ----------------------------------------------------------- workspace
    def _workspace_ready(self, workspace: Path, url: str) -> bool:
        marker = workspace / READY_MARKER
        if not marker.is_file():
            return False
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(data, dict) or data.get("url") != url:
            return False
        if not all((workspace / rel).is_file() for rel in READY_FILES):
            return False
        try:
            json.loads((workspace / "out" / "game.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return False
        return True

    def _write_marker(self, workspace: Path, url: str) -> None:
        payload = {
            "url": url,
            "initialized_at": _now_iso(),
            "injection_source": str(self.project_root),
        }
        (workspace / READY_MARKER).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # ----------------------------------------------------------- environment
    def _require_flash(self) -> Path:
        flash = self.config.flash_player
        if flash is None or not flash.is_file():
            raise LinkLaunchError(
                "Flash Player 路径未设置或不存在，请先在设置中选择 flashplayer_32_sa.exe。"
            )
        return flash

    def _require_init_toolchain(self) -> None:
        flex = Path(self.config.flex_path) if self.config.flex_path else None
        if flex is None or not (flex / "bin" / "mxmlc.bat").is_file():
            raise LinkLaunchError(
                "通过链接启动首次需要 Flex SDK 来构建动态拦截器/loader。\n"
                "请在“设置 → Flex SDK”中指定 SDK 目录（例如 tools\\flex-sdk），"
                "或检查 PowerShell 环境变量 FLEX_PATH。"
            )
        if not shutil.which("java") and self._bundled_java_home() is None:
            raise LinkLaunchError(
                "找不到 java。通过链接启动需要 Java 来运行 SWFUtil 和 Flex 编译器，"
                "请先安装 Java 并确保 java 在 PATH 中。"
            )
        jar = (
            self.project_root
            / "out"
            / "swfutil"
            / "swfutil-1.0-jar-with-dependencies.jar"
        )
        if not jar.is_file():
            raise LinkLaunchError(
                f"缺少 SWFUtil：{jar}\n请先按 README 构建 swfutil。"
            )
        browsers = self.playwright_browsers_dir()
        has_chromium = False
        if browsers:
            try:
                has_chromium = any(
                    child.is_dir() and child.name.lower().startswith("chromium")
                    for child in Path(browsers).iterdir()
                )
            except OSError:
                has_chromium = False
        if not has_chromium:
            raise LinkLaunchError(
                "找不到 Playwright Chromium，无法解析游戏页面链接。\n"
                "请运行 playwright install chromium，或把 PLAYWRIGHT_BROWSERS_PATH "
                "指向已安装的浏览器目录（项目自带的 tools\\ms-playwright 会被自动识别）。"
            )

    def _write_env(self, workspace: Path, port: int) -> None:
        flash = self.config.flash_player
        lines = [
            f"BACKEND_PORT={port}",
            f"FLASH_PLAYER_PATH={_dotenv_quote(str(flash))}",
        ]
        if self.config.flex_path:
            lines.append(f"FLEX_PATH={_dotenv_quote(self.config.flex_path)}")
        if self.config.playerglobal_home:
            lines.append(
                f"PLAYERGLOBAL_HOME={_dotenv_quote(self.config.playerglobal_home)}"
            )
        browsers = self.playwright_browsers_dir()
        if browsers:
            lines.append(f"PLAYWRIGHT_BROWSERS_PATH={_dotenv_quote(browsers)}")
        (workspace / ".env").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _build_env(self, workspace: Path, port: int) -> dict[str, str]:
        env = os.environ.copy()
        env["FLASH_PLAYER_PATH"] = str(self.config.flash_player)
        env["BACKEND_PORT"] = str(port)
        if self.config.flex_path:
            env["FLEX_PATH"] = self.config.flex_path
        if self.config.playerglobal_home:
            env["PLAYERGLOBAL_HOME"] = self.config.playerglobal_home
        browsers = self.playwright_browsers_dir()
        if browsers:
            env["PLAYWRIGHT_BROWSERS_PATH"] = browsers
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        if not shutil.which("java"):
            java_home = self._bundled_java_home()
            if java_home is not None:
                env["JAVA_HOME"] = str(java_home)
                env["PATH"] = str(java_home / "bin") + os.pathsep + env.get("PATH", "")
        return env

    # ---------------------------------------------------------------- init
    def _run_init(
        self,
        workspace: Path,
        url: str,
        env: dict[str, str],
        progress,
        stage=None,
    ) -> None:
        log_path = self.log_path_for(workspace)
        command = [sys.executable, str(workspace / "main.py"), "init", url]
        _emit_stage(stage, 8, "准备初始化环境")
        last_stage = 8
        kwargs: dict = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        else:
            kwargs["start_new_session"] = True
        with log_path.open("a", encoding="utf-8") as log:
            log.write(
                f"\n===== {_now_iso()} init url={url} =====\n"
            )
            log.flush()
            try:
                process = subprocess.Popen(
                    command,
                    cwd=str(workspace),
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    **kwargs,
                )
            except OSError as exc:
                raise LinkLaunchError(f"无法启动初始化进程：{exc}") from exc
            assert process.stdout is not None
            for raw in iter(process.stdout.readline, b""):
                text = _decode_output_line(raw)
                log.write(text)
                log.flush()
                line = _clean_log_line(text)
                if line:
                    if progress is not None:
                        progress(line)
                    for keyword, percent, label in INIT_STAGE_MARKERS:
                        if keyword in line:
                            if percent > last_stage:
                                last_stage = percent
                                _emit_stage(stage, percent, label)
                            break
            code = process.wait()
        if code != 0:
            raise LinkLaunchError(
                f"初始化失败（退出码 {code}）。\n\n最近日志：\n"
                + read_log_tail(log_path, 2500)
            )
        missing = [
            rel
            for rel in ("out/game.json", "out/Main.swf", "out/Game.swf")
            if not (workspace / rel).is_file()
        ]
        if missing:
            raise LinkLaunchError(
                "初始化没有生成所需的运行时文件："
                + "、".join(missing)
                + "。\n这通常表示页面解析或 SWF 下载失败，详情见日志：\n"
                + str(log_path)
            )
        if last_stage < 95:
            _emit_stage(stage, 95, "初始化完成")

    def prepare(
        self,
        url: str,
        *,
        refresh: bool = False,
        progress=None,
        stage=None,
    ) -> tuple[Path, bool]:
        """Prepare the isolated workspace; returns ``(workspace, initialized)``.

        ``initialized`` is True when ``main.py init`` actually ran for this
        call.  A previously initialized workspace for the same URL is reused
        unless ``refresh`` is True.
        """
        normalized = normalize_link(url)
        self._require_flash()
        workspace = self.workspace_for(normalized)
        workspace.mkdir(parents=True, exist_ok=True)
        _emit_stage(stage, 2, "准备链接工作区")
        if progress is not None:
            progress("正在准备链接工作区…")
        self._copy_injection_template(workspace)
        _emit_stage(stage, 4, "同步动态注入工程")
        needs_init = refresh or not self._workspace_ready(workspace, normalized)
        port = _free_port()
        self._write_env(workspace, port)
        if needs_init:
            _emit_stage(stage, 6, "检查初始化工具链")
            self._require_init_toolchain()
            (workspace / READY_MARKER).unlink(missing_ok=True)
            if progress is not None:
                progress("正在初始化：解析页面、下载 SWF 并构建动态注入环境…")
            self._run_init(
                workspace,
                normalized,
                self._build_env(workspace, port),
                progress,
                stage=stage,
            )
            self._write_marker(workspace, normalized)
            _emit_stage(stage, 96, "初始化完成")
            if progress is not None:
                progress("初始化完成，正在启动游戏…")
        else:
            _emit_stage(stage, 55, "复用已准备好的环境")
            if progress is not None:
                progress("已复用该链接的初始化环境，正在启动游戏…")
        return workspace, needs_init

    # --------------------------------------------------------------- launch
    def launch(
        self,
        url: str,
        *,
        refresh: bool = False,
        progress=None,
        stage=None,
    ) -> LinkSession:
        normalized = normalize_link(url)
        workspace, initialized = self.prepare(
            normalized, refresh=refresh, progress=progress, stage=stage
        )
        flash = self._require_flash()
        if not initialized:
            _emit_stage(stage, 80, "写入运行环境")
        port = _free_port()
        self._write_env(workspace, port)
        env = self._build_env(workspace, port)
        trust_flash_folder(workspace)
        trust_flash_folder(workspace / "out")
        log_path = self.log_path_for(workspace)
        command = [sys.executable, str(workspace / "main.py"), "run"]
        _emit_stage(stage, 97, "启动游戏进程")
        with log_path.open("a", encoding="utf-8") as log:
            log.write(
                f"\n===== {_now_iso()} run url={normalized} "
                f"flash={flash} port={port} =====\n"
            )
            log.flush()
            popen_kwargs: dict = {}
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
            else:
                popen_kwargs["start_new_session"] = True
            try:
                process = subprocess.Popen(
                    command,
                    cwd=str(workspace),
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    **popen_kwargs,
                )
            except OSError as exc:
                raise LinkLaunchError(f"无法启动游戏进程：{exc}") from exc
        _emit_stage(stage, 100, "游戏已启动")
        return LinkSession(
            url=normalized,
            name=link_name(normalized),
            workspace=workspace,
            log_path=log_path,
            process=process,
            started_at=time.time(),
            port=port,
            initialized=initialized,
        )

    def stop(self, session: LinkSession) -> bool:
        process = session.process
        if process.poll() is not None:
            return False
        session.stop_requested = True
        return stop_process(process)


__all__ = [
    "LinkLaunchError",
    "LinkRunner",
    "LinkSession",
    "link_name",
    "normalize_link",
]
