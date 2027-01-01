"""Scan and index Speculum preservation packs without touching the archives."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from speculum.launcher_settings import index_path


FORMAT_ID = "speculum-preservation-pack"


class PackReadError(RuntimeError):
    pass


@dataclass
class PackInfo:
    path: str
    archive_name: str
    archive_size: int
    archive_mtime: float
    name: str
    created_local: str = ""
    created_utc: str = ""
    note: str = ""
    source_url: str = ""
    format_version: int = 1
    total_files: int = 0
    game_files: int = 0
    swf_count: int = 0
    injection_files: int = 0
    injection_kind: str = ""
    injection_bundled: bool = False
    launch_mode: str = "none"
    launch_entry: str = ""
    launch_candidates: list[str] = field(default_factory=list)
    launch_config: str = ""
    launch_injection_entry: str = ""
    launch_working_dir: str = "game"
    verified: bool = False
    verified_sha256: str = ""
    verified_at: str = ""
    archive_sha256: str = ""
    error: str = ""

    @property
    def status(self) -> str:
        if self.error:
            return "invalid"
        return "verified" if self.verified else "unverified"

    @property
    def injection_label(self) -> str:
        if not self.injection_bundled:
            return "无动态注入"
        return "Python/SWFUtil 动态注入"

    @property
    def launch_label(self) -> str:
        return {
            "runtime": "动态注入启动",
            "swf": "直接启动 SWF",
            "choose": "选择 SWF 启动",
            "none": "没有入口",
        }.get(self.launch_mode, self.launch_mode)

    def matches(self, query: str) -> bool:
        tokens = [token.casefold() for token in query.split() if token.strip()]
        if not tokens:
            return True
        haystack = "\n".join(
            [
                self.name,
                self.archive_name,
                self.path,
                self.note or "",
                self.source_url or "",
                self.launch_label,
                self.injection_label,
            ]
        ).casefold()
        return all(token in haystack for token in tokens)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PackInfo":
        allowed = {field_name for field_name in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in data.items() if key in allowed})


@dataclass
class ScanResult:
    packs: list[PackInfo] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)


def _find_manifest(archive: zipfile.ZipFile, archive_path: Path) -> tuple[str, str]:
    names = archive.namelist()
    candidates = [
        name
        for name in names
        if name.count("/") == 1 and name.endswith("/manifest.json")
    ]
    if len(candidates) != 1:
        raise PackReadError("找不到唯一的根目录 manifest.json，可能不是本项目的收藏包")
    manifest_name = candidates[0]
    root = manifest_name[: -len("/manifest.json")]
    if root.startswith("/") or ".." in Path(root).parts:
        raise PackReadError("归档根目录不安全")
    return root, manifest_name


def _safe_rel(value: str) -> bool:
    return bool(value) and not value.startswith("/") and ".." not in Path(value).parts


def _normalize_launch(
    manifest: dict[str, Any],
    all_paths: set[str],
    game_swfs: list[str],
) -> dict[str, Any]:
    def valid_rel(value: Any) -> bool:
        return isinstance(value, str) and _safe_rel(value)

    raw = manifest.get("launch")
    if isinstance(raw, dict):
        mode = str(raw.get("mode") or "none")
        if mode == "runtime":
            required = raw.get("requires")
            if not isinstance(required, list):
                required = [
                    "game/game.json",
                    "game/Main.swf",
                    "game/Game.swf",
                    "injection/main.py",
                ]
            if all(valid_rel(item) and item in all_paths for item in required):
                return {
                    "mode": "runtime",
                    "entry": str(raw.get("entry") or "game/Main.swf"),
                    "config": str(raw.get("config") or "game/game.json"),
                    "injection_entry": str(
                        raw.get("injection_entry") or "injection/main.py"
                    ),
                    "working_dir": "game",
                }
        elif mode == "swf":
            entry = raw.get("entry")
            if valid_rel(entry) and entry in game_swfs:
                return {
                    "mode": "swf",
                    "entry": entry,
                    "working_dir": str(Path(entry).parent).replace("\\", "/"),
                }
        elif mode == "choose":
            entries = raw.get("entries")
            if isinstance(entries, list):
                entries = [
                    entry
                    for entry in entries
                    if valid_rel(entry) and entry in game_swfs
                ]
                if entries:
                    return {
                        "mode": "choose",
                        "entries": entries,
                        "working_dir": "game",
                    }
        elif mode == "none":
            return {"mode": "none", "entries": []}

    # Compatibility fallback for early packs that have no launch block.
    runtime_required = [
        "game/game.json",
        "game/Main.swf",
        "game/Game.swf",
        "injection/main.py",
    ]
    if all(path in all_paths for path in runtime_required):
        return {
            "mode": "runtime",
            "entry": "game/Main.swf",
            "config": "game/game.json",
            "injection_entry": "injection/main.py",
            "working_dir": "game",
        }
    if len(game_swfs) == 1:
        entry = game_swfs[0]
        return {
            "mode": "swf",
            "entry": entry,
            "working_dir": str(Path(entry).parent).replace("\\", "/"),
        }
    if game_swfs:
        return {"mode": "choose", "entries": game_swfs, "working_dir": "game"}
    return {"mode": "none", "entries": []}


def read_pack_info(pack_path: Path) -> PackInfo:
    pack_path = pack_path.expanduser().resolve()
    stat = pack_path.stat()
    try:
        archive = zipfile.ZipFile(pack_path, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackReadError(f"无法作为 ZIP 打开: {exc}") from exc
    try:
        with archive:
            root, manifest_name = _find_manifest(archive, pack_path)
            try:
                manifest = json.loads(archive.read(manifest_name).decode("utf-8-sig"))
            except (KeyError, OSError, ValueError, UnicodeDecodeError) as exc:
                raise PackReadError(f"manifest.json 无法读取: {exc}") from exc
            if not isinstance(manifest, dict):
                raise PackReadError("manifest.json 不是对象")
            if manifest.get("format") != FORMAT_ID:
                raise PackReadError("manifest format 不匹配")

            files = manifest.get("files")
            if not isinstance(files, list):
                raise PackReadError("manifest 缺少 files 列表")
            all_paths = {
                entry.get("path", "")
                for entry in files
                if isinstance(entry, dict) and isinstance(entry.get("path"), str)
            }
            game_entries = [
                entry
                for entry in files
                if isinstance(entry, dict) and entry.get("role") == "game"
            ]
            game_swfs = sorted(
                entry["path"]
                for entry in game_entries
                if str(entry.get("path", "")).lower().endswith(".swf")
            )
            injection_entries = [
                entry
                for entry in files
                if isinstance(entry, dict) and entry.get("role") == "injection"
            ]
            launch = _normalize_launch(manifest, all_paths, game_swfs)
            counts = manifest.get("counts") or {}
            injection = manifest.get("injection") or {}
            source = manifest.get("game") or {}
            name = str(manifest.get("name") or pack_path.stem)
            info = PackInfo(
                path=str(pack_path),
                archive_name=pack_path.name,
                archive_size=stat.st_size,
                archive_mtime=stat.st_mtime,
                name=name,
                created_local=str(manifest.get("created_local") or ""),
                created_utc=str(manifest.get("created_utc") or ""),
                note=str(manifest.get("note") or ""),
                source_url=str(source.get("source_url") or ""),
                format_version=int(manifest.get("format_version") or 1),
                total_files=int(counts.get("files") or len(files)),
                game_files=len(game_entries),
                swf_count=len(game_swfs),
                injection_files=len(injection_entries),
                injection_kind=str(injection.get("kind") or ""),
                injection_bundled=bool(
                    injection.get("bundled", bool(injection_entries))
                ),
                launch_mode=launch["mode"],
                launch_entry=str(launch.get("entry") or ""),
                launch_candidates=[
                    str(candidate) for candidate in launch.get("entries", [])
                ]
                + ([str(launch["entry"])] if launch.get("entry") else []),
                launch_config=str(launch.get("config") or ""),
                launch_injection_entry=str(launch.get("injection_entry") or ""),
                launch_working_dir=str(launch.get("working_dir") or "game"),
            )
            return info
    except zipfile.BadZipFile as exc:
        raise PackReadError(f"ZIP 损坏: {exc}") from exc


class PackCatalog:
    """Pack metadata index, persisted outside the archive directories."""

    def __init__(self, cache_path: Path | None = None):
        self.cache_path = Path(cache_path) if cache_path is not None else index_path()
        self._data: dict[str, Any] = {"version": 1, "packs": {}}
        self._load()

    def _load(self) -> None:
        if not self.cache_path.is_file():
            return
        try:
            loaded = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(loaded, dict) and isinstance(loaded.get("packs"), dict):
            self._data = loaded

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, ensure_ascii=False, indent=2) + "\n"
        fd, temp_name = tempfile.mkstemp(
            prefix="library.", suffix=".tmp", dir=str(self.cache_path.parent)
        )
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            temp_path.write_text(payload, encoding="utf-8")
            os.replace(temp_path, self.cache_path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    def scan(self, directories: list[str | Path]) -> ScanResult:
        result = ScanResult()
        seen: set[str] = set()
        scanned_dirs: set[Path] = set()
        for directory in directories:
            dir_path = Path(directory).expanduser().resolve()
            if not dir_path.is_dir():
                result.errors.append((str(dir_path), "收藏目录不存在"))
                continue
            scanned_dirs.add(dir_path)
            for zip_path in sorted(dir_path.glob("*.zip"), key=lambda p: p.name.casefold()):
                key = str(zip_path.resolve())
                if key in seen:
                    continue
                seen.add(key)
                try:
                    stat = zip_path.stat()
                    entry = self._data["packs"].get(key)
                    if (
                        isinstance(entry, dict)
                        and entry.get("mtime_ns") == stat.st_mtime_ns
                        and entry.get("size") == stat.st_size
                        and isinstance(entry.get("info"), dict)
                    ):
                        info = PackInfo.from_dict(entry["info"])
                        info.archive_mtime = stat.st_mtime
                        info.archive_size = stat.st_size
                    else:
                        info = read_pack_info(zip_path)
                        self._data["packs"][key] = {
                            "mtime_ns": stat.st_mtime_ns,
                            "size": stat.st_size,
                            "info": info.to_dict(),
                        }
                    result.packs.append(info)
                except (OSError, PackReadError) as exc:
                    result.errors.append((str(zip_path), str(exc)))
                    self._data["packs"].pop(key, None)
        for key in list(self._data["packs"]):
            path = Path(key)
            if path.parent in scanned_dirs and not path.is_file():
                self._data["packs"].pop(key, None)
        result.packs.sort(
            key=lambda item: (item.created_utc or "", item.name.casefold()), reverse=True
        )
        self._save()
        return result

    def mark_verified(self, pack: PackInfo, verified_at: str) -> None:
        """Persist a successful verification for the current archive bytes."""
        pack.verified = True
        pack.verified_at = verified_at
        pack.error = ""
        self.mark_fields(pack)

    def mark_invalid(self, pack: PackInfo, message: str) -> None:
        pack.verified = False
        pack.error = message
        self.mark_fields(pack)

    def mark_fields(self, pack: PackInfo) -> None:
        key = str(Path(pack.path).resolve())
        entry = self._data["packs"].get(key)
        if not isinstance(entry, dict):
            return
        entry["info"] = pack.to_dict()
        self._save()
