"""Klasik Shindei labgotory / LCliving masaüstü teması ve Data Monitor barı."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

LABGOTORY_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #edf0f4;
    color: #1a202c;
    font-family: "Segoe UI", "SF Pro Text", "Helvetica Neue", "Tahoma", sans-serif;
    font-size: 11px;
}
QMenuBar {
    background-color: #dfe5ee;
    border-bottom: 1px solid #9aa5b4;
    padding: 2px 4px;
}
QMenuBar::item:selected {
    background-color: #1c4e80;
    color: #ffffff;
}
QToolBar {
    background-color: #e2e8f0;
    border-bottom: 1px solid #9aa5b4;
    spacing: 4px;
    padding: 3px 6px;
}
QToolButton {
    background-color: #f8fafc;
    border: 1px solid #9aa5b4;
    border-radius: 3px;
    padding: 3px 8px;
    font-weight: 600;
    color: #1e293b;
}
QToolButton:hover {
    background-color: #dbeafe;
    border-color: #1c4e80;
}
QToolButton:checked {
    background-color: #1c4e80;
    color: #ffffff;
    border-color: #123659;
}
QGroupBox {
    font-weight: 700;
    color: #1c4e80;
    border: 1px solid #aeb8c4;
    border-radius: 3px;
    margin-top: 8px;
    padding-top: 6px;
    background-color: #f4f6f9;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
}
QTabWidget::pane {
    border: 1px solid #9aa5b4;
    background-color: #f7f9fc;
}
QTabBar::tab {
    background-color: #dce2eb;
    border: 1px solid #9aa5b4;
    border-bottom: none;
    padding: 4px 10px;
    margin-right: 2px;
    color: #1e293b;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1c4e80;
    font-weight: 700;
    border-top: 2px solid #1c4e80;
}
QTableWidget, QListWidget, QTreeWidget {
    background-color: #ffffff;
    border: 1px solid #9aa5b4;
    gridline-color: #cbd5e1;
    selection-background-color: #1c4e80;
    selection-color: #ffffff;
}
QHeaderView::section {
    background-color: #dce2eb;
    color: #0f172a;
    border: 1px solid #aeb8c4;
    padding: 3px 5px;
    font-weight: 600;
}
QPushButton {
    background-color: #f8fafc;
    border: 1px solid #8c98a8;
    border-radius: 3px;
    padding: 4px 10px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #e0ecff;
    border-color: #1c4e80;
}
QPushButton:checked {
    background-color: #1c4e80;
    color: #ffffff;
}
QDockWidget::title {
    background-color: #1c4e80;
    color: #ffffff;
    padding: 4px 8px;
    font-weight: 700;
}
"""

_STATUS_BADGE_STYLES = {
    "READY": ("#15803d", "#dcfce7"),
    "RUN": ("#1d4ed8", "#dbeafe"),
    "PURGE": ("#a16207", "#fef9c3"),
    "PAUSE": ("#9a3412", "#ffedd5"),
    "ERROR": ("#b91c1c", "#fee2e2"),
    "SLEEP": ("#64748b", "#e2e8f0"),
}


class DataMonitorBar(QtWidgets.QFrame):
    """labgotory üst kısım canlı cihaz telemetri ve durum çubuğu."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "DataMonitorBar { background: #1e293b; color: #f8fafc; border: 1px solid #0f172a; border-radius: 3px; }"
            "QLabel { color: #e2e8f0; background: transparent; font-family: 'Consolas', 'Menlo', 'SF Mono', 'Courier New', monospace; font-size: 11px; }"
        )
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(12)

        self.status_badge = QtWidgets.QLabel(" READY ")
        self.status_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setMinimumWidth(72)
        layout.addWidget(self.status_badge)

        self.lbl_pump = QtWidgets.QLabel("Pump A: 1.000 mL/min")
        self.lbl_press = QtWidgets.QLabel("Press: 0.00 MPa (0 bar)")
        self.lbl_conc = QtWidgets.QLabel("B.Conc: 35.0 %")
        self.lbl_oven = QtWidgets.QLabel("Oven: 40.0 °C")
        self.lbl_det = QtWidgets.QLabel("Det A: 0.00 mAU")
        self.lbl_time = QtWidgets.QLabel("Time: 0.00 / 15.00 min")

        for lbl in (
            self.lbl_pump,
            self.lbl_press,
            self.lbl_conc,
            self.lbl_oven,
            self.lbl_det,
            self.lbl_time,
        ):
            lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
            layout.addWidget(lbl, 1)

        self.set_status("READY")

    def set_status(self, status_text: str) -> None:
        fg, bg = _STATUS_BADGE_STYLES.get(status_text, ("#0f172a", "#e2e8f0"))
        self.status_badge.setText(f" {status_text} ")
        self.status_badge.setStyleSheet(
            f"background: {bg}; color: {fg}; font-weight: 700; border-radius: 3px; padding: 2px 6px;"
        )

    def update_telemetry(
        self,
        status: str,
        flow: float,
        pressure_mpa: float,
        b_conc: float,
        oven_temp: float,
        det_val: float,
        det_unit: str,
        elapsed_min: float,
        stop_min: float,
    ) -> None:
        self.set_status(status)
        self.lbl_pump.setText(f"Pump A: {flow:.3f} mL/min")
        self.lbl_press.setText(f"Press: {pressure_mpa:.2f} MPa ({pressure_mpa * 10:.0f} bar)")
        self.lbl_conc.setText(f"B.Conc: {b_conc:.1f} %")
        self.lbl_oven.setText(f"Oven: {oven_temp:.1f} °C")
        self.lbl_det.setText(f"Det A: {det_val:.2f} {det_unit}")
        self.lbl_time.setText(f"Time: {elapsed_min:.2f} / {stop_min:.2f} min")
