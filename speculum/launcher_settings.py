"""Persistent settings for the desktop launcher.

Settings live in the per-user application data directory.  Runtime caches and
archive files are kept elsewhere so the launcher never needs to write into the
packed ZIP files or the project's ``out`` directory.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "Speculum4399"


def app_data_dir() -> Path:
    override = os.environ.get("SPECULUM_LAUNCHER_DATA")
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def settings_path() -> Path:
    return app_data_dir() / "launcher.json"


def index_path() -> Path:
    return app_data_dir() / "library_index.json"


def read_dotenv(path: Path) -> dict[str, str]:
    """Small .env reader, sufficient for the paths used by this project."""
    result: dict[str, str] = {}
    if not path.is_file():
        return result
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return result
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        # .env values may escape Windows backslashes.
        if "\\" in value:
            value = value.replace("\\\\", "\\")
        result[key] = value
    return result


def detect_flash_player(project_root: Path = PROJECT_ROOT) -> str:
    values = read_dotenv(project_root / ".env")
    candidates = [
        values.get("FLASH_PLAYER_PATH", ""),
        str(project_root / "tools" / "flashplayer_32_sa.exe"),
        str(project_root / "tools" / "flashplayer_32_sa_debug.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    return candidates[0] or ""


@dataclass
class LauncherConfig:
    library_dirs: list[str] = field(
        default_factory=lambda: [str((PROJECT_ROOT / "packs").resolve())]
    )
    runtime_cache_dir: str = field(
        default_factory=lambda: str((PROJECT_ROOT / "runtime_cache").resolve())
    )
    flash_player_path: str = ""
    flex_path: str = ""
    playerglobal_home: str = ""
    manual_entries: dict[str, str] = field(default_factory=dict)
    last_link_url: str = ""

    @classmethod
    def load(cls) -> "LauncherConfig":
        config = cls()
        path = settings_path()
        if not path.is_file():
            config.flash_player_path = detect_flash_player()
            return config
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            config.flash_player_path = detect_flash_player()
            return config
        if not isinstance(data, dict):
            config.flash_player_path = detect_flash_player()
            return config
        dirs = data.get("library_dirs")
        if isinstance(dirs, list) and dirs:
            config.library_dirs = [str(Path(value).expanduser().resolve()) for value in dirs]
        if data.get("runtime_cache_dir"):
            config.runtime_cache_dir = str(
                Path(data["runtime_cache_dir"]).expanduser().resolve()
            )
        if data.get("flash_player_path"):
            config.flash_player_path = str(data["flash_player_path"])
        if data.get("flex_path"):
            config.flex_path = str(data["flex_path"])
        if data.get("playerglobal_home"):
            config.playerglobal_home = str(data["playerglobal_home"])
        if isinstance(data.get("manual_entries"), dict):
            config.manual_entries = {
                str(key): str(value) for key, value in data["manual_entries"].items()
            }
        if isinstance(data.get("last_link_url"), str):
            config.last_link_url = data["last_link_url"]
        if not config.flash_player_path:
            config.flash_player_path = detect_flash_player()
        if not config.flex_path:
            values = read_dotenv(PROJECT_ROOT / ".env")
            config.flex_path = values.get("FLEX_PATH", "")
        if not config.playerglobal_home:
            values = read_dotenv(PROJECT_ROOT / ".env")
            config.playerglobal_home = values.get("PLAYERGLOBAL_HOME", "")
        return config

    def save(self) -> None:
        path = settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"
        fd, temp_name = tempfile.mkstemp(
            prefix="launcher.", suffix=".tmp", dir=str(path.parent)
        )
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            temp_path.write_text(payload, encoding="utf-8")
            os.replace(temp_path, path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise

    @property
    def cache_root(self) -> Path:
        return Path(self.runtime_cache_dir).expanduser().resolve()

    @property
    def flash_player(self) -> Path | None:
        if not self.flash_player_path:
            return None
        return Path(self.flash_player_path).expanduser().resolve()
