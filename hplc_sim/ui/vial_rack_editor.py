"""Oto-örnekleyici Vial Tepsisi, Özel Karışım/Analit Oluşturucu ve Gravimetrik Numune Hazırlama."""

from __future__ import annotations

import math
import random
from dataclasses import replace

from PySide6 import QtCore, QtWidgets

from ..core.chemistry_db import (
    ANALYTE_LIBRARY,
    SAMPLE_MIXES,
    Analyte,
    build_calibration_rack,
    compute_gravimetric_conc_mg_l,
    default_qc_vial_rack,
    register_custom_analyte,
    register_custom_mix,
)
from ..core.models import BatchRow, VialSample


class CustomMixDialog(QtWidgets.QDialog):
    """Kütüphaneden veya kullanıcı tanımlı yeni analitlerle özel karışım oluşturan pencere."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Özel Analit & Karışım Oluşturucu")
        self.resize(620, 480)
        self.created_mix_name: str | None = None
        self._build_ui()
        self._populate_analytes(checked_names={"Caffeine", "Paracetamol"})

    def _build_ui(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(6)

        row_m = QtWidgets.QHBoxLayout()
        row_m.addWidget(QtWidgets.QLabel("Yeni Karışım Adı:"))
        self.ed_mix_name = QtWidgets.QLineEdit(f"Özel-Karışım-{len(SAMPLE_MIXES) + 1}")
        row_m.addWidget(self.ed_mix_name, 1)
        lay.addLayout(row_m)

        self.an_table = QtWidgets.QTableWidget(0, 5)
        self.an_table.setHorizontalHeaderLabels(["Seç", "Analit", "log kw", "λ max (nm)", "Stok Kons. (mg/L)"])
        self.an_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.an_table, 2)

        # Yeni analit ekleme mini formu
        add_box = QtWidgets.QGroupBox("Kütüphaneye Yeni Özel Analit Tanımla")
        g = QtWidgets.QGridLayout(add_box)
        g.setSpacing(4)
        self.ed_an_name = QtWidgets.QLineEdit("YeniAnalit")
        self.ed_formula = QtWidgets.QLineEdit("C10H12O2")
        self.sp_mw = QtWidgets.QDoubleSpinBox()
        self.sp_mw.setRange(50.0, 2000.0)
        self.sp_mw.setValue(180.0)
        self.sp_logkw = QtWidgets.QDoubleSpinBox()
        self.sp_logkw.setRange(-1.0, 6.0)
        self.sp_logkw.setSingleStep(0.1)
        self.sp_logkw.setValue(1.9)
        self.sp_wl = QtWidgets.QDoubleSpinBox()
        self.sp_wl.setRange(190.0, 700.0)
        self.sp_wl.setValue(254.0)
        self.sp_pka = QtWidgets.QDoubleSpinBox()
        self.sp_pka.setRange(0.5, 14.0)
        self.sp_pka.setValue(7.0)
        self.cb_charge = QtWidgets.QComboBox()
        self.cb_charge.addItems(["neutral", "acid", "base"])
        self.sp_an_conc = QtWidgets.QDoubleSpinBox()
        self.sp_an_conc.setRange(0.1, 5000.0)
        self.sp_an_conc.setValue(15.0)
        self.btn_add_an = QtWidgets.QPushButton("Analiti Ekle ve Seç")
        self.btn_add_an.clicked.connect(self._on_add_custom_analyte)

        g.addWidget(QtWidgets.QLabel("Ad / Formül:"), 0, 0)
        g.addWidget(self.ed_an_name, 0, 1)
        g.addWidget(self.ed_formula, 0, 2)
        g.addWidget(QtWidgets.QLabel("MW / log kw:"), 0, 3)
        g.addWidget(self.sp_mw, 0, 4)
        g.addWidget(self.sp_logkw, 0, 5)

        g.addWidget(QtWidgets.QLabel("λmax / pKa:"), 1, 0)
        g.addWidget(self.sp_wl, 1, 1)
        g.addWidget(self.sp_pka, 1, 2)
        g.addWidget(self.cb_charge, 1, 3)
        g.addWidget(self.sp_an_conc, 1, 4)
        g.addWidget(self.btn_add_an, 1, 5)
        lay.addWidget(add_box)

        self.lbl_err = QtWidgets.QLabel("")
        self.lbl_err.setStyleSheet("color: #dc2626; font-weight: 600;")
        lay.addWidget(self.lbl_err)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        btn_ok = QtWidgets.QPushButton("Karışımı Kaydet")
        btn_ok.setStyleSheet("background: #1c4e80; color: #ffffff; font-weight: 700;")
        btn_ok.clicked.connect(self._on_save)
        btn_cancel = QtWidgets.QPushButton("İptal")
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_ok)
        btns.addWidget(btn_cancel)
        lay.addLayout(btns)

    def _populate_analytes(self, checked_names: set[str] | None = None) -> None:
        checked = checked_names or set()
        items = list(ANALYTE_LIBRARY.values())
        self.an_table.setRowCount(len(items))
        for r, an in enumerate(items):
            it_chk = QtWidgets.QTableWidgetItem("")
            it_chk.setFlags(QtCore.Qt.ItemFlag.ItemIsUserCheckable | QtCore.Qt.ItemFlag.ItemIsEnabled)
            it_chk.setCheckState(
                QtCore.Qt.CheckState.Checked if an.name in checked else QtCore.Qt.CheckState.Unchecked
            )
            self.an_table.setItem(r, 0, it_chk)
            for c_idx, txt in enumerate((an.name, f"{an.log_kw:.2f}", f"{an.uv_lambda_max_nm:.0f}"), start=1):
                it = QtWidgets.QTableWidgetItem(txt)
                it.setFlags(it.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                self.an_table.setItem(r, c_idx, it)
            self.an_table.setItem(r, 4, QtWidgets.QTableWidgetItem(f"{an.conc_mg_l:.2f}"))

    def _checked_set(self) -> set[str]:
        out: set[str] = set()
        for r in range(self.an_table.rowCount()):
            if self.an_table.item(r, 0).checkState() == QtCore.Qt.CheckState.Checked:
                out.add(self.an_table.item(r, 1).text())
        return out

    def _on_add_custom_analyte(self) -> None:
        name = self.ed_an_name.text().strip()
        if not name:
            self.lbl_err.setText("Analit adı boş olamaz.")
            return
        cur_checked = self._checked_set()
        an = Analyte(
            name=name,
            formula=self.ed_formula.text().strip() or "C8H10O2",
            monoisotopic_mass=self.sp_mw.value(),
            log_kw=self.sp_logkw.value(),
            s_param=max(1.5, 1.8 + 0.9 * max(0.0, self.sp_logkw.value())),
            delta_h_kj_mol=-12.0,
            pka=self.sp_pka.value(),
            charge_type=self.cb_charge.currentText(),
            uv_lambda_max_nm=self.sp_wl.value(),
            uv_sigma_nm=18.0,
            epsilon_max=2.1,
            conc_mg_l=self.sp_an_conc.value(),
        )
        try:
            register_custom_analyte(an)
        except ValueError as exc:
            self.lbl_err.setText(str(exc))
            return
        cur_checked.add(an.name)
        self.lbl_err.setText("")
        self._populate_analytes(checked_names=cur_checked)

    def _on_save(self) -> None:
        selected: list[Analyte] = []
        for r in range(self.an_table.rowCount()):
            if self.an_table.item(r, 0).checkState() == QtCore.Qt.CheckState.Checked:
                name = self.an_table.item(r, 1).text()
                base = ANALYTE_LIBRARY[name]
                try:
                    conc = float(self.an_table.item(r, 4).text())
                    if not math.isfinite(conc) or not (0.01 <= conc <= 1e7):
                        raise ValueError("invalid")
                except ValueError:
                    self.lbl_err.setText(f"Geçersiz stok konsantrasyonu ({name}): sonlu ve 0.01–1e7 aralığında olmalıdır.")
                    return
                selected.append(replace(base, conc_mg_l=conc))
        try:
            mix_name = self.ed_mix_name.text().strip()
            register_custom_mix(mix_name, selected)
        except ValueError as exc:
            self.lbl_err.setText(str(exc))
            return
        self.created_mix_name = mix_name
        self.accept()


class SamplePrepDialog(QtWidgets.QDialog):
    """Tartım (mg) ve seyreltme hesabıyla vial stok konsantrasyonunu ve DF'yi belirler."""

    def __init__(self, vial: VialSample, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Gravimetrik Numune Hazırlama — Vial #{vial.vial_num}")
        self.resize(400, 260)
        self.result_stock_mg_l: float = 0.0
        self.result_df: float = 1.0
        self.result_mass_mg: float = vial.prep_mass_mg or 25.0
        self.result_flask_ml: float = vial.prep_volume_ml or 100.0
        self._build_ui()
        self._recalc()

    def _build_ui(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.sp_mass = QtWidgets.QDoubleSpinBox()
        self.sp_mass.setRange(0.1, 10000.0)
        self.sp_mass.setValue(self.result_mass_mg)
        self.sp_mass.setSuffix(" mg")
        self.sp_mass.valueChanged.connect(self._recalc)

        self.sp_flask = QtWidgets.QDoubleSpinBox()
        self.sp_flask.setRange(1.0, 2000.0)
        self.sp_flask.setValue(self.result_flask_ml)
        self.sp_flask.setSuffix(" mL")
        self.sp_flask.valueChanged.connect(self._recalc)

        self.sp_aliq = QtWidgets.QDoubleSpinBox()
        self.sp_aliq.setRange(0.1, 100.0)
        self.sp_aliq.setValue(1.0)
        self.sp_aliq.setSuffix(" mL")
        self.sp_aliq.valueChanged.connect(self._recalc)

        self.sp_final = QtWidgets.QDoubleSpinBox()
        self.sp_final.setRange(0.5, 500.0)
        self.sp_final.setValue(10.0)
        self.sp_final.setSuffix(" mL")
        self.sp_final.valueChanged.connect(self._recalc)

        form.addRow("Tartım (mg):", self.sp_mass)
        form.addRow("Balon Joje (mL):", self.sp_flask)
        form.addRow("Alınan Pipet (mL):", self.sp_aliq)
        form.addRow("Son Seyreltme (mL):", self.sp_final)
        lay.addLayout(form)

        self.lbl_preview = QtWidgets.QLabel("")
        self.lbl_preview.setStyleSheet("background: #e2e8f0; padding: 6px; font-weight: 700; color: #0f172a;")
        self.lbl_preview.setWordWrap(True)
        lay.addWidget(self.lbl_preview)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        b_ok = QtWidgets.QPushButton("Viale Uygula")
        b_ok.setStyleSheet("background: #15803d; color: #ffffff; font-weight: 700;")
        b_ok.clicked.connect(self.accept)
        b_ca = QtWidgets.QPushButton("İptal")
        b_ca.clicked.connect(self.reject)
        btns.addWidget(b_ok)
        btns.addWidget(b_ca)
        lay.addLayout(btns)

    def _recalc(self) -> None:
        stock, df = compute_gravimetric_conc_mg_l(
            self.sp_mass.value(), self.sp_flask.value(), self.sp_aliq.value(), self.sp_final.value()
        )
        self.result_stock_mg_l = stock
        self.result_df = df
        self.result_mass_mg = self.sp_mass.value()
        self.result_flask_ml = self.sp_flask.value()
        inj_c = stock / max(1e-6, df)
        self.lbl_preview.setText(
            f"Stok: {stock:.2f} mg/L  |  Seyreltme Faktörü (DF): {df:.2f}×  |  Enjekte: {inj_c:.2f} mg/L"
        )


class CalibrationSeriesDialog(QtWidgets.QDialog):
    """Seçilen karışım için tek tıkla çok seviyeli kalibrasyon + numune tepsisi üretir."""

    def __init__(self, current_mix: str, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Standart Kalibrasyon Serisi & Numune Tepsisi Oluştur")
        self.resize(440, 220)
        self.generated_vials: list[VialSample] | None = None

        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()

        self.cb_mix = QtWidgets.QComboBox()
        self.cb_mix.addItems(list(SAMPLE_MIXES.keys()))
        if current_mix in SAMPLE_MIXES:
            self.cb_mix.setCurrentText(current_mix)

        self.ed_levels = QtWidgets.QLineEdit("25, 50, 100, 150")
        self.chk_blind = QtWidgets.QCheckBox("Kör QC (Bilinmeyen Assay Doğrulama) Vial'i Ekle")
        self.chk_blind.setChecked(True)
        self.sp_blind = QtWidgets.QDoubleSpinBox()
        self.sp_blind.setRange(50.0, 150.0)
        self.sp_blind.setValue(96.0)
        self.sp_blind.setSuffix(" %")

        form.addRow("Karışım:", self.cb_mix)
        form.addRow("Seviyeler (%):", self.ed_levels)
        form.addRow("", self.chk_blind)
        form.addRow("Hedef Blind Assay:", self.sp_blind)
        lay.addLayout(form)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        b_ok = QtWidgets.QPushButton("Tepsiyi Oluştur")
        b_ok.setStyleSheet("background: #1c4e80; color: #ffffff; font-weight: 700;")
        b_ok.clicked.connect(self._on_build)
        b_ca = QtWidgets.QPushButton("İptal")
        b_ca.clicked.connect(self.reject)
        btns.addWidget(b_ok)
        btns.addWidget(b_ca)
        lay.addLayout(btns)

    def _on_build(self) -> None:
        lvls: list[float] = []
        for tok in self.ed_levels.text().replace(";", ",").split(","):
            tok = tok.strip()
            if tok:
                try:
                    val = float(tok)
                    if val > 0.0:
                        lvls.append(val)
                except ValueError:
                    pass
        if not lvls:
            lvls = [25.0, 50.0, 100.0, 150.0]
        self.generated_vials = build_calibration_rack(
            self.cb_mix.currentText(),
            levels_pct=lvls,
            include_blind=self.chk_blind.isChecked(),
            blind_true_pct=self.sp_blind.value(),
        )
        self.accept()


class VialRackPanel(QtWidgets.QWidget):
    """Vial #1..#N numune/standart/blank konsantrasyon editörü, özel karışım ve QC Batch üreticisi."""

    vialsChanged = QtCore.Signal()
    qcBatchRequested = QtCore.Signal(list)  # list[BatchRow]
    mixLibraryChanged = QtCore.Signal(str)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.vials: list[VialSample] = default_qc_vial_rack()
        self._loading = False
        self._build_ui()
        self._refresh_vial_table(select_row=0)

    def _build_ui(self) -> None:
        root = QtWidgets.QHBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(6)

        # Sol: Vial listesi ve 2 satırlı kompakt aksiyon butonları
        left = QtWidgets.QWidget()
        l_lay = QtWidgets.QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 0, 0)
        l_lay.setSpacing(4)

        btn_row1 = QtWidgets.QHBoxLayout()
        self.btn_add = QtWidgets.QPushButton("Yeni Vial")
        self.btn_add.clicked.connect(self._add_vial)
        self.btn_del = QtWidgets.QPushButton("Vial Sil")
        self.btn_del.clicked.connect(self._remove_vial)
        self.btn_blind = QtWidgets.QPushButton("Bilinmeyen QC")
        self.btn_blind.clicked.connect(self._add_blind_unknown)
        self.btn_qc_batch = QtWidgets.QPushButton("QC Sequence Batch")
        self.btn_qc_batch.setStyleSheet("background: #1c4e80; color: #ffffff; font-weight: 700;")
        self.btn_qc_batch.clicked.connect(self._emit_qc_batch)
        btn_row1.addWidget(self.btn_add)
        btn_row1.addWidget(self.btn_del)
        btn_row1.addWidget(self.btn_blind)
        btn_row1.addWidget(self.btn_qc_batch)
        l_lay.addLayout(btn_row1)

        btn_row2 = QtWidgets.QHBoxLayout()
        self.btn_custom_mix = QtWidgets.QPushButton("+ Özel Karışım / Analit")
        self.btn_custom_mix.clicked.connect(self._open_custom_mix_dialog)
        self.btn_prep = QtWidgets.QPushButton("Tartım / Seyreltme")
        self.btn_prep.clicked.connect(self._open_sample_prep_dialog)
        self.btn_cal_series = QtWidgets.QPushButton("Standart Serisi Üret")
        self.btn_cal_series.clicked.connect(self._open_calibration_series_dialog)
        btn_row2.addWidget(self.btn_custom_mix)
        btn_row2.addWidget(self.btn_prep)
        btn_row2.addWidget(self.btn_cal_series)
        l_lay.addLayout(btn_row2)

        self.vial_table = QtWidgets.QTableWidget(0, 6)
        self.vial_table.setHorizontalHeaderLabels(["Vial#", "Numune Adı", "Tip", "Lvl", "Karışım", "DF"])
        self.vial_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.vial_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.vial_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.vial_table.currentCellChanged.connect(self._on_row_selected)
        l_lay.addWidget(self.vial_table)
        root.addWidget(left, 3)

        # Sağ: Seçili Vial düzenleyici + analit mg/L konsantrasyonları
        right = QtWidgets.QGroupBox("Seçili Vial Özellikleri & Analit Konsantrasyonları")
        r_lay = QtWidgets.QVBoxLayout(right)
        r_lay.setContentsMargins(6, 6, 6, 6)
        r_lay.setSpacing(4)

        form = QtWidgets.QFormLayout()
        self.ed_name = QtWidgets.QLineEdit()
        self.ed_name.textChanged.connect(self._apply_editor_changes)

        self.cb_type = QtWidgets.QComboBox()
        self.cb_type.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_type.setMinimumContentsLength(8)
        self.cb_type.addItems(["Blank", "Standard", "Unknown"])
        self.cb_type.currentTextChanged.connect(self._apply_editor_changes)

        self.sp_level = QtWidgets.QSpinBox()
        self.sp_level.setRange(0, 20)
        self.sp_level.valueChanged.connect(self._apply_editor_changes)

        self.cb_mix = QtWidgets.QComboBox()
        self.cb_mix.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cb_mix.setMinimumContentsLength(12)
        self.cb_mix.addItems(list(SAMPLE_MIXES.keys()))
        self.cb_mix.currentTextChanged.connect(self._on_mix_changed)

        self.sp_scale = QtWidgets.QDoubleSpinBox()
        self.sp_scale.setRange(0.0, 20.0)
        self.sp_scale.setSingleStep(0.1)
        self.sp_scale.setValue(1.0)
        self.sp_scale.valueChanged.connect(self._apply_editor_changes)

        self.sp_df = QtWidgets.QDoubleSpinBox()
        self.sp_df.setRange(0.1, 1000.0)
        self.sp_df.setSingleStep(0.5)
        self.sp_df.setValue(1.0)
        self.sp_df.valueChanged.connect(self._apply_editor_changes)

        form.addRow("Ad:", self.ed_name)
        row_tl = QtWidgets.QHBoxLayout()
        row_tl.addWidget(self.cb_type)
        row_tl.addWidget(QtWidgets.QLabel("Lvl:"))
        row_tl.addWidget(self.sp_level)
        form.addRow("Tip / Level#:", row_tl)
        form.addRow("Karışım:", self.cb_mix)
        row_sd = QtWidgets.QHBoxLayout()
        row_sd.addWidget(self.sp_scale)
        row_sd.addWidget(QtWidgets.QLabel("DF:"))
        row_sd.addWidget(self.sp_df)
        form.addRow("Ölçek / Seyreltme:", row_sd)
        r_lay.addLayout(form)

        self.conc_table = QtWidgets.QTableWidget(0, 2)
        self.conc_table.setHorizontalHeaderLabels(["Analit", "Stok Kons. (mg/L)"])
        self.conc_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.conc_table.itemChanged.connect(self._on_conc_edited)
        r_lay.addWidget(self.conc_table)
        root.addWidget(right, 2)

    def get_vial(self, vial_num: int) -> VialSample | None:
        for v in self.vials:
            if v.vial_num == vial_num:
                return v
        return None

    def refresh_mix_choices(self, select_mix: str | None = None) -> None:
        cur = select_mix or self.cb_mix.currentText()
        self._loading = True
        self.cb_mix.clear()
        self.cb_mix.addItems(list(SAMPLE_MIXES.keys()))
        if cur in SAMPLE_MIXES:
            self.cb_mix.setCurrentText(cur)
        self._loading = False

    def _refresh_vial_table(self, select_row: int = 0) -> None:
        self._loading = True
        self.vial_table.setRowCount(len(self.vials))
        for r, v in enumerate(self.vials):
            vals = [str(v.vial_num), v.name, v.sample_type, str(v.level_num), v.mix_name.split("(")[0].strip(), f"{v.dilution_factor:.1f}"]
            for c, txt in enumerate(vals):
                self.vial_table.setItem(r, c, QtWidgets.QTableWidgetItem(txt))
        self._loading = False
        if self.vials:
            row = max(0, min(select_row, len(self.vials) - 1))
            self.vial_table.selectRow(row)
            self._load_editor(row)

    def _on_row_selected(self, row: int, _col: int, _prev_r: int, _prev_c: int) -> None:
        if not self._loading and 0 <= row < len(self.vials):
            self._load_editor(row)

    def _load_editor(self, row: int) -> None:
        self._loading = True
        v = self.vials[row]
        self.ed_name.setText(v.name)
        self.cb_type.setCurrentText(v.sample_type)
        self.sp_level.setValue(v.level_num)
        self.cb_mix.setCurrentText(v.mix_name)
        self.sp_scale.setValue(v.scale_factor)
        self.sp_df.setValue(v.dilution_factor)
        self._populate_conc_table(v)
        self._loading = False

    def _populate_conc_table(self, v: VialSample) -> None:
        analytes = SAMPLE_MIXES.get(v.mix_name, [])
        self.conc_table.blockSignals(True)
        self.conc_table.setRowCount(len(analytes))
        for r, an in enumerate(analytes):
            it_name = QtWidgets.QTableWidgetItem(an.name)
            it_name.setFlags(it_name.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
            val = 0.0 if v.sample_type == "Blank" else v.custom_concentrations.get(an.name, an.conc_mg_l * v.scale_factor)
            self.conc_table.setItem(r, 0, it_name)
            self.conc_table.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{val:.3f}"))
        self.conc_table.blockSignals(False)

    def _on_mix_changed(self) -> None:
        if self._loading:
            return
        row = self.vial_table.currentRow()
        if 0 <= row < len(self.vials):
            self.vials[row].custom_concentrations.clear()
        self._apply_editor_changes()

    def _apply_editor_changes(self) -> None:
        if self._loading:
            return
        row = self.vial_table.currentRow()
        if not (0 <= row < len(self.vials)):
            return
        v = self.vials[row]
        self.vials[row] = replace(
            v,
            name=self.ed_name.text().strip() or f"Vial-{v.vial_num}",
            sample_type=self.cb_type.currentText(),
            level_num=self.sp_level.value(),
            mix_name=self.cb_mix.currentText(),
            scale_factor=self.sp_scale.value(),
            dilution_factor=self.sp_df.value(),
        )
        self._loading = True
        self._populate_conc_table(self.vials[row])
        self.vial_table.item(row, 1).setText(self.vials[row].name)
        self.vial_table.item(row, 2).setText(self.vials[row].sample_type)
        self.vial_table.item(row, 3).setText(str(self.vials[row].level_num))
        self.vial_table.item(row, 4).setText(self.vials[row].mix_name.split("(")[0].strip())
        self.vial_table.item(row, 5).setText(f"{self.vials[row].dilution_factor:.1f}")
        self._loading = False
        self.vialsChanged.emit()

    def _on_conc_edited(self, item: QtWidgets.QTableWidgetItem) -> None:
        if self._loading or item.column() != 1:
            return
        row = self.vial_table.currentRow()
        if not (0 <= row < len(self.vials)):
            return
        an_item = self.conc_table.item(item.row(), 0)
        if an_item is None:
            return
        an_name = an_item.text()
        try:
            c_val = float(item.text())
        except ValueError:
            c_val = float("nan")
        if not math.isfinite(c_val) or c_val < 0.0 or c_val > 1e7:
            prev = self.vials[row].custom_concentrations.get(an_name, 0.0)
            self.conc_table.blockSignals(True)
            item.setText(f"{prev:.3f}")
            self.conc_table.blockSignals(False)
            return
        self.vials[row].custom_concentrations[an_name] = c_val
        self.vialsChanged.emit()

    def _add_vial(self) -> None:
        next_num = max((v.vial_num for v in self.vials), default=0) + 1
        cur_mix = self.cb_mix.currentText() or next(iter(SAMPLE_MIXES.keys()))
        self.vials.append(VialSample(next_num, f"Numune-{next_num}", "Unknown", 0, 1.0, 1.0, mix_name=cur_mix))
        self._refresh_vial_table(select_row=len(self.vials) - 1)
        self.vialsChanged.emit()

    def _remove_vial(self) -> None:
        row = self.vial_table.currentRow()
        if len(self.vials) <= 1 or not (0 <= row < len(self.vials)):
            return
        self.vials.pop(row)
        self._refresh_vial_table(select_row=max(0, row - 1))
        self.vialsChanged.emit()

    def _add_blind_unknown(self) -> None:
        next_num = max((v.vial_num for v in self.vials), default=0) + 1
        cur_mix = self.cb_mix.currentText() or next(iter(SAMPLE_MIXES.keys()))
        true_pct = round(random.uniform(86.0, 112.0), 1)
        self.vials.append(
            VialSample(
                next_num,
                f"Blind-QC-{next_num}",
                "Unknown",
                0,
                dilution_factor=1.0,
                scale_factor=true_pct / 100.0,
                mix_name=cur_mix,
                is_blind_unknown=True,
                true_assay_pct=true_pct,
            )
        )
        self._refresh_vial_table(select_row=len(self.vials) - 1)
        self.vialsChanged.emit()

    def _open_custom_mix_dialog(self) -> None:
        dlg = CustomMixDialog(self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.created_mix_name:
            mix_name = dlg.created_mix_name
            self.refresh_mix_choices(select_mix=mix_name)
            row = self.vial_table.currentRow()
            if 0 <= row < len(self.vials):
                self.vials[row] = replace(self.vials[row], mix_name=mix_name, custom_concentrations={})
                self._refresh_vial_table(select_row=row)
            self.mixLibraryChanged.emit(mix_name)
            self.vialsChanged.emit()

    def _open_sample_prep_dialog(self) -> None:
        row = self.vial_table.currentRow()
        if not (0 <= row < len(self.vials)):
            return
        v = self.vials[row]
        dlg = SamplePrepDialog(v, self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            custom_c = {an.name: dlg.result_stock_mg_l for an in SAMPLE_MIXES.get(v.mix_name, [])}
            self.vials[row] = replace(
                v,
                sample_type="Unknown",
                dilution_factor=dlg.result_df,
                custom_concentrations=custom_c,
                prep_mass_mg=dlg.result_mass_mg,
                prep_volume_ml=dlg.result_flask_ml,
            )
            self._refresh_vial_table(select_row=row)
            self.vialsChanged.emit()

    def _open_calibration_series_dialog(self) -> None:
        cur_mix = self.cb_mix.currentText() or next(iter(SAMPLE_MIXES.keys()))
        dlg = CalibrationSeriesDialog(cur_mix, self)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted and dlg.generated_vials:
            self.vials = dlg.generated_vials
            self._refresh_vial_table(select_row=0)
            self.vialsChanged.emit()

    def _emit_qc_batch(self) -> None:
        """Eğitim ve Ph. Eur. uyumlu tam QC Sequence oluşturur."""
        rows: list[BatchRow] = []
        for v in self.vials:
            if v.sample_type in ("Blank", "Standard"):
                rows.append(
                    BatchRow(
                        v.vial_num,
                        "1",
                        v.name,
                        f"L{v.level_num}" if v.sample_type == "Standard" else "Blank",
                        v.sample_type,
                        "Active.lcm.json",
                        f"{v.name.replace(' ', '_')}.lcd",
                        v.level_num,
                        10.0,
                    )
                )
        rep_v = self.get_vial(4) or next((v for v in self.vials if v.sample_type == "Standard"), None)
        if rep_v is not None:
            for rep_i in range(2, 5):
                rows.append(
                    BatchRow(
                        rep_v.vial_num,
                        "1",
                        rep_v.name,
                        f"Rep-{rep_i}",
                        "Standard",
                        "Active.lcm.json",
                        f"Std_L{rep_v.level_num}_Rep{rep_i:02d}.lcd",
                        rep_v.level_num,
                        10.0,
                    )
                )
        for v in self.vials:
            if v.sample_type == "Unknown":
                rows.append(
                    BatchRow(
                        v.vial_num,
                        "1",
                        v.name,
                        f"QC-{v.vial_num}",
                        "Unknown",
                        "Active.lcm.json",
                        f"{v.name.replace(' ', '_')}.lcd",
                        0,
                        10.0,
                    )
                )
        rows.append(BatchRow(-1, "1", "Bekleme (-da)", "LowFlow", "Blank", "Active-da.lcm.json", "da.lcd", 0, 0.0))
        self.qcBatchRequested.emit(rows)
