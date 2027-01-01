"""Automatically preserve a link-launched game in the collection library.

Every time a link-started game ends, the launcher packs the current runtime
under ``<workspace>/out`` (including resources cached during play and
``game_save.json``) together with the project's Python/SWFUtil dynamic
injection project.  Only the newest automatic pack for a link is kept: the new
ZIP is fully built and verified first, then the previous automatic pack for
the same link is removed.  Manual packs and packs for other links are never
touched.
"""

from __future__ import annotations

import html
import json
import logging
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from speculum.archive import (
    ArchiveError,
    PackResult,
    _sanitize_filename,
    pack_game_dir,
)
from speculum.launcher_settings import PROJECT_ROOT


class LinkPackError(RuntimeError):
    """A user-facing auto-pack error."""


AUTO_PACK_RECORD = ".auto-pack.json"
AUTO_PACK_NOTE_PREFIX = "通过链接启动后自动打包"
AUTO_PACK_NOTE = (
    "通过链接启动后自动打包（含 Python/SWFUtil 动态注入运行时、"
    "实际累积的资源缓存和存档）"
)
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
INVALID_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def fallback_pack_name(url: str) -> str:
    """Stable game name used when the page title cannot be read."""
    path = urlsplit(url).path
    match = re.search(r"/flash/(\d+)(?:_\d+)?\.htm", path)
    if match:
        return f"4399_{match.group(1)}"
    host = (urlsplit(url).hostname or "link").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"链接游戏_{host}"


def clean_pack_name(value: str) -> str:
    """Turn a page title or fallback label into a safe archive name."""
    text = html.unescape(value or "")
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.split(r"[,，|]", text)[0]
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[_\-—–]\s*4399(?:小游戏)?(?:\.com)?\s*$", "", text).strip()
    text = re.sub(r"(小游戏|在线玩|网页版|专题)+$", "", text).strip()
    text = INVALID_NAME_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    if text in {"4399", "小游戏", "4399小游戏", "在线玩"}:
        return ""
    return text[:60].rstrip(" .")


def fetch_link_title(url: str, timeout: float = 5.0) -> str:
    """Best-effort page title lookup; never blocks auto-packing on failure."""
    try:
        import requests

        response = requests.get(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124 Safari/537.36"
                ),
                "Referer": "https://www.4399.com/",
            },
            timeout=timeout,
        )
        response.raise_for_status()
        response.encoding = response.apparent_encoding or response.encoding or "utf-8"
        match = TITLE_RE.search(response.text)
        if not match:
            return ""
        return clean_pack_name(match.group(1))
    except Exception:
        return ""


class LinkPacker:
    def __init__(
        self,
        output_dir: Path | None = None,
        title_fetcher: Callable[[str], str] | None = None,
    ):
        self.output_dir = Path(output_dir) if output_dir is not None else None
        self._title_fetcher = title_fetcher or fetch_link_title

    def _output_dir(self) -> Path:
        if self.output_dir is not None:
            return self.output_dir
        return PROJECT_ROOT / "packs"

    # -------------------------------------------------------------- naming
    def _unique_output_path(self, name: str) -> Path:
        """New timestamped archive path; never overwrite an existing pack.

        The normal archive naming scheme (``<name>_存档_YYYYMMDD-HHMMSS.zip``)
        is kept.  If a pack would be created in the same second as the previous
        one, the next available second is used.  The previous automatic pack
        is removed only after this new archive has been written and verified.
        """
        directory = self._output_dir()
        safe_name = _sanitize_filename(name)
        moment = datetime.now().astimezone()
        for offset in range(3600):
            stamp = (moment + timedelta(seconds=offset)).strftime("%Y%m%d-%H%M%S")
            candidate = directory / f"{safe_name}_存档_{stamp}.zip"
            sidecar = Path(str(candidate) + ".sha256")
            if not candidate.exists() and not sidecar.exists():
                return candidate
        raise LinkPackError("无法生成唯一的归档文件名，请检查 packs 目录。")

    @staticmethod
    def missing_runtime_files(workspace: Path) -> list[str]:
        required = (
            "out/game.json",
            "out/Main.swf",
            "out/Game.swf",
        )
        return [rel for rel in required if not (Path(workspace) / rel).is_file()]

    def _choose_name(
        self,
        url: str,
        fallback_name: str | None,
        fetch_title: bool,
    ) -> str:
        name = ""
        if fetch_title:
            try:
                name = clean_pack_name(self._title_fetcher(url) or "")
            except Exception:
                name = ""
        if not name:
            name = clean_pack_name(fallback_name or "")
        if not name:
            name = clean_pack_name(fallback_pack_name(url))
        return name or "链接游戏"

    # ------------------------------------------------------------- tracking
    @staticmethod
    def record_path(workspace: Path) -> Path:
        return Path(workspace) / AUTO_PACK_RECORD

    def _read_record(self, workspace: Path) -> dict | None:
        record = self.record_path(workspace)
        if not record.is_file():
            return None
        try:
            data = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _is_auto_pack_for_url(archive: Path, url: str) -> bool:
        """True only for packs created by this auto-pack feature for ``url``."""
        try:
            with zipfile.ZipFile(archive, "r") as bundle:
                manifests = [
                    name for name in bundle.namelist() if name.endswith("/manifest.json")
                ]
                if len(manifests) != 1:
                    return False
                manifest = json.loads(
                    bundle.read(manifests[0]).decode("utf-8-sig")
                )
            if not isinstance(manifest, dict):
                return False
            game = manifest.get("game")
            note = manifest.get("note")
            return (
                isinstance(game, dict)
                and game.get("source_url") == url
                and isinstance(note, str)
                and AUTO_PACK_NOTE_PREFIX in note
            )
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            return False

    def _old_auto_packs(self, workspace: Path, url: str, keep: Path) -> list[Path]:
        keep_resolved = keep.resolve()
        found: dict[Path, Path] = {}

        data = self._read_record(workspace)
        if data and data.get("archive"):
            archive = Path(str(data["archive"]))
            if archive.is_file() and archive.resolve() != keep_resolved:
                if self._is_auto_pack_for_url(archive, url):
                    found[archive.resolve()] = archive

        directory = self._output_dir()
        try:
            candidates = list(directory.glob("*.zip"))
        except OSError:
            candidates = []
        for archive in candidates:
            if archive.resolve() == keep_resolved:
                continue
            if archive.resolve() in found:
                continue
            if self._is_auto_pack_for_url(archive, url):
                found[archive.resolve()] = archive
        return list(found.values())

    def _write_record(self, workspace: Path, url: str, result: PackResult) -> None:
        record = {
            "url": url,
            "name": result.name,
            "archive": str(result.archive_path),
            "sidecar": str(result.sidecar_path),
            "sha256": result.archive_sha256,
            "file_count": result.file_count,
            "swf_count": result.swf_count,
            "packed_at": _now_iso(),
        }
        temp = self.record_path(workspace).with_suffix(".json.tmp")
        temp.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(self.record_path(workspace))

    def _remove_old_auto_packs(self, workspace: Path, url: str, keep: Path) -> None:
        for archive in self._old_auto_packs(workspace, url, keep):
            sidecar = Path(str(archive) + ".sha256")
            for path in (archive, sidecar):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logging.warning("自动打包：无法删除旧自动包 %s", path)

    # ---------------------------------------------------------------- pack
    def pack(
        self,
        workspace: Path,
        url: str,
        *,
        fallback_name: str | None = None,
        fetch_title: bool = True,
    ) -> PackResult:
        """Pack the current workspace state and keep only this new auto-pack."""
        workspace = Path(workspace)
        missing = self.missing_runtime_files(workspace)
        if missing:
            raise LinkPackError(
                "链接游戏的运行文件不完整，无法自动打包。缺少："
                + "、".join(missing)
            )
        name = self._choose_name(url, fallback_name, fetch_title)
        output = self._unique_output_path(name)
        try:
            result = pack_game_dir(
                workspace / "out",
                output=output,
                name=name,
                source_url=url,
                note=AUTO_PACK_NOTE,
            )
        except (ArchiveError, OSError) as exc:
            raise LinkPackError(f"自动打包失败：{exc}") from exc
        if result is None:
            raise LinkPackError("打包器没有返回结果。")
        # The new ZIP was fully written and passed the packer's self-check.
        try:
            self._write_record(workspace, url, result)
        except OSError as exc:
            logging.warning("自动打包：写入记录失败 %s", exc)
        self._remove_old_auto_packs(workspace, url, result.archive_path)
        return result


__all__ = [
    "AUTO_PACK_NOTE",
    "AUTO_PACK_NOTE_PREFIX",
    "AUTO_PACK_RECORD",
    "LinkPackError",
    "LinkPacker",
    "clean_pack_name",
    "fallback_pack_name",
    "fetch_link_title",
]
