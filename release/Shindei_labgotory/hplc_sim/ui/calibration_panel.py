"""Postrun Kalibrasyon Eğrisi, Kantitasyon (Assay), %RSD Tekrarlanabilirlik ve PDF/CSV Rapor Paneli."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from ..processing.calibration import CalibrationCurve, QuantifiedPeak, ReplicateStats
from ..processing.integrator import IntegrationResult
from ..processing.reporting import export_peak_table_csv, export_report_pdf


class CalibrationReportPanel(QtWidgets.QWidget):
    """Kalibrasyon eğrisi, numune miktar tayini, %RSD ve HTML/PDF/CSV rapor sekmeleri."""

    forceZeroChanged = QtCore.Signal()
    calSettingsChanged = QtCore.Signal()
    signRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.curves: dict[str, CalibrationCurve] = {}
        self.quantified: list[QuantifiedPeak] = []
        self.repeatability: list[ReplicateStats] = []
        self.current_html: str = ""
        self.current_integration: IntegrationResult | None = None
        self.blind_true_pct: float | None = None

        self._build_ui()

    def _build_ui(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        self.tabs = QtWidgets.QTabWidget()

        # --- Sekme 1: Kalibrasyon & Kantitasyon ---
        t_cal = QtWidgets.QWidget()
        c_lay = QtWidgets.QHBoxLayout(t_cal)
        c_lay.setContentsMargins(4, 4, 4, 4)

        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        top_c = QtWidgets.QHBoxLayout()
        top_c.addWidget(QtWidgets.QLabel("Analit:"))
        self.cb_analyte = QtWidgets.QComboBox()
        self.cb_analyte.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_analyte.setMinimumContentsLength(10)
        self.cb_analyte.currentTextChanged.connect(self._render_selected_curve)
        self.chk_force_zero = QtWidgets.QCheckBox("0'dan Geçir")
        self.chk_force_zero.toggled.connect(self.forceZeroChanged.emit)
        top_c.addWidget(self.cb_analyte, 1)
        top_c.addWidget(self.chk_force_zero)
        ll.addLayout(top_c)

        opt_c = QtWidgets.QHBoxLayout()
        opt_c.addWidget(QtWidgets.QLabel("Ağırlık:"))
        self.cb_weighting = QtWidgets.QComboBox()
        self.cb_weighting.addItems(["none", "1/x", "1/x^2"])
        self.cb_weighting.currentTextChanged.connect(lambda *_: self.calSettingsChanged.emit())
        opt_c.addWidget(self.cb_weighting)

        opt_c.addWidget(QtWidgets.QLabel("Derece:"))
        self.cb_order = QtWidgets.QComboBox()
        self.cb_order.addItem("1. Derece", 1)
        self.cb_order.addItem("2. Derece", 2)
        self.cb_order.currentIndexChanged.connect(lambda *_: self.calSettingsChanged.emit())
        opt_c.addWidget(self.cb_order)

        opt_c.addWidget(QtWidgets.QLabel("ISTD:"))
        self.cb_istd = QtWidgets.QComboBox()
        self.cb_istd.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_istd.setMinimumContentsLength(8)
        self.cb_istd.addItem("Yok", "")
        self.cb_istd.currentIndexChanged.connect(lambda *_: self.calSettingsChanged.emit())
        opt_c.addWidget(self.cb_istd, 1)
        ll.addLayout(opt_c)

        self.cal_plot = pg.PlotWidget(title="Calibration Curve")
        self.cal_plot.setBackground("w")
        self.cal_plot.setLabel("bottom", "Conc.", units="mg/L")
        self.cal_plot.setLabel("left", "Area")
        self.cal_plot.showGrid(x=True, y=True, alpha=0.25)
        self.cal_plot.setMinimumHeight(110)
        ll.addWidget(self.cal_plot, 1)

        self.lbl_curve_eq = QtWidgets.QLabel("Kalibrasyon için en az 2 Standard seviyesi çalıştırın.")
        self.lbl_curve_eq.setWordWrap(True)
        self.lbl_curve_eq.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Minimum)
        ll.addWidget(self.lbl_curve_eq)
        c_lay.addWidget(left, 2)

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        q_hdr = QtWidgets.QHBoxLayout()
        q_hdr.addWidget(QtWidgets.QLabel("<b>Kantitatif Assay Sonuçları</b>"))
        q_hdr.addStretch(1)
        self.btn_reveal_blind = QtWidgets.QPushButton("Gerçek Değeri Göster")
        self.btn_reveal_blind.clicked.connect(self._reveal_blind)
        self.btn_reveal_blind.setEnabled(False)
        q_hdr.addWidget(self.btn_reveal_blind)
        rl.addLayout(q_hdr)

        self.quant_table = QtWidgets.QTableWidget(0, 6)
        self.quant_table.setHorizontalHeaderLabels(["Analit", "Alan", "Enj (mg/L)", "DF", "Sonuç (mg/L)", "Assay %"])
        self.quant_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.quant_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        rl.addWidget(self.quant_table)

        self.lbl_blind_result = QtWidgets.QLabel("")
        self.lbl_blind_result.setStyleSheet("color: #1c4e80; font-weight: 700;")
        rl.addWidget(self.lbl_blind_result)
        c_lay.addWidget(right, 3)

        self.tabs.addTab(t_cal, "Kalibrasyon & Assay")

        # --- Sekme 2: Tekrarlanabilirlik (%RSD) ---
        t_rsd = QtWidgets.QWidget()
        r_lay = QtWidgets.QVBoxLayout(t_rsd)
        r_lay.setContentsMargins(4, 4, 4, 4)
        self.rsd_table = QtWidgets.QTableWidget(0, 7)
        self.rsd_table.setHorizontalHeaderLabels(
            ["Analit", "n", "Ort. t_R (dk)", "RT %RSD", "Ort. Alan", "Alan %RSD", "Ph. Eur. (<=2.0%)"]
        )
        self.rsd_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.rsd_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        r_lay.addWidget(self.rsd_table)
        self.tabs.addTab(t_rsd, "Tekrarlanabilirlik (%RSD)")

        # --- Sekme 3: labgotory Rapor (PDF / CSV) ---
        t_rep = QtWidgets.QWidget()
        rep_lay = QtWidgets.QVBoxLayout(t_rep)
        rep_lay.setContentsMargins(4, 4, 4, 4)
        rep_btns = QtWidgets.QHBoxLayout()
        self.btn_pdf = QtWidgets.QPushButton("PDF Raporu Kaydet (QPdfWriter)")
        self.btn_pdf.clicked.connect(self._save_pdf_dialog)
        self.btn_csv = QtWidgets.QPushButton("CSV Pik Tablosu Kaydet")
        self.btn_csv.clicked.connect(self._save_csv_dialog)
        self.btn_esign = QtWidgets.QPushButton("Elektronik İmza (21 CFR)")
        self.btn_esign.clicked.connect(self.signRequested.emit)
        rep_btns.addWidget(self.btn_pdf)
        rep_btns.addWidget(self.btn_csv)
        rep_btns.addWidget(self.btn_esign)
        rep_btns.addStretch(1)
        rep_lay.addLayout(rep_btns)

        self.report_browser = QtWidgets.QTextBrowser()
        rep_lay.addWidget(self.report_browser)
        self.tabs.addTab(t_rep, "labgotory Rapor (PDF/CSV)")

        lay.addWidget(self.tabs)

    def update_data(
        self,
        curves: dict[str, CalibrationCurve],
        quantified: list[QuantifiedPeak],
        repeatability: list[ReplicateStats],
        report_html: str,
        integration: IntegrationResult,
        blind_true_pct: float | None = None,
    ) -> None:
        self.curves = curves
        self.quantified = quantified
        self.repeatability = repeatability
        self.current_html = report_html
        self.current_integration = integration
        self.blind_true_pct = blind_true_pct

        prev_istd = str(self.cb_istd.currentData() or "")
        istd_candidates = sorted(
            {
                pk.matched_analyte
                for pk in integration.peaks
                if pk.matched_analyte
            }
            | set(curves.keys())
        )
        self.cb_istd.blockSignals(True)
        self.cb_istd.clear()
        self.cb_istd.addItem("Yok", "")
        for name in istd_candidates:
            self.cb_istd.addItem(name, name)
        idx_istd = self.cb_istd.findData(prev_istd)
        if idx_istd >= 0:
            self.cb_istd.setCurrentIndex(idx_istd)
        self.cb_istd.blockSignals(False)

        prev_an = self.cb_analyte.currentText()
        self.cb_analyte.blockSignals(True)
        self.cb_analyte.clear()
        self.cb_analyte.addItems(list(curves.keys()))
        if prev_an in curves:
            self.cb_analyte.setCurrentText(prev_an)
        self.cb_analyte.blockSignals(False)
        self._render_selected_curve()

        self.quant_table.setRowCount(len(quantified))
        for r, q in enumerate(quantified):
            vals = [
                q.analyte,
                f"{q.area:.2f}",
                f"{q.injected_conc_mg_l:.3f}",
                f"{q.dilution_factor:.2f}",
                f"{q.final_conc_mg_l:.3f}",
                f"{q.assay_pct:.2f}%" if q.assay_pct is not None else "-",
            ]
            for c, txt in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(txt)
                if c == 5 and q.assay_pct is not None:
                    if 95.0 <= q.assay_pct <= 105.0:
                        item.setBackground(QtGui.QColor("#dcfce7"))
                    elif 90.0 <= q.assay_pct <= 110.0:
                        item.setBackground(QtGui.QColor("#fef3c7"))
                    else:
                        item.setBackground(QtGui.QColor("#fee2e2"))
                self.quant_table.setItem(r, c, item)

        self.btn_reveal_blind.setEnabled(blind_true_pct is not None)
        self.lbl_blind_result.setText(
            "Bilinmeyen QC Numunesi — Assay hesaplandı; kontrol için 'Gerçek Değeri Göster' tıklayın."
            if blind_true_pct is not None
            else ""
        )

        self.rsd_table.setRowCount(len(repeatability))
        for r, s in enumerate(repeatability):
            vals = [
                s.analyte,
                str(s.n_runs),
                f"{s.mean_rt_min:.3f}",
                f"{s.rsd_rt_pct:.3f}%",
                f"{s.mean_area:.1f}",
                f"{s.rsd_area_pct:.3f}%",
                "PASS" if s.rsd_pass else "FAIL",
            ]
            for c, txt in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(txt)
                if c == 6:
                    item.setBackground(QtGui.QColor("#dcfce7" if s.rsd_pass else "#fee2e2"))
                self.rsd_table.setItem(r, c, item)

        self.report_browser.setHtml(report_html)

    def calibration_options(self) -> tuple[bool, str, int, str | None]:
        """(force_zero, weighting, order, istd_analyte) ayarlarını döner."""
        istd = str(self.cb_istd.currentData() or "").strip() or None
        order = int(self.cb_order.currentData() or 1)
        return (
            self.chk_force_zero.isChecked(),
            self.cb_weighting.currentText() or "none",
            order,
            istd,
        )

    def _render_selected_curve(self) -> None:
        self.cal_plot.clear()
        an = self.cb_analyte.currentText()
        curve = self.curves.get(an)
        if curve is None:
            self.lbl_curve_eq.setText("Kalibrasyon için en az 2 Standard seviyesi çalıştırın.")
            return
        xs = np.array([p.conc_mg_l for p in curve.points], dtype=float)
        ys = np.array([p.area for p in curve.points], dtype=float)
        self.cal_plot.plot(xs, ys, pen=None, symbol="o", symbolSize=8, symbolBrush=(28, 78, 128))
        x_line = np.linspace(0.0 if curve.force_zero else float(np.min(xs)), float(np.max(xs)) * 1.05, 50)
        y_line = curve.quad_coeff * (x_line * x_line) + curve.slope * x_line + curve.intercept
        self.cal_plot.plot(x_line, y_line, pen=pg.mkPen(color=(220, 38, 38), width=2))
        y_lbl = f"Area/{curve.istd_analyte}" if curve.istd_analyte else "Area"
        if curve.order == 2 and abs(curve.quad_coeff) > 1e-12:
            eq_str = f"{y_lbl} = {curve.quad_coeff:.4g}*C² + {curve.slope:.2f}*C + {curve.intercept:.2f}"
        else:
            eq_str = f"{y_lbl} = {curve.slope:.2f}*C + {curve.intercept:.2f}"
        self.lbl_curve_eq.setText(
            f"{curve.analyte}: {eq_str} | W={curve.weighting} | R²={curve.r_squared:.5f}\n"
            f"LOD ≈ {curve.lod_mg_l:.3f} mg/L  |  LOQ ≈ {curve.loq_mg_l:.3f} mg/L"
        )

    def _reveal_blind(self) -> None:
        if self.blind_true_pct is None:
            return
        if self.quantified and self.quantified[0].assay_pct is not None:
            est = float(np.mean([q.assay_pct for q in self.quantified if q.assay_pct is not None]))
            err = est - self.blind_true_pct
            self.lbl_blind_result.setText(
                f"Gerçek Hazırlanan Değer: {self.blind_true_pct:.1f}%  |  Hesaplanan Ort. Assay: {est:.2f}% (Fark: {err:+.2f}%)"
            )
        else:
            self.lbl_blind_result.setText(f"Gerçek Hazırlanan Değer: {self.blind_true_pct:.1f}%")

    def _save_pdf_dialog(self) -> None:
        if not self.current_html:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "PDF Rapor Kaydet", "labgotory_Report.pdf", "PDF (*.pdf)")
        if path:
            export_report_pdf(self.current_html, path)

    def _save_csv_dialog(self) -> None:
        if self.current_integration is None:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "CSV Pik Tablosu Kaydet", "Peak_Table.csv", "CSV (*.csv)")
        if path:
            export_peak_table_csv(self.current_integration, path)
