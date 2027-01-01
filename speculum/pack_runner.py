"""Verify, stage and launch games stored in Speculum preservation packs."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from speculum.archive import sha256_file, verify_archive
from speculum.launcher_settings import LauncherConfig
from speculum.pack_library import FORMAT_ID, PackInfo, _find_manifest


class LaunchError(RuntimeError):
    pass


@dataclass
class PreparedLaunch:
    pack: PackInfo
    mode: str
    entry: str
    cache_dir: Path
    cwd: Path
    command: list[str]
    env: dict[str, str]
    log_path: Path
    port: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LaunchSession:
    pack: PackInfo
    mode: str
    entry: str
    cache_dir: Path
    log_path: Path
    process: subprocess.Popen
    started_at: float
    port: int | None = None
    stop_requested: bool = False

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def running(self) -> bool:
        return self.process.poll() is None


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _safe_rel(value: str) -> bool:
    return bool(value) and not value.startswith("/") and ".." not in Path(value).parts


def _strip_prefix(path: str, prefix: str) -> str:
    prefix = prefix.rstrip("/") + "/"
    if not path.startswith(prefix):
        raise LaunchError(f"归档路径不在预期目录内: {path}")
    return path[len(prefix):]


def _read_manifest(pack_path: Path) -> tuple[str, dict[str, Any]]:
    try:
        with zipfile.ZipFile(pack_path, "r") as archive:
            root, manifest_name = _find_manifest(archive, pack_path)
            manifest = json.loads(archive.read(manifest_name).decode("utf-8-sig"))
    except (OSError, KeyError, ValueError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise LaunchError(f"无法读取归档 manifest: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT_ID:
        raise LaunchError("manifest format 不匹配，无法启动")
    return root, manifest


def _game_swfs(manifest: dict[str, Any]) -> list[str]:
    files = manifest.get("files") or []
    return sorted(
        str(entry.get("path"))
        for entry in files
        if isinstance(entry, dict)
        and str(entry.get("path", "")).startswith("game/")
        and str(entry.get("path", "")).lower().endswith(".swf")
    )


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _dotenv_quote(value: str) -> str:
    escaped = value.replace("\\", "/").replace('"', '\\"')
    return f'"{escaped}"'


def trust_flash_folder(folder: Path) -> None:
    """Allow Flash Player to load local files from ``folder``."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return
    trust_dir = (
        Path(appdata)
        / "Macromedia"
        / "Flash Player"
        / "#Security"
        / "FlashPlayerTrust"
    )
    try:
        trust_dir.mkdir(parents=True, exist_ok=True)
        config_path = trust_dir / "speculum-launcher.cfg"
        lines = (
            config_path.read_text(encoding="utf-8").splitlines()
            if config_path.is_file()
            else []
        )
        value = str(folder.resolve())
        if value not in lines:
            lines.append(value)
            config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        # Launch can still work when the user already trusts the cache path.
        pass


def stop_process(process: subprocess.Popen) -> bool:
    """Kill a launched process together with its children."""
    if process.poll() is not None:
        return False
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except (OSError, subprocess.SubprocessError):
        try:
            process.terminate()
        except OSError:
            pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except OSError:
            pass
    return True


class PackRunner:
    def __init__(self, config: LauncherConfig):
        self.config = config

    def ensure_verified(self, pack: PackInfo, force: bool = False) -> str:
        """Verify the archive, reusing a successful result for identical bytes."""
        archive_path = Path(pack.path)
        if not archive_path.is_file():
            raise LaunchError(f"归档文件不存在: {archive_path}")
        digest = sha256_file(archive_path)
        pack.archive_sha256 = digest
        if pack.verified and pack.verified_sha256 == digest and not force:
            return digest
        try:
            verify_archive(archive_path)
        except Exception as exc:
            pack.verified = False
            pack.verified_sha256 = ""
            raise LaunchError(f"归档完整性校验失败: {exc}") from exc
        pack.verified = True
        pack.verified_sha256 = digest
        pack.verified_at = _now_iso()
        pack.error = ""
        return digest

    def _cache_valid(self, cache_dir: Path, digest: str, mode: str) -> bool:
        marker = cache_dir / ".speculum-ready.json"
        if not marker.is_file():
            return False
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if data.get("archive_sha256") != digest or data.get("mode") != mode:
            return False
        run_dir = cache_dir / "run"
        if mode == "runtime":
            return all(
                path.is_file()
                for path in (
                    run_dir / "out" / "game.json",
                    run_dir / "out" / "Main.swf",
                    run_dir / "out" / "Game.swf",
                    run_dir / "injection" / "main.py",
                )
            )
        return (run_dir / "game").is_dir()

    def _ensure_cache(
        self,
        cache_root: Path,
        digest: str,
        mode: str,
        pack_path: Path,
        root: str,
        manifest: dict[str, Any],
    ) -> Path:
        cache_dir = cache_root / digest
        if self._cache_valid(cache_dir, digest, mode):
            return cache_dir
        cache_root.mkdir(parents=True, exist_ok=True)
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        temp_dir = Path(tempfile.mkdtemp(prefix=f".{digest[:12]}-", dir=str(cache_root)))
        try:
            files = manifest.get("files") or []
            extracted = 0
            try:
                with zipfile.ZipFile(pack_path, "r") as archive:
                    for entry in files:
                        if not isinstance(entry, dict):
                            continue
                        rel = str(entry.get("path") or "")
                        if not _safe_rel(rel):
                            raise LaunchError(f"manifest 中存在不安全路径: {rel!r}")
                        if rel.startswith("game/"):
                            if mode == "runtime":
                                target = temp_dir / "run" / "out" / _strip_prefix(rel, "game")
                            else:
                                target = temp_dir / "run" / "game" / _strip_prefix(rel, "game")
                        elif rel.startswith("injection/") and mode == "runtime":
                            target = temp_dir / "run" / "injection" / _strip_prefix(rel, "injection")
                        else:
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(f"{root}/{rel}") as src, target.open("wb") as dst:
                            data = src.read()
                            dst.write(data)
                        expected_size = entry.get("size")
                        expected_hash = entry.get("sha256")
                        if expected_size is not None and len(data) != expected_size:
                            raise LaunchError(f"解包文件大小不一致: {rel}")
                        if expected_hash and hashlib.sha256(data).hexdigest() != expected_hash:
                            raise LaunchError(f"解包文件哈希不一致: {rel}")
                        extracted += 1
            except (KeyError, OSError, zipfile.BadZipFile) as exc:
                raise LaunchError(f"解包失败: {exc}") from exc

            if extracted == 0:
                raise LaunchError("归档中没有可启动的游戏文件")
            marker = {
                "archive_sha256": digest,
                "mode": mode,
                "extracted_at": _now_iso(),
                "files": extracted,
            }
            (temp_dir / ".speculum-ready.json").write_text(
                json.dumps(marker, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            os.replace(temp_dir, cache_dir)
        except Exception:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        return cache_dir

    def _write_runtime_files(
        self,
        run_dir: Path,
        flash_player: Path,
        port: int,
        config_rel: str,
    ) -> None:
        out_dir = run_dir / "out"
        config_path = run_dir / "out" / _strip_prefix(config_rel, "game")
        try:
            game_config = json.loads(config_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise LaunchError(f"无法读取 game.json: {exc}") from exc
        if not isinstance(game_config, dict):
            raise LaunchError("game.json 不是 JSON 对象")
        game_swf = out_dir / "Game.swf"
        if not game_swf.is_file():
            raise LaunchError("运行时缺少 out/Game.swf")
        game_config["gamefile"] = str(game_swf.resolve())
        config_path.write_text(
            json.dumps(game_config, ensure_ascii=False, indent=4) + "\n",
            encoding="utf-8",
        )
        env_lines = [
            f"BACKEND_PORT={port}",
            f"FLASH_PLAYER_PATH={_dotenv_quote(str(flash_player))}",
        ]
        if self.config.flex_path:
            env_lines.append(f"FLEX_PATH={_dotenv_quote(self.config.flex_path)}")
        if self.config.playerglobal_home:
            env_lines.append(
                f"PLAYERGLOBAL_HOME={_dotenv_quote(self.config.playerglobal_home)}"
            )
        (run_dir / ".env").write_text("\n".join(env_lines) + "\n", encoding="utf-8")

    def prepare(
        self,
        pack: PackInfo,
        *,
        entry_override: str | None = None,
        force_verify: bool = False,
    ) -> PreparedLaunch:
        if pack.error:
            raise LaunchError(f"包状态异常: {pack.error}")
        if pack.launch_mode == "none":
            raise LaunchError("这个包里没有可启动的 SWF，也没有可用的运行时")
        pack_path = Path(pack.path)
        flash_player = self.config.flash_player
        if flash_player is None or not flash_player.is_file():
            raise LaunchError(
                "Flash Player 路径未设置或不存在，请先在设置中选择 flashplayer_32_sa.exe"
            )
        digest = self.ensure_verified(pack, force=force_verify)
        root, manifest = _read_manifest(pack_path)
        game_swfs = _game_swfs(manifest)
        mode = pack.launch_mode
        cache_root = self.config.cache_root

        if mode == "runtime":
            required = [
                "game/game.json",
                "game/Main.swf",
                "game/Game.swf",
                "injection/main.py",
            ]
            missing = [
                rel
                for rel in required
                if not any(
                    isinstance(item, dict) and item.get("path") == rel
                    for item in manifest.get("files", [])
                )
            ]
            if missing:
                raise LaunchError("运行时包缺少文件: " + ", ".join(missing))
            entry = pack.launch_entry or "game/Main.swf"
            config_rel = pack.launch_config or "game/game.json"
            cache_dir = self._ensure_cache(
                cache_root, digest, mode, pack_path, root, manifest
            )
            run_dir = cache_dir / "run"
            port = _free_port()
            self._write_runtime_files(run_dir, flash_player, port, config_rel)
            trust_flash_folder(run_dir)
            trust_flash_folder(run_dir / "out")
            env = os.environ.copy()
            env["FLASH_PLAYER_PATH"] = str(flash_player)
            env["BACKEND_PORT"] = str(port)
            if self.config.flex_path:
                env["FLEX_PATH"] = self.config.flex_path
            if self.config.playerglobal_home:
                env["PLAYERGLOBAL_HOME"] = self.config.playerglobal_home
            command = [
                sys.executable,
                str(run_dir / "injection" / "main.py"),
                "run",
            ]
            return PreparedLaunch(
                pack=pack,
                mode=mode,
                entry=entry,
                cache_dir=cache_dir,
                cwd=run_dir,
                command=command,
                env=env,
                log_path=cache_dir / "launch.log",
                port=port,
            )

        entry = entry_override or pack.launch_entry
        if not entry or entry not in game_swfs:
            if mode == "choose" or not entry:
                raise LaunchError("需要选择一个 SWF 入口")
            raise LaunchError(f"入口 SWF 不在归档中: {entry}")
        cache_dir = self._ensure_cache(cache_root, digest, mode, pack_path, root, manifest)
        run_dir = cache_dir / "run"
        work_dir = run_dir / "game"
        target = work_dir / _strip_prefix(entry, "game")
        if not target.is_file():
            raise LaunchError(f"解包后找不到入口 SWF: {entry}")
        trust_flash_folder(work_dir)
        env = os.environ.copy()
        env["FLASH_PLAYER_PATH"] = str(flash_player)
        return PreparedLaunch(
            pack=pack,
            mode=mode,
            entry=entry,
            cache_dir=cache_dir,
            cwd=work_dir,
            command=[str(flash_player), str(target)],
            env=env,
            log_path=cache_dir / "launch.log",
        )

    def launch(
        self,
        pack: PackInfo,
        *,
        entry_override: str | None = None,
        force_verify: bool = False,
    ) -> LaunchSession:
        prepared = self.prepare(
            pack, entry_override=entry_override, force_verify=force_verify
        )
        prepared.log_path.parent.mkdir(parents=True, exist_ok=True)
        with prepared.log_path.open("a", encoding="utf-8") as log:
            log.write(
                f"\n===== {_now_iso()} launch mode={prepared.mode} entry={prepared.entry} =====\n"
            )
            log.flush()
            popen_kwargs: dict[str, Any] = {}
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                )
            else:
                popen_kwargs["start_new_session"] = True
            try:
                process = subprocess.Popen(
                    prepared.command,
                    cwd=str(prepared.cwd),
                    env=prepared.env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    **popen_kwargs,
                )
            except OSError as exc:
                raise LaunchError(f"无法启动进程: {exc}") from exc
        return LaunchSession(
            pack=pack,
            mode=prepared.mode,
            entry=prepared.entry,
            cache_dir=prepared.cache_dir,
            log_path=prepared.log_path,
            process=process,
            started_at=time.time(),
            port=prepared.port,
        )

    def stop(self, session: LaunchSession) -> bool:
        process = session.process
        if process.poll() is not None:
            return False
        session.stop_requested = True
        return stop_process(process)


def read_log_tail(path: Path, max_bytes: int = 8000) -> str:
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > max_bytes:
                handle.seek(-max_bytes, os.SEEK_END)
            return handle.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
