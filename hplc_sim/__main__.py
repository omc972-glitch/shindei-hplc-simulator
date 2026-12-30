"""`python -m hplc_sim` giriş noktası."""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="hplc_sim",
        description="Shindei labgotory — Shindei labgotory HPLC Dijital İkiz ve Eğitim Simülatörü",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Ortam tanı raporunu JSON olarak yazdırır ve çıkar",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Yalnızca Faz 0 basit doğrulama penceresini açar",
    )
    parser.add_argument(
        "--hardware-only",
        action="store_true",
        help="Faz 1B Donanım Kulesi ve Fizik Keşif penceresini açar",
    )
    args = parser.parse_args(argv)

    if args.check:
        from .ui.smoke_window import get_environment_report

        print(json.dumps(get_environment_report(), indent=2, ensure_ascii=False))
        return 0

    from PySide6 import QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setApplicationName("Shindei labgotory")
    app.setOrganizationName("Shindei")
    if sys.platform == "darwin":
        app.setStyle("Fusion")
    if args.smoke:
        from .ui.smoke_window import LabgotorySmokeWindow

        win: QtWidgets.QMainWindow = LabgotorySmokeWindow()
    elif args.hardware_only:
        from .ui.hardware_rack import HardwarePhysicsWindow

        win = HardwarePhysicsWindow()
    else:
        from .ui.labgotory_window import LabgotoryWindow

        win = LabgotoryWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
