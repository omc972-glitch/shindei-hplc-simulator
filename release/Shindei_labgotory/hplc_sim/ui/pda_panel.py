"""Postrun PDA 2D İzokontür Haritası, Pik Saflığı ve anane45 MCR-ALS Dekonvolüsyon Paneli."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from hplc_sim.processing.pda_analysis import compute_peak_purity, deconvolve_pda_region


class PDAContourPanel(QtWidgets.QWidget):
    """PDA 3D veri küpü üzerinde 2D kontur ısı haritası, Pik Saflığı ve anane45 ayırma paneli."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._t: np.ndarray | None = None
        self._wl: np.ndarray | None = None
        self._mat: np.ndarray | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)

        ctrl = QtWidgets.QHBoxLayout()
        ctrl.addWidget(QtWidgets.QLabel("Pencere t₁–t₂ (dk):"))
        self.sp_t1 = QtWidgets.QDoubleSpinBox()
        self.sp_t1.setRange(0.0, 120.0)
        self.sp_t1.setDecimals(2)
        self.sp_t1.setValue(1.0)
        self.sp_t2 = QtWidgets.QDoubleSpinBox()
        self.sp_t2.setRange(0.0, 120.0)
        self.sp_t2.setDecimals(2)
        self.sp_t2.setValue(4.0)

        ctrl.addWidget(self.sp_t1)
        ctrl.addWidget(QtWidgets.QLabel("—"))
        ctrl.addWidget(self.sp_t2)

        ctrl.addWidget(QtWidgets.QLabel("Bileşen (anane45):"))
        self.sp_comp = QtWidgets.QSpinBox()
        self.sp_comp.setRange(2, 4)
        self.sp_comp.setValue(2)
        ctrl.addWidget(self.sp_comp)

        self.btn_purity = QtWidgets.QPushButton("Pik Saflığı Hesapla")
        self.btn_purity.clicked.connect(self.run_peak_purity)
        self.btn_deconv = QtWidgets.QPushButton("anane45 Dekonvolüsyon")
        self.btn_deconv.clicked.connect(self.run_deconvolution)
        ctrl.addWidget(self.btn_purity)
        ctrl.addWidget(self.btn_deconv)
        ctrl.addStretch(1)
        root.addLayout(ctrl)

        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)

        self.contour_plot = pg.PlotWidget()
        self.contour_plot.setBackground("#ffffff")
        self.contour_plot.setLabel("bottom", "Zaman", units="dk")
        self.contour_plot.setLabel("left", "Dalga Boyu", units="nm")
        self.contour_plot.setTitle("PDA 2D Kontur Haritası (Absorbans mAU)")
        self.contour_img = pg.ImageItem()
        self.contour_plot.addItem(self.contour_img)
        split.addWidget(self.contour_plot)

        right = QtWidgets.QWidget()
        rlay = QtWidgets.QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        self.spec_plot = pg.PlotWidget()
        self.spec_plot.setBackground("#ffffff")
        self.spec_plot.setLabel("bottom", "Dalga Boyu / Zaman")
        self.spec_plot.setLabel("left", "Yoğunluk")
        self.spec_plot.setTitle("Saf / Dekonvolüe Bileşen Profilleri")
        self.spec_plot.addLegend(offset=(8, 8))
        rlay.addWidget(self.spec_plot, 1)

        self.lbl_result = QtWidgets.QLabel("PDA verisi yüklendiğinde pik saflığı veya anane45 çalıştırın.")
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred
        )
        self.lbl_result.setStyleSheet("background: #f8fafc; border: 1px solid #cbd5e1; padding: 5px;")
        rlay.addWidget(self.lbl_result)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)

    def set_pda_cube(
        self,
        pda_time: np.ndarray | None,
        pda_wl: np.ndarray | None,
        pda_matrix: np.ndarray | None,
    ) -> None:
        self._t = None if pda_time is None else np.asarray(pda_time, dtype=float)
        self._wl = None if pda_wl is None else np.asarray(pda_wl, dtype=float)
        self._mat = None if pda_matrix is None else np.asarray(pda_matrix, dtype=float)

        if self._t is None or self._wl is None or self._mat is None or self._mat.size == 0:
            self.contour_img.clear()
            self.spec_plot.clear()
            self.lbl_result.setText("Bu koşuda PDA 3D spektrum matrisi bulunmuyor (yalnızca tek kanal veri).")
            return

        t0, t1 = float(self._t[0]), float(self._t[-1])
        w0, w1 = float(self._wl[0]), float(self._wl[-1])
        step_t = max(1, self._mat.shape[0] // 240)
        step_w = max(1, self._mat.shape[1] // 80)
        self.contour_img.setImage(self._mat[::step_t, ::step_w], autoLevels=True)
        self.contour_img.setRect(QtCore.QRectF(t0, w0, max(0.01, t1 - t0), max(1.0, w1 - w0)))
        # İlk anlamlı pencereyi ayarla
        row_max = np.max(self._mat, axis=1)
        apex_idx = int(np.argmax(row_max))
        t_ap = float(self._t[apex_idx])
        self.sp_t1.setValue(max(t0, round(t_ap - 0.5, 2)))
        self.sp_t2.setValue(min(t1, round(t_ap + 0.5, 2)))
        self.lbl_result.setText(
            f"PDA küpü yüklendi: {self._mat.shape[0]} zaman × {self._mat.shape[1]} dalga boyu "
            f"({w0:.0f}–{w1:.0f} nm)."
        )

    def run_peak_purity(self) -> None:
        if self._t is None or self._wl is None or self._mat is None:
            return
        t1, t2 = sorted((self.sp_t1.value(), self.sp_t2.value()))
        try:
            res = compute_peak_purity(self._t, self._wl, self._mat, t1, t2)
        except Exception as exc:
            self.lbl_result.setText(f"Pik saflığı hatası: {exc}")
            return

        self.spec_plot.clear()
        self.spec_plot.setLabel("bottom", "Dalga Boyu", units="nm")
        self.spec_plot.setTitle(f"Tepe UV Spektrumu @ {res.t_apex_min:.3f} dk")
        self.spec_plot.plot(res.wavelength_nm, res.spectrum_apex, pen=pg.mkPen("#1c4e80", width=2), name="Tepe")

        status = "SAF DEĞİL (Co-elution şüphesi!)" if res.impurity_flag else "SAF PİK (Pass)"
        self.lbl_result.setText(
            f"<b>Pik Saflığı ({res.t_start_min:.2f}–{res.t_end_min:.2f} dk):</b> {status} | "
            f"Purity Index = {res.purity_index:.4f} | Min Benzerlik = {res.min_similarity:.4f} | "
            f"SVD s2/s1 = {res.svd_ratio_s2_s1:.4f} | λmax = {res.apex_wavelength_nm:.1f} nm"
        )

    def run_deconvolution(self) -> None:
        if self._t is None or self._wl is None or self._mat is None:
            return
        t1, t2 = sorted((self.sp_t1.value(), self.sp_t2.value()))
        k = int(self.sp_comp.value())
        try:
            dec = deconvolve_pda_region(self._t, self._wl, self._mat, t1, t2, n_components=k)
        except Exception as exc:
            self.lbl_result.setText(f"anane45 dekonvolüsyon hatası: {exc}")
            return

        self.spec_plot.clear()
        self.spec_plot.setLabel("bottom", "Zaman", units="dk")
        self.spec_plot.setTitle(f"anane45 Ayrıştırılmış Bileşen Profilleri ({dec.backend})")
        palette = ["#1c4e80", "#d97706", "#059669", "#7c3aed"]
        parts: list[str] = []
        for idx in range(dec.elution_profiles.shape[1]):
            col = palette[idx % len(palette)]
            self.spec_plot.plot(
                dec.time_min,
                dec.elution_profiles[:, idx],
                pen=pg.mkPen(col, width=2),
                name=f"Bileşen {idx + 1} ({dec.component_lambda_max[idx]:.0f} nm)",
            )
            parts.append(
                f"C{idx + 1}: t_R={dec.component_apex_times[idx]:.2f} dk, "
                f"λmax={dec.component_lambda_max[idx]:.0f} nm, Alan={dec.component_areas[idx]:.1f}"
            )
        self.lbl_result.setText(
            f"<b>anane45 ({dec.backend}, R²={dec.explained_variance:.4f}):</b> " + " | ".join(parts)
        )
