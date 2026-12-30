"""Doğrudan veya PyInstaller paketi içinden Shindei labgotory başlatıcısı."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_root_on_path() -> None:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    else:
        base = Path(__file__).resolve().parent
    base_str = str(base)
    if base_str not in sys.path:
        sys.path.insert(0, base_str)


def main() -> int:
    _ensure_root_on_path()
    from hplc_sim.__main__ import main as pkg_main

    return pkg_main()


if __name__ == "__main__":
    raise SystemExit(main())
