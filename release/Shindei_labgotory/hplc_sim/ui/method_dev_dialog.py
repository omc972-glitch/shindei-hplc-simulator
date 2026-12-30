"""AQbD (%B × °C) Metot Geliştirme ve Çözünürlük Haritası penceresi (QDialog)."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from hplc_sim.core.chemistry_db import ANALYTE_LIBRARY, SAMPLE_MIXES
from hplc_sim.core.models import ColumnSpec, MethodFile
from hplc_sim.training.method_dev import (
    ResolutionMapResult,
    build_optimum_gradient_method,
    compute_resolution_map,
)


class MethodDevDialog(QtWidgets.QDialog):
    """%B ve fırın sıcaklığı eksenlerinde R_s ısı haritası hesaplayıp optimum metot uygulayan pencere."""

    applyOptimumMethodRequested = QtCore.Signal(object)  # MethodFile

    def __init__(
        self,
        current_method: MethodFile,
        default_mix: str = "",
        inj_vol_ul: float = 10.0,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AQbD Metot Geliştirme — %B × °C Çözünürlük Haritası")
        self.resize(760, 560)
        self._base_method = current_method
        self._inj_vol_ul = float(inj_vol_ul)
        self._last_map: ResolutionMapResult | None = None
        self._build_ui(default_mix)
        self._compute_map()

    def _build_ui(self, default_mix: str) -> None:
        root = QtWidgets.QVBoxLayout(self)

        ctrl = QtWidgets.QGridLayout()
        self.cb_mix = QtWidgets.QComboBox()
        for k in SAMPLE_MIXES.keys():
            self.cb_mix.addItem(k)
        if default_mix and default_mix in SAMPLE_MIXES:
            self.cb_mix.setCurrentText(default_mix)

        self.sp_target_rs = QtWidgets.QDoubleSpinBox()
        self.sp_target_rs.setRange(0.5, 5.0)
        self.sp_target_rs.setSingleStep(0.1)
        self.sp_target_rs.setValue(1.5)

        self.sp_max_rt = QtWidgets.QDoubleSpinBox()
        self.sp_max_rt.setRange(3.0, 60.0)
        self.sp_max_rt.setValue(20.0)

        self.sp_flow = QtWidgets.QDoubleSpinBox()
        self.sp_flow.setRange(0.1, 5.0)
        self.sp_flow.setSingleStep(0.1)
        self.sp_flow.setValue(max(0.1, float(self._base_method.pump.flow_ml_min)))

        self.btn_calc = QtWidgets.QPushButton("Çözünürlük Haritasını Hesapla")
        self.btn_calc.clicked.connect(self._compute_map)

        ctrl.addWidget(QtWidgets.QLabel("Karışım:"), 0, 0)
        ctrl.addWidget(self.cb_mix, 0, 1, 1, 3)
        ctrl.addWidget(QtWidgets.QLabel("Hedef min R_s:"), 1, 0)
        ctrl.addWidget(self.sp_target_rs, 1, 1)
        ctrl.addWidget(QtWidgets.QLabel("Maks. t_R (dk):"), 1, 2)
        ctrl.addWidget(self.sp_max_rt, 1, 3)
        ctrl.addWidget(QtWidgets.QLabel("Akış (mL/dk):"), 2, 0)
        ctrl.addWidget(self.sp_flow, 2, 1)
        ctrl.addWidget(self.btn_calc, 2, 2, 1, 2)
        root.addLayout(ctrl)

        self.plot = pg.PlotWidget()
        self.plot.setBackground("#ffffff")
        self.plot.setLabel("bottom", "Organik Oran %B", units="%")
        self.plot.setLabel("left", "Kolon Fırın Sıcaklığı", units="°C")
        self.plot.setTitle("Kritik Çift Çözünürlük (min R_s) — %B × °C Tasarım Uzayı")
        self.img_item = pg.ImageItem()
        self.plot.addItem(self.img_item)
        self.opt_marker = pg.ScatterPlotItem(
            size=14,
            symbol="star",
            brush=pg.mkBrush("#ef4444"),
            pen=pg.mkPen("#ffffff", width=1.5),
        )
        self.plot.addItem(self.opt_marker)
        root.addWidget(self.plot, 1)

        self.lbl_summary = QtWidgets.QLabel("Harita hesaplanıyor...")
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred
        )
        self.lbl_summary.setStyleSheet(
            "background: #f1f5f9; border: 1px solid #cbd5e1; padding: 6px; border-radius: 4px;"
        )
        root.addWidget(self.lbl_summary)

        btns = QtWidgets.QHBoxLayout()
        self.btn_apply = QtWidgets.QPushButton("Optimum Metodu Ana Cihaza Uygula")
        self.btn_apply.clicked.connect(self._apply_optimum)
        self.btn_close = QtWidgets.QPushButton("Kapat")
        self.btn_close.clicked.connect(self.reject)
        btns.addWidget(self.btn_apply)
        btns.addStretch(1)
        btns.addWidget(self.btn_close)
        root.addLayout(btns)

    def _compute_map(self) -> None:
        mix_key = self.cb_mix.currentText()
        analytes = list(SAMPLE_MIXES.get(mix_key) or [])
        if len(analytes) < 2:
            analytes = list(ANALYTE_LIBRARY.values())[:3]
        col: ColumnSpec = self._base_method.column
        res = compute_resolution_map(
            analytes=analytes,
            column=col,
            flow_ml_min=self.sp_flow.value(),
            inj_vol_ul=self._inj_vol_ul,
            mobile_phase_ph=7.0,
            target_rs=self.sp_target_rs.value(),
            max_run_min=self.sp_max_rt.value(),
        )
        self._last_map = res

        # pyqtgraph ImageItem (x, y) düzeni ister -> min_rs_matrix.T
        z_img = res.min_rs_matrix.T
        b0, b1 = float(res.b_grid[0]), float(res.b_grid[-1])
        t0, t1 = float(res.temp_grid[0]), float(res.temp_grid[-1])
        self.img_item.setImage(z_img, autoLevels=True)
        self.img_item.setRect(QtCore.QRectF(b0, t0, max(1.0, b1 - b0), max(1.0, t1 - t0)))
        self.opt_marker.setData([res.best_b_pct], [res.best_temp_c])

        modr_cnt = int(np.count_nonzero(res.sweet_spot_mask))
        self.lbl_summary.setText(
            f"<b>Optimum Nokta:</b> %B = {res.best_b_pct:.1f}% | T = {res.best_temp_c:.1f}°C "
            f"| <b>Kritik Çift:</b> {res.best_pair_names[0]} / {res.best_pair_names[1]} "
            f"(min R_s = {res.best_min_rs:.2f}, Maks. t_R = {res.best_max_rt_min:.2f} dk) "
            f"| <b>MODR (Sweet-Spot) Hücre:</b> {modr_cnt}/{res.sweet_spot_mask.size}"
        )

    def _apply_optimum(self) -> None:
        if self._last_map is None:
            return
        opt_m = build_optimum_gradient_method(self._base_method, self._last_map)
        self.applyOptimumMethodRequested.emit(opt_m)
        self.accept()
