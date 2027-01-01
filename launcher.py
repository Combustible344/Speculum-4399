#!/usr/bin/env python3
"""Start the Speculum preservation launcher desktop UI."""

from __future__ import annotations


def main() -> int:
    try:
        from speculum.ui.app import main as ui_main
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            print(
                "缺少界面依赖。请先在项目虚拟环境中运行：\n"
                "  .\\.venv\\Scripts\\python.exe -m pip install -r requirements-ui.txt"
            )
            return 1
        raise
    return ui_main()


if __name__ == "__main__":
    raise SystemExit(main())
