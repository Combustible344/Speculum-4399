"""Build portable preservation packs for collected Flash games.

The packer deliberately uses only the Python standard library so that it can
still create and verify archives if the original development environment or
third-party toolchains are gone.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FORMAT_ID = "speculum-preservation-pack"
FORMAT_VERSION = 1
TOOL_NAME = "Speculum-4399 preservation packer"
TOOL_VERSION = "1.0"

JUNK_DIR_NAMES = {
    ".git",
    ".venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".idea",
    ".vscode",
}
JUNK_FILE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
JUNK_SUFFIXES = {".pyc", ".pyo"}

INJECTION_FILES = [
    "main.py",
    "requirements.txt",
    ".env.example",
    "LICENSE",
    "speculum/resolve_swf_url.py",
    "speculum/swfutil.py",
    "speculum/bridge_server.py",
    "speculum/xinput.py",
    "backends/annotation.py",
    "backends/handler.py",
    "backends/server.py",
    "backends/private/__init__.py",
    "backends/private/zmxy3.py",
    "swfutil/pom.xml",
    "swfutil/libs/ffdec_lib.jar",
    "out/swfutil/swfutil-1.0-jar-with-dependencies.jar",
]
INJECTION_DIRS = [
    "core",
    "external",
    "swfutil/src/main",
]

INVALID_WINDOWS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
GENERATED_PACK_RE = re.compile(r"_存档_\d{8}-\d{6}\.zip(?:\.sha256)?$", re.IGNORECASE)

EXTERNAL_TOOLS = [
    {
        "name": "Python",
        "version": "3.9+",
        "bundled": False,
        "purpose": "run pack_game.py, verify_pack.py and the Python injector",
    },
    {
        "name": "Java",
        "version": "11",
        "bundled": False,
        "purpose": "run swfutil.jar and the Flex compiler",
    },
    {
        "name": "Apache Flex SDK",
        "version": "4.16.1",
        "bundled": False,
        "purpose": "compile the ActionScript injection projects",
    },
    {
        "name": "Adobe Flash Player Standalone",
        "version": "32",
        "bundled": False,
        "purpose": "run SWF files offline",
    },
    {
        "name": "JPEXS Free Flash Decompiler",
        "version": "20.1.0",
        "bundled": False,
        "purpose": "FFDec library used by swfutil to inspect and merge SWFs",
    },
]


class ArchiveError(RuntimeError):
    """A user-facing packaging or verification error."""


@dataclass
class FileSpec:
    rel: str
    role: str
    source: Path | None = None
    data: bytes | None = None
    category: str = ""

    def __post_init__(self) -> None:
        self.rel = self.rel.replace("\\", "/").lstrip("/")
        if not self.category:
            if self.source is not None:
                self.category = category_for(self.source)
            else:
                self.category = "other"
        if self.source is None and self.data is None:
            raise ValueError("FileSpec requires source or data")


@dataclass
class PackResult:
    archive_path: Path
    sidecar_path: Path
    root_name: str
    name: str
    file_count: int
    swf_count: int
    archive_sha256: str


def _lower_suffix(path: Path) -> str:
    return path.suffix.lower()


def category_for(path: Path) -> str:
    suffix = _lower_suffix(path)
    return {
        ".swf": "swf",
        ".py": "python",
        ".as": "actionscript",
        ".kt": "kotlin",
        ".jar": "jar",
        ".png": "image",
        ".jpg": "image",
        ".jpeg": "image",
        ".gif": "image",
        ".md": "doc",
        ".txt": "text",
        ".json": "json",
        ".xml": "xml",
        ".html": "html",
        ".htm": "html",
        ".bin": "binary",
        ".zip": "archive",
    }.get(suffix, "other")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sanitize_filename(value: str) -> str:
    value = INVALID_WINDOWS_CHARS.sub("_", value).strip().rstrip(". ")
    value = value[:80]
    if not value:
        value = "game"
    if value.upper().split(".")[0] in {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        "COM1",
        "COM2",
        "COM3",
        "COM4",
        "COM5",
        "COM6",
        "COM7",
        "COM8",
        "COM9",
        "LPT1",
        "LPT2",
        "LPT3",
        "LPT4",
        "LPT5",
        "LPT6",
        "LPT7",
        "LPT8",
        "LPT9",
    }:
        value = "_" + value
    return value


def _zip_datetime(timestamp: float) -> tuple[int, int, int, int, int, int]:
    moment = datetime.fromtimestamp(timestamp)
    if moment.year < 1980:
        return (1980, 1, 1, 0, 0, 0)
    if moment.year > 2107:
        return (2107, 12, 31, 23, 59, 58)
    return (
        moment.year,
        moment.month,
        moment.day,
        moment.hour,
        moment.minute,
        moment.second - (moment.second % 2),
    )


def _iso_utc(timestamp: float) -> str:
    return (
        datetime.fromtimestamp(timestamp, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _path_is_junk(relative: str) -> bool:
    parts = Path(relative).parts
    if any(part in JUNK_DIR_NAMES for part in parts):
        return True
    if parts and parts[-1] in JUNK_FILE_NAMES:
        return True
    return Path(relative).suffix.lower() in JUNK_SUFFIXES


def _matches_pattern(relative: str, patterns: list[str]) -> bool:
    relative = relative.replace("\\", "/")
    for raw in patterns:
        pattern = raw.replace("\\", "/").strip()
        if not pattern:
            continue
        if pattern.endswith("/"):
            prefix = pattern.rstrip("/")
            if relative == prefix or relative.startswith(prefix + "/"):
                return True
        if fnmatch.fnmatchcase(relative, pattern):
            return True
    return False


def _is_generated_pack_artifact(path: Path) -> bool:
    """Archives previously produced by this tool are never inputs themselves."""
    return bool(GENERATED_PACK_RE.search(path.name))


def _walk_tree(
    root: Path,
    *,
    patterns: list[str],
    skip_resolved: set[Path],
    warnings: list[str],
    predicate,
) -> list[tuple[str, Path]]:
    root = root.resolve()
    found: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        directory = Path(dirpath)
        relative_dir = directory.relative_to(root)
        kept_dirs: list[str] = []
        for name in sorted(dirnames):
            child = directory / name
            rel_dir = (relative_dir / name).as_posix()
            if name in JUNK_DIR_NAMES:
                continue
            if child.is_symlink():
                warnings.append(f"跳过符号链接目录: {child}")
                continue
            if _matches_pattern(rel_dir, patterns):
                continue
            kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            relative = (relative_dir / name).as_posix()
            if _path_is_junk(relative) or _matches_pattern(relative, patterns):
                continue
            path = directory / name
            if path.is_symlink():
                warnings.append(f"跳过符号链接文件: {path}")
                continue
            if not predicate(path):
                continue
            if path.resolve() in skip_resolved:
                continue
            found.append((relative, path))
    return sorted(found, key=lambda item: item[0])


def _spec_from_file(
    rel: str,
    role: str,
    source: Path | None = None,
    data: bytes | None = None,
    category: str = "",
) -> FileSpec:
    return FileSpec(rel=rel, role=role, source=source, data=data, category=category)


def _add_tree(
    specs: list[FileSpec],
    *,
    repo_root: Path,
    source_rel: str,
    dest_prefix: str,
    role: str,
    warnings: list[str],
    globs: list[str] | None = None,
) -> None:
    source = repo_root / source_rel
    if source.is_file():
        specs.append(
            _spec_from_file(
                f"{dest_prefix}/{source_rel}", role, source=source
            )
        )
        return
    if source.is_dir():
        entries = _walk_tree(
            source,
            patterns=[],
            skip_resolved=set(),
            warnings=warnings,
            predicate=lambda _path: True,
        )
        for rel, path in entries:
            specs.append(
                _spec_from_file(
                    f"{dest_prefix}/{source_rel}/{rel}", role, source=path
                )
            )
        return
    if globs:
        matches = sorted(
            path
            for pattern in globs
            for path in repo_root.glob(pattern)
            if path.is_file()
        )
        for path in matches:
            rel = path.relative_to(repo_root).as_posix()
            specs.append(_spec_from_file(f"{dest_prefix}/{rel}", role, source=path))
        return
    warnings.append(f"注入工程中未找到: {source_rel}")


def _collect_injection_specs(
    repo_root: Path, warnings: list[str]
) -> list[FileSpec]:
    specs: list[FileSpec] = []
    for rel in INJECTION_FILES:
        _add_tree(
            specs,
            repo_root=repo_root,
            source_rel=rel,
            dest_prefix="injection",
            role="injection",
            warnings=warnings,
        )
    for rel in INJECTION_DIRS:
        _add_tree(
            specs,
            repo_root=repo_root,
            source_rel=rel,
            dest_prefix="injection",
            role="injection",
            warnings=warnings,
        )
    return specs


def _collect_extra_specs(extra_paths: list[Path], warnings: list[str]) -> list[FileSpec]:
    specs: list[FileSpec] = []
    destinations: dict[str, tuple[str, Path]] = {}
    for raw in extra_paths:
        path = raw.expanduser()
        if not path.exists():
            raise ArchiveError(f"--extra 路径不存在: {raw}")
        path = path.resolve()
        if path.is_file():
            prefix = "extra"
            entries = [(path.name, path)]
        elif path.is_dir():
            prefix = f"extra/{path.name}"
            entries = _walk_tree(
                path,
                patterns=[],
                skip_resolved=set(),
                warnings=warnings,
                predicate=lambda _candidate: True,
            )
        else:
            raise ArchiveError(f"--extra 路径不是普通文件或目录: {raw}")
        for rel, source in entries:
            dest = f"{prefix}/{rel}".replace("//", "/")
            folded = dest.casefold()
            if folded in destinations:
                previous = destinations[folded]
                raise ArchiveError(
                    "--extra 产生重名路径: "
                    f"{dest} ({source} 与 {previous[1]})；请改名或分开放置"
                )
            destinations[folded] = (dest, source)
            specs.append(_spec_from_file(dest, "extra", source=source))
    return specs


def _detect_launch(specs: list[FileSpec]) -> dict:
    """Describe how a future launcher can start this package.

    Older packs have no ``launch`` block; the launcher repeats these same
    checks as a compatibility fallback.
    """
    rels = {spec.rel for spec in specs}
    game_swfs = sorted(
        spec.rel
        for spec in specs
        if spec.role == "game" and spec.category == "swf"
    )
    runtime_files = [
        "game/game.json",
        "game/Main.swf",
        "game/Game.swf",
    ]
    has_dynamic_injection = "injection/main.py" in rels
    if has_dynamic_injection and all(path in rels for path in runtime_files):
        return {
            "mode": "runtime",
            "entry": "game/Main.swf",
            "config": "game/game.json",
            "working_dir": "game",
            "injection_entry": "injection/main.py",
            "requires": runtime_files + ["injection/main.py"],
        }
    if len(game_swfs) == 1:
        return {
            "mode": "swf",
            "entry": game_swfs[0],
            "working_dir": str(Path(game_swfs[0]).parent).replace("\\", "/"),
        }
    if game_swfs:
        return {
            "mode": "choose",
            "entries": game_swfs,
            "working_dir": "game",
        }
    return {"mode": "none", "entries": []}


def _resolve_archive_path(
    *,
    project_root: Path,
    game_dir: Path,
    name: str,
    output: Path | None,
    force: bool,
    now: datetime,
) -> tuple[Path, str]:
    safe_name = _sanitize_filename(name or game_dir.name)
    default_filename = f"{safe_name}_存档_{now.strftime('%Y%m%d-%H%M%S')}.zip"
    if output is None:
        archive = project_root / "packs" / default_filename
    else:
        raw = output.expanduser()
        raw_text = str(output)
        if raw.exists() and raw.is_dir():
            archive = raw / default_filename
        elif raw_text.endswith(("/", "\\")):
            archive = raw / default_filename
        elif raw.suffix.lower() == ".zip":
            archive = raw
        else:
            archive = raw / default_filename
    archive = archive.resolve()
    if archive.exists() and archive.is_dir():
        raise ArchiveError(f"输出路径是一个目录，不是 ZIP 文件: {archive}")
    if archive.exists() and not force:
        raise ArchiveError(f"输出文件已存在: {archive}（加 --force 覆盖）")
    return archive, archive.stem


def _build_restore_markdown(
    *,
    name: str,
    created_local: str,
    root_name: str,
    archive_name: str,
    game_dir: Path,
    role_counts: Counter,
    swf_count: int,
    extra_specs: list[FileSpec],
    game_only: bool,
    source_url: str | None,
    note: str | None,
) -> str:
    mode_text = (
        "仅游戏文件（--game-only，不附注入工程）"
        if game_only
        else "游戏文件 + 项目原生 Python/SWFUtil 动态注入工程"
    )
    rows: list[str] = []
    rows.append(
        f"| `game/` | 收集到的游戏文件（全部 SWF 及同目录其它资源） | {role_counts.get('game', 0)} |"
    )
    if not game_only:
        rows.append(
            f"| `injection/` | 项目的 Python/SWFUtil 动态注入工程 | {role_counts.get('injection', 0)} |"
        )
    if extra_specs:
        rows.append(
            f"| `extra/` | 打包时额外加入的文件 | {role_counts.get('extra', 0)} |"
        )
    rows.append("| 根目录 | `manifest.json`、`checksums.sha256`、`README_RESTORE.md`、`verify_pack.py` | 4 |")

    source_url_text = (
        f"\n- 原始来源：{source_url}" if source_url else ""
    )
    note_text = f"\n- 备注：{note}" if note else ""
    extra_note = (
        "\n`extra/` 是你打包时用 `--extra` 明确加入的文件，可能包含工具链、环境文件或其它资料。"
        if extra_specs
        else ""
    )
    return f"""# {name} · 游戏收藏归档

- 生成时间（本地）：{created_local}
- 归档内根目录：`{root_name}/`
- 归档文件名：`{archive_name}`
- 打包时输入目录（仅作来源记录）：`{game_dir}`
- 内容范围：{mode_text}{source_url_text}{note_text}

本归档把游戏原始文件与这个项目的注入工程放在一起，用于防止原站点、下载链接或本地文件日后消失。

## 目录内容

| 目录 | 内容 | 文件数 |
|---|---|---:|
{chr(10).join(rows)}

- 游戏文件数：{role_counts.get('game', 0)}，其中 `.swf`：{swf_count}
- 文件清单、大小、SHA256、生成时间和内容范围在 `manifest.json`
- 每个文件的 SHA256 在 `checksums.sha256`
{extra_note}

## 验证完整性

解压后在本目录运行：

```text
python verify_pack.py
```

它会按 `manifest.json` 逐个核对文件大小和 SHA256，并核对 `checksums.sha256`。全部一致时退出码为 0 并打印 `OK: ...`。

压缩包旁边还有 `{archive_name}.sha256`，用于核对 ZIP 整体是否被传坏；可用 `certutil -hashfile "{archive_name}" SHA256`（Windows）或 `sha256sum "{archive_name}"`（Linux/macOS）比对。

## 如何还原和使用

1. 原始文件：`game/` 保留了你收集时的目录结构和全部游戏文件，其中包含全部 SWF。请优先留存这一目录。
2. 注入方式：`injection/` 是这个项目原生的 **Python + SWFUtil 动态注入工程**。它通过 `main.py init` 下载/解包游戏，编译通用拦截器与 loader，再用 `swfutil` 把拦截器注入游戏副本，并在 `run` 时通过本地代理和 Flash Player 在运行时拦截；它不以手工修改游戏 AS 并重新编译的方式来注入。
3. 运行这个注入工程需要 Python、Java 11、Apache Flex 4.16.1、Flash Player Standalone 和 Playwright Chromium；如使用本地媒体文件，还需要可用的 FFDec 库（`swfutil/libs/ffdec_lib.jar` 已随包保存，构建好的 `swfutil.jar` 也已保存）。
4. 典型用法：进入 `injection/`，安装 `requirements.txt`，把 `.env.example` 复制为 `.env` 并填写本机路径，然后运行 `python main.py init <url>` 和 `python main.py run`。项目自身的 `.env` 不会自动打包，因为里面通常是本机绝对路径。
5. 本包不包含本游戏的反编译 AS、静态改写的游戏源码、`repack.py`、`SniperStub.as` 或为静态重新打包准备的源码；`game/` 里的 SWF 均按原样保存。
6. 第三方工具链默认不包含，只记录了版本和用途；如需一并保存，请重新打包时用 `--extra PATH` 加入。

## 未默认打包的内容

- 注入工程快照不会包含项目自身的 `.env`、`.venv/`、`.git/`、`__pycache__/`
- 游戏目录默认完整保留你输入的目录内容，只会跳过 `.git/`、`.venv/`、`__pycache__/`、`Thumbs.db`、`.DS_Store` 等常见环境/垃圾文件；可用 `--swf-only` 或 `--exclude` 缩小范围
- 大型第三方工具：JDK、Flex SDK、FFDec、Flash Player（如需保存，请在重新打包时用 `--extra PATH` 加入）
- 静态修改游戏 AS 的专用工具链、反编译源码和调试/测试脚本不属于本包的动态注入工程，因此不会打入 `injection/`

这些排除项不影响 `game/` 中原始 SWF 的完整性。归档内部文件列表和每个文件哈希请看 `manifest.json`。
"""


VERIFY_SCRIPT = r'''#!/usr/bin/env python3
"""Verify this Speculum preservation pack (standard library only)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MB = 1024 * 1024


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(MB), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative(value: str) -> bool:
    if not value or value.startswith("/") or "\\" in value:
        return False
    return ".." not in Path(value).parts


def main() -> int:
    errors = []
    manifest_path = ROOT / "manifest.json"
    if not manifest_path.is_file():
        print("ERROR: manifest.json not found", file=sys.stderr)
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: cannot read manifest.json:", exc, file=sys.stderr)
        return 1
    if manifest.get("format") != "speculum-preservation-pack":
        errors.append("manifest format mismatch")

    files = manifest.get("files", [])
    checked = 0
    for item in files:
        rel = item.get("path", "")
        if not safe_relative(rel):
            errors.append("unsafe path in manifest: " + rel)
            continue
        path = (ROOT / rel).resolve()
        try:
            path.relative_to(ROOT)
        except ValueError:
            errors.append("path escapes pack root: " + rel)
            continue
        if not path.is_file():
            errors.append("missing file: " + rel)
            continue
        try:
            size = path.stat().st_size
            actual = sha256(path)
        except OSError as exc:
            errors.append("cannot read " + rel + ": " + str(exc))
            continue
        if size != item.get("size"):
            errors.append("size mismatch: " + rel)
        if actual != item.get("sha256"):
            errors.append("sha256 mismatch: " + rel)
        checked += 1

    checksums = ROOT / "checksums.sha256"
    if not checksums.is_file():
        errors.append("missing checksums.sha256")
    else:
        for line_no, raw in enumerate(checksums.read_text(encoding="utf-8").splitlines(), 1):
            if not raw.strip():
                continue
            try:
                expected, rel = raw.split("  ", 1)
            except ValueError:
                errors.append("bad checksum line " + str(line_no))
                continue
            if not safe_relative(rel):
                errors.append("unsafe checksum path: " + rel)
                continue
            path = (ROOT / rel).resolve()
            try:
                path.relative_to(ROOT)
            except ValueError:
                errors.append("checksum path escapes root: " + rel)
                continue
            if not path.is_file():
                errors.append("missing checksummed file: " + rel)
                continue
            if sha256(path) != expected:
                errors.append("checksum mismatch: " + rel)

    if errors:
        print("FAILED: " + str(len(errors)) + " problem(s)")
        for error in errors:
            print("  - " + error)
        return 1
    print("OK: " + str(checked) + " files verified; manifest and checksums match.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def _write_bytes_entry(
    archive: zipfile.ZipFile,
    arcname: str,
    data: bytes,
    compression: int,
    mtime: float,
) -> dict:
    info = zipfile.ZipInfo(arcname, date_time=_zip_datetime(mtime))
    info.compress_type = compression
    archive.writestr(info, data)
    return {
        "path": arcname,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "modified_utc": _iso_utc(mtime),
    }


def _write_source_entry(
    archive: zipfile.ZipFile,
    arcname: str,
    source: Path,
    compression: int,
) -> dict:
    stat = source.stat()
    info = zipfile.ZipInfo(arcname, date_time=_zip_datetime(stat.st_mtime))
    info.compress_type = compression
    digest = hashlib.sha256()
    total = 0
    with source.open("rb") as src, archive.open(info, "w", force_zip64=True) as dst:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
            dst.write(chunk)
            total += len(chunk)
    return {
        "path": arcname,
        "size": total,
        "sha256": digest.hexdigest(),
        "modified_utc": _iso_utc(stat.st_mtime),
    }


def _manifest_from_entries(
    *,
    name: str,
    archive_name: str,
    root_name: str,
    created_local: str,
    game_dir: Path,
    game_only: bool,
    swf_only: bool,
    entries: list[dict],
    swf_count: int,
    extra_specs: list[FileSpec],
    launch: dict,
    source_url: str | None,
    note: str | None,
) -> dict:
    roles: Counter = Counter(entry["role"] for entry in entries)
    categories: Counter = Counter(entry["category"] for entry in entries)
    return {
        "format": FORMAT_ID,
        "format_version": FORMAT_VERSION,
        "name": name,
        "created_utc": _now_iso(),
        "created_local": created_local,
        "archive": {
            "file": archive_name,
            "root": root_name,
            "sidecar": archive_name + ".sha256",
        },
        "created_by": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "game": {
            "source_dir": str(game_dir),
            "file_count": roles.get("game", 0),
            "swf_count": swf_count,
            "source_url": source_url,
        },
        "note": note,
        "scope": {
            "game_only": game_only,
            "swf_only": swf_only,
        },
        "injection": {
            "kind": "python-swfutil-dynamic",
            "bundled": roles.get("injection", 0) > 0,
            "description": (
                "Python/SWFUtil runtime interceptor injection; "
                "no static game-AS rewrite or repackaging sources"
            ),
        },
        "bundled": {
            "injection": roles.get("injection", 0) > 0,
            "extra": bool(extra_specs),
        },
        "counts": {
            "files": len(entries),
            "by_role": dict(sorted(roles.items())),
            "by_category": dict(sorted(categories.items())),
            "game_files": roles.get("game", 0),
            "game_swfs": swf_count,
        },
        "launch": launch,
        "generated_files": {
            "readme": "README_RESTORE.md",
            "verify": "verify_pack.py",
            "manifest": "manifest.json",
            "checksums": "checksums.sha256",
        },
        "external_toolchain": EXTERNAL_TOOLS,
        "files": sorted(entries, key=lambda entry: entry["path"]),
    }


def verify_archive(archive_path: Path) -> int:
    """Verify a ZIP written by this module, returning the number of payload files."""
    with zipfile.ZipFile(archive_path, "r") as archive:
        bad = archive.testzip()
        if bad is not None:
            raise ArchiveError(f"ZIP CRC 校验失败: {bad}")
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ArchiveError("ZIP 内有重复条目")
        manifests = [
            name
            for name in names
            if name.count("/") == 1 and name.endswith("/manifest.json")
        ]
        if len(manifests) != 1:
            raise ArchiveError("无法定位唯一的根目录 manifest.json")
        manifest_name = manifests[0]
        root = manifest_name[: -len("/manifest.json")]
        manifest = json.loads(archive.read(manifest_name).decode("utf-8"))
        if manifest.get("format") != FORMAT_ID:
            raise ArchiveError("manifest format 不匹配")
        listed: set[str] = set()
        for item in manifest.get("files", []):
            rel = item.get("path", "")
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                raise ArchiveError(f"manifest 中有不安全路径: {rel!r}")
            if rel in listed:
                raise ArchiveError(f"manifest 中路径重复: {rel}")
            listed.add(rel)
            full_name = f"{root}/{rel}"
            if full_name not in names:
                raise ArchiveError(f"ZIP 缺少 manifest 列出的文件: {rel}")
            digest = hashlib.sha256()
            size = 0
            with archive.open(full_name) as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
                    size += len(chunk)
            if size != item.get("size") or digest.hexdigest() != item.get("sha256"):
                raise ArchiveError(f"文件哈希/大小不一致: {rel}")
        checksum_name = f"{root}/checksums.sha256"
        if checksum_name not in names:
            raise ArchiveError("ZIP 缺少 checksums.sha256")
        checksum_lines = archive.read(checksum_name).decode("utf-8").splitlines()
        for line in checksum_lines:
            if not line.strip():
                continue
            try:
                expected, rel = line.split("  ", 1)
            except ValueError as exc:
                raise ArchiveError("checksums.sha256 行格式错误") from exc
            digest = hashlib.sha256()
            with archive.open(f"{root}/{rel}") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ArchiveError(f"checksum 不一致: {rel}")
        allowed = {manifest_name, checksum_name} | {f"{root}/{rel}" for rel in listed}
        unexpected = [name for name in names if name not in allowed and not name.endswith("/")]
        if unexpected:
            raise ArchiveError(f"ZIP 含未登记文件: {unexpected[:3]}")
        return len(listed)


def _build_archive(
    *,
    game_dir: Path,
    archive_path: Path,
    archive_name: str,
    root_name: str,
    name: str,
    specs: list[FileSpec],
    game_only: bool,
    swf_only: bool,
    swf_count: int,
    extra_specs: list[FileSpec],
    launch: dict,
    created_local: str,
    compression: int,
    source_url: str | None,
    note: str | None,
    warnings: list[str],
) -> int:
    all_specs = list(specs)
    role_counts: Counter = Counter(spec.role for spec in all_specs)
    role_counts["archive"] += 2
    readme_text = _build_restore_markdown(
        name=name,
        created_local=created_local,
        root_name=root_name,
        archive_name=archive_name,
        game_dir=game_dir,
        role_counts=role_counts,
        swf_count=swf_count,
        extra_specs=extra_specs,
        game_only=game_only,
        source_url=source_url,
        note=note,
    )
    generated_now = time.time()
    all_specs.extend(
        [
            FileSpec(
                rel="README_RESTORE.md",
                role="archive",
                data=readme_text.encode("utf-8"),
                category="doc",
            ),
            FileSpec(
                rel="verify_pack.py",
                role="archive",
                data=VERIFY_SCRIPT.encode("utf-8"),
                category="python",
            ),
        ]
    )
    seen: set[str] = set()
    for spec in all_specs:
        folded = spec.rel.casefold()
        if folded in seen:
            raise ArchiveError(f"归档内出现重名路径: {spec.rel}")
        seen.add(folded)

    entries: list[dict] = []
    with zipfile.ZipFile(
        archive_path,
        "w",
        compression=compression,
        allowZip64=True,
        compresslevel=6 if compression == zipfile.ZIP_DEFLATED else None,
    ) as archive:
        for spec in all_specs:
            arcname = f"{root_name}/{spec.rel}"
            if spec.source is not None:
                meta = _write_source_entry(archive, arcname, spec.source, compression)
            else:
                assert spec.data is not None
                meta = _write_bytes_entry(
                    archive,
                    arcname,
                    spec.data,
                    compression,
                    generated_now,
                )
            meta["path"] = spec.rel
            meta["role"] = spec.role
            meta["category"] = spec.category
            entries.append(meta)

        manifest = _manifest_from_entries(
            name=name,
            archive_name=archive_name,
            root_name=root_name,
            created_local=created_local,
            game_dir=game_dir,
            game_only=game_only,
            swf_only=swf_only,
            entries=entries,
            swf_count=swf_count,
            extra_specs=extra_specs,
            launch=launch,
            source_url=source_url,
            note=note,
        )
        manifest_bytes = (
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
        manifest_meta = _write_bytes_entry(
            archive,
            f"{root_name}/manifest.json",
            manifest_bytes,
            compression,
            generated_now,
        )
        checksum_entries = entries + [
            {
                "path": "manifest.json",
                "sha256": manifest_meta["sha256"],
            }
        ]
        checksum_text = "".join(
            f"{item['sha256']}  {item['path']}\n"
            for item in sorted(checksum_entries, key=lambda item: item["path"])
        )
        _write_bytes_entry(
            archive,
            f"{root_name}/checksums.sha256",
            checksum_text.encode("utf-8"),
            compression,
            generated_now,
        )

    return len(entries)


def _pack(args: argparse.Namespace) -> PackResult | None:
    project_root = PROJECT_ROOT
    game_dir = (args.game_dir or (project_root / "out")).expanduser().resolve()
    if not game_dir.exists():
        raise ArchiveError(f"游戏目录不存在: {game_dir}")
    if not game_dir.is_dir():
        raise ArchiveError(f"游戏目录不是文件夹: {game_dir}")

    now = datetime.now().astimezone()
    created_local = now.isoformat(timespec="seconds")
    name = (args.name or game_dir.name).strip() or game_dir.name
    archive_path, root_name = _resolve_archive_path(
        project_root=project_root,
        game_dir=game_dir,
        name=name,
        output=args.output,
        force=args.force,
        now=now,
    )
    sidecar_path = archive_path.with_name(archive_path.name + ".sha256")
    skip_resolved = {
        archive_path.resolve(),
        sidecar_path.resolve(),
    }
    warnings: list[str] = []
    game_files = _walk_tree(
        game_dir,
        patterns=list(args.exclude or []),
        skip_resolved=skip_resolved,
        warnings=warnings,
        predicate=(lambda path: path.suffix.lower() == ".swf")
        if args.swf_only
        else (lambda _path: True),
    )
    # 若输入目录里混有以前生成的存档（例如旧版本或手工放回），默认跳过，
    # 避免把旧 ZIP 再塞进新 ZIP 里导致体积滚雪球。
    game_files = [
        (rel, path)
        for rel, path in game_files
        if not _is_generated_pack_artifact(path)
    ]
    if not game_files:
        raise ArchiveError("没有找到任何游戏文件（检查目录、--swf-only 或 --exclude）")
    swf_files = [(rel, path) for rel, path in game_files if path.suffix.lower() == ".swf"]
    swf_count = len(swf_files)
    if swf_count == 0 and not args.allow_no_swf:
        raise ArchiveError("没有找到任何 .swf（如确定要打包非 SWF 目录，加 --allow-no-swf）")

    game_only = bool(args.game_only)

    specs: list[FileSpec] = []
    for rel, path in game_files:
        specs.append(_spec_from_file(f"game/{rel}", "game", source=path))

    extra_specs: list[FileSpec] = []
    if not game_only:
        injection_specs = _collect_injection_specs(project_root, warnings)
        if not any(spec.rel == "injection/main.py" for spec in injection_specs):
            raise ArchiveError("未找到项目动态注入源码（injection/main.py）")
        specs.extend(injection_specs)

    if args.extra:
        extra_specs = _collect_extra_specs(list(args.extra), warnings)
        specs.extend(extra_specs)
    else:
        # Still resolve explicit --extra errors before creating output.
        extra_specs = []

    launch = _detect_launch(specs)
    role_counts = Counter(spec.role for spec in specs)
    print(f"游戏目录: {game_dir}")
    print(f"归档名称: {name}")
    print(
        "内容统计: "
        f"游戏 {role_counts.get('game', 0)} 个文件（SWF {swf_count} 个），"
        f"Python 动态注入文件 {role_counts.get('injection', 0)} 个，"
        f"额外 {role_counts.get('extra', 0)} 个"
    )
    print(f"输出文件: {archive_path}")
    for warning in warnings:
        print("提示: " + warning)
    if args.dry_run:
        print("dry-run：未写入任何文件。")
        return None

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=archive_path.stem + ".",
        suffix=".tmp",
        dir=str(archive_path.parent),
    )
    os.close(fd)
    temp_path = Path(temp_name)
    compression = zipfile.ZIP_STORED if args.store else zipfile.ZIP_DEFLATED
    try:
        file_count = _build_archive(
            game_dir=game_dir,
            archive_path=temp_path,
            archive_name=archive_path.name,
            root_name=root_name,
            name=name,
            specs=specs,
            game_only=game_only,
            swf_only=bool(args.swf_only),
            swf_count=swf_count,
            extra_specs=extra_specs,
            launch=launch,
            created_local=created_local,
            compression=compression,
            source_url=args.source_url,
            note=args.note,
            warnings=warnings,
        )
        verified_count = verify_archive(temp_path)
        if verified_count != file_count:
            raise ArchiveError(
                f"归档自检文件数不一致: 写入 {file_count}，校验 {verified_count}"
            )
        os.replace(temp_path, archive_path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    archive_sha = sha256_file(archive_path)
    sidecar_text = f"{archive_sha}  {archive_path.name}\n"
    sidecar_path.write_text(sidecar_text, encoding="utf-8")
    size = archive_path.stat().st_size
    print(f"完成: {file_count} 个文件，归档 {size} 字节（{size / (1024 * 1024):.2f} MiB）")
    print(f"SHA256: {archive_sha}")
    print(f"sidecar: {sidecar_path}")
    print("自检通过: manifest、checksums 与全部文件哈希一致。")
    return PackResult(
        archive_path=archive_path,
        sidecar_path=sidecar_path,
        root_name=root_name,
        name=name,
        file_count=file_count,
        swf_count=swf_count,
        archive_sha256=archive_sha,
    )


def add_pack_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "game_dir",
        type=Path,
        nargs="?",
        default=None,
        help="包含该游戏全部已下载 SWF 的文件夹（会递归收集）；省略时使用项目的 out/",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="输出 ZIP 文件路径，或输出目录；省略时写到项目的 packs/（out/ 之外）",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="游戏/归档名称；默认使用输入文件夹名",
    )
    parser.add_argument(
        "--game-only",
        action="store_true",
        help="只打包游戏目录，不附 Python/SWFUtil 动态注入工程",
    )
    parser.add_argument(
        "--swf-only",
        action="store_true",
        help="游戏目录只收集 .swf 文件（默认收集全部文件及子目录）",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="按游戏目录相对路径排除，支持通配符；可重复使用",
    )
    parser.add_argument(
        "--extra",
        action="append",
        default=[],
        type=Path,
        metavar="PATH",
        help="额外一起保存的文件/目录，放入归档的 extra/；可重复使用",
    )
    parser.add_argument(
        "--source-url",
        default=None,
        help="原始页面/下载来源的 URL 或文字说明（写入 manifest 和归档说明）",
    )
    parser.add_argument(
        "--note",
        default=None,
        help="备注（写入 manifest 和归档说明）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="输出 ZIP 已存在时覆盖",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只显示将打包的内容，不写文件",
    )
    parser.add_argument(
        "--allow-no-swf",
        action="store_true",
        help="没有 .swf 时也允许打包（默认会报错，避免打错目录）",
    )
    parser.add_argument(
        "--store",
        action="store_true",
        help="ZIP 使用不压缩存储（默认 deflate 压缩）",
    )


def run_pack(args: argparse.Namespace) -> int:
    try:
        _pack(args)
    except (ArchiveError, OSError) as exc:
        print(f"打包失败: {exc}", file=sys.stderr)
        return 1
    return 0


def pack_game_dir(
    game_dir: Path,
    *,
    output: Path | None = None,
    name: str | None = None,
    game_only: bool = False,
    swf_only: bool = False,
    exclude: list[str] | None = None,
    extra: list[Path] | None = None,
    source_url: str | None = None,
    note: str | None = None,
    force: bool = False,
    store: bool = False,
) -> PackResult | None:
    """Programmatic packing entry point (used by the desktop launcher).

    It shares the exact implementation of ``pack_game.py`` and still prints
    the same progress lines.  ``output`` follows the CLI rules: a ZIP path, an
    output directory, or ``None`` for the project's ``packs/`` directory.
    """
    return _pack(
        argparse.Namespace(
            game_dir=Path(game_dir),
            output=Path(output) if output is not None else None,
            name=name,
            game_only=game_only,
            swf_only=swf_only,
            exclude=list(exclude or []),
            extra=[Path(item) for item in (extra or [])],
            source_url=source_url,
            note=note,
            force=force,
            dry_run=False,
            allow_no_swf=False,
            store=store,
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pack_game.py",
        description=(
            "把收集到的游戏 SWF/资源与 Speculum-4399 注入工程打包成一个带 "
            "SHA256 清单和独立校验脚本的 ZIP。"
        ),
    )
    add_pack_arguments(parser)
    args = parser.parse_args(argv)
    return run_pack(args)


if __name__ == "__main__":
    raise SystemExit(main())
