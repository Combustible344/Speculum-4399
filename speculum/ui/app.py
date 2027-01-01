"""Application entry point for the PySide6 desktop launcher."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from speculum.ui.main_window import MainWindow
from speculum.ui.theme import apply_theme, enable_dark_titlebar


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv if argv is None else [sys.argv[0], *argv]
    app = QApplication(arguments)
    app.setApplicationName("Speculum 4399")
    app.setOrganizationName("Speculum")
    apply_theme(app)
    window = MainWindow()
    window.show()
    enable_dark_titlebar(window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
