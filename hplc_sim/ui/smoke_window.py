"""Faz 0 ortam doğrulama penceresi (PySide6 + pyqtgraph + QPdfWriter)."""

from __future__ import annotations

import platform
import sqlite3
import sys
from typing import Any

import numpy as np
import PySide6
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __app_name__, __version__


def get_environment_report() -> dict[str, Any]:
    """Çalışma ortamı sürümlerini ve çekirdek bileşenlerin erişilebilirliğini döner."""
    return {
        "app": __app_name__,
        "version": __version__,
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "PySide6": getattr(PySide6, "__version__", "unknown"),
        "Qt": QtCore.qVersion(),
        "pyqtgraph": getattr(pg, "__version__", "unknown"),
        "numpy": getattr(np, "__version__", "unknown"),
        "sqlite3": sqlite3.sqlite_version,
        "QPdfWriter_available": hasattr(QtGui, "QPdfWriter"),
    }


class LabgotorySmokeWindow(QtWidgets.QMainWindow):
    """Faz 0 ortam doğrulama ve yer tutucu canlı grafik penceresi."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — Faz 0 Ortam Doğrulama")
        self.resize(860, 520)

        central = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(central)

        report = get_environment_report()
        summary = (
            f"<b>{report['app']} v{report['version']}</b> | "
            f"Python {report['python']} | PySide6 {report['PySide6']} (Qt {report['Qt']}) | "
            f"pyqtgraph {report['pyqtgraph']} | NumPy {report['numpy']} | SQLite {report['sqlite3']}"
        )
        self.info_label = QtWidgets.QLabel(summary, central)
        self.info_label.setTextFormat(QtCore.Qt.TextFormat.RichText)
        layout.addWidget(self.info_label)

        self.plot_widget = pg.PlotWidget(central, title="Baseline Preview (254 nm)")
        self.plot_widget.setBackground("w")
        self.plot_widget.setLabel("bottom", "Time", units="min")
        self.plot_widget.setLabel("left", "Absorbance", units="mAU")
        self.plot_widget.showGrid(x=True, y=True, alpha=0.25)

        t = np.linspace(0.0, 10.0, 500)
        y = 0.2 * np.sin(t * 2.0) + 18.0 * np.exp(-0.5 * ((t - 4.2) / 0.14) ** 2)
        self.plot_widget.plot(t, y, pen=pg.mkPen(color=(0, 90, 180), width=2))
        layout.addWidget(self.plot_widget)

        self.setCentralWidget(central)
