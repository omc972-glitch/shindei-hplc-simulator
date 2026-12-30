"""Shindei kolon repertuvarı tarayıcısı ve kullanıcı tanımlı özel kolon oluşturucu."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from ..core.chemistry_db import COLUMN_PRESETS, register_custom_column
from ..core.models import ColumnSpec


class ColumnLibraryDialog(QtWidgets.QDialog):
    """Tüm hazır ve kullanıcı tanımlı kolonları listeleyen ve yeni kolon ekleyen pencere."""

    def __init__(
        self,
        current_col_name: str = "",
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Shindei Kolon Repertuvarı & Özel Kolon Tanımlama")
        self.resize(820, 520)
        self.selected_column_name: str | None = current_col_name or None
        self._build_ui()
        self._refresh_table(select_name=current_col_name)

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setSpacing(6)

        self.table = QtWidgets.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["Kolon Adı", "Faz", "Boy×ID (mm)", "dp (µm)", "Tip", "Por (Å)", "Vm (mL)", "P.max / pH"]
        )
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.currentCellChanged.connect(self._on_row_selected)
        root.addWidget(self.table, 2)

        # Yeni Özel Kolon Ekleme Kutusu
        box = QtWidgets.QGroupBox("Yeni Özel Kolon Ekle")
        g = QtWidgets.QGridLayout(box)
        g.setSpacing(4)

        self.ed_name = QtWidgets.QLineEdit("Özel-Lab C18 150x4.6 (3.5um)")
        self.cb_phase = QtWidgets.QComboBox()
        self.cb_phase.addItems(["C18", "C8", "Phenyl-Hexyl", "PFP", "C18-AQ", "HILIC", "NH2"])

        self.sp_len = QtWidgets.QDoubleSpinBox()
        self.sp_len.setRange(10.0, 500.0)
        self.sp_len.setValue(150.0)
        self.sp_len.setSuffix(" mm")

        self.sp_id = QtWidgets.QDoubleSpinBox()
        self.sp_id.setRange(0.3, 50.0)
        self.sp_id.setValue(4.6)
        self.sp_id.setSuffix(" mm")

        self.sp_dp = QtWidgets.QDoubleSpinBox()
        self.sp_dp.setRange(1.0, 20.0)
        self.sp_dp.setSingleStep(0.1)
        self.sp_dp.setValue(3.5)
        self.sp_dp.setSuffix(" µm")

        self.cb_ptype = QtWidgets.QComboBox()
        self.cb_ptype.addItems(["FPP", "SPP"])

        self.cb_silica = QtWidgets.QComboBox()
        self.cb_silica.addItems(["B", "A"])

        self.sp_pore = QtWidgets.QDoubleSpinBox()
        self.sp_pore.setRange(60.0, 1000.0)
        self.sp_pore.setValue(100.0)
        self.sp_pore.setSuffix(" Å")

        self.sp_pmax = QtWidgets.QDoubleSpinBox()
        self.sp_pmax.setRange(5.0, 130.0)
        self.sp_pmax.setValue(45.0)
        self.sp_pmax.setSuffix(" MPa")

        self.sp_ph_min = QtWidgets.QDoubleSpinBox()
        self.sp_ph_min.setRange(0.5, 12.0)
        self.sp_ph_min.setValue(2.0)

        self.sp_ph_max = QtWidgets.QDoubleSpinBox()
        self.sp_ph_max.setRange(1.0, 14.0)
        self.sp_ph_max.setValue(9.0)

        self.btn_add = QtWidgets.QPushButton("Özel Kolonu Ekle")
        self.btn_add.setStyleSheet("background: #1c4e80; color: #ffffff; font-weight: 700;")
        self.btn_add.clicked.connect(self._on_add_column)

        g.addWidget(QtWidgets.QLabel("Kolon Adı:"), 0, 0)
        g.addWidget(self.ed_name, 0, 1, 1, 3)
        g.addWidget(QtWidgets.QLabel("Sabit Faz:"), 0, 4)
        g.addWidget(self.cb_phase, 0, 5)

        g.addWidget(QtWidgets.QLabel("Boy / ID:"), 1, 0)
        g.addWidget(self.sp_len, 1, 1)
        g.addWidget(self.sp_id, 1, 2)
        g.addWidget(QtWidgets.QLabel("Partikül:"), 1, 3)
        g.addWidget(self.sp_dp, 1, 4)
        g.addWidget(self.cb_ptype, 1, 5)

        g.addWidget(QtWidgets.QLabel("Silika / Por:"), 2, 0)
        g.addWidget(self.cb_silica, 2, 1)
        g.addWidget(self.sp_pore, 2, 2)
        g.addWidget(QtWidgets.QLabel("P.max:"), 2, 3)
        g.addWidget(self.sp_pmax, 2, 4)
        g.addWidget(self.btn_add, 2, 5)

        g.addWidget(QtWidgets.QLabel("pH Sınırları:"), 3, 0)
        g.addWidget(self.sp_ph_min, 3, 1)
        g.addWidget(self.sp_ph_max, 3, 2)

        self.lbl_err = QtWidgets.QLabel("")
        self.lbl_err.setStyleSheet("color: #dc2626; font-weight: 600;")
        g.addWidget(self.lbl_err, 3, 3, 1, 3)
        root.addWidget(box)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        self.btn_use = QtWidgets.QPushButton("Seçili Kolonu Kullan")
        self.btn_use.setStyleSheet("background: #15803d; color: #ffffff; font-weight: 700;")
        self.btn_use.clicked.connect(self.accept)
        self.btn_close = QtWidgets.QPushButton("Kapat")
        self.btn_close.clicked.connect(self.reject)
        btns.addWidget(self.btn_use)
        btns.addWidget(self.btn_close)
        root.addLayout(btns)

    def _refresh_table(self, select_name: str = "") -> None:
        cols = list(COLUMN_PRESETS.values())
        self.table.setRowCount(len(cols))
        sel_row = 0
        for r, c in enumerate(cols):
            if c.name == select_name:
                sel_row = r
            vals = [
                c.name,
                c.stationary_phase,
                f"{c.length_mm:.0f}×{c.id_mm:.1f}",
                f"{c.particle_um:.1f}",
                f"{getattr(c, 'particle_type', 'FPP')} ({c.silica_type})",
                f"{c.pore_a:.0f}",
                f"{c.column_volume_ml:.2f}",
                f"{c.max_pressure_mpa:.0f} MPa | pH {getattr(c, 'ph_min', 2.0):.1f}-{getattr(c, 'ph_max', 8.0):.1f}",
            ]
            for col_i, txt in enumerate(vals):
                self.table.setItem(r, col_i, QtWidgets.QTableWidgetItem(txt))
        if cols:
            self.table.selectRow(sel_row)
            self.selected_column_name = cols[sel_row].name

    def _on_row_selected(self, row: int, _col: int, _pr: int, _pc: int) -> None:
        if 0 <= row < self.table.rowCount():
            item = self.table.item(row, 0)
            if item is not None:
                self.selected_column_name = item.text()

    def _on_add_column(self) -> None:
        name = self.ed_name.text().strip()
        col = ColumnSpec(
            name=name,
            length_mm=self.sp_len.value(),
            id_mm=self.sp_id.value(),
            particle_um=self.sp_dp.value(),
            pore_a=self.sp_pore.value(),
            stationary_phase=self.cb_phase.currentText(),
            silica_type=self.cb_silica.currentText(),
            porosity=0.63 if self.cb_ptype.currentText() == "SPP" else 0.68,
            max_pressure_mpa=self.sp_pmax.value(),
            particle_type=self.cb_ptype.currentText(),
            ph_min=self.sp_ph_min.value(),
            ph_max=self.sp_ph_max.value(),
        )
        try:
            register_custom_column(col)
        except ValueError as exc:
            self.lbl_err.setText(str(exc))
            return
        self.lbl_err.setText("")
        self._refresh_table(select_name=col.name)
