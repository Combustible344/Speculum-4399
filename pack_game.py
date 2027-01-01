#!/usr/bin/env python3
"""Convenience entry point for creating a Speculum preservation pack.

This entry point uses only the Python standard library, so it can run even if
the optional dependencies required by the full injector are not installed.
"""

from speculum.archive import main


if __name__ == "__main__":
    raise SystemExit(main())
