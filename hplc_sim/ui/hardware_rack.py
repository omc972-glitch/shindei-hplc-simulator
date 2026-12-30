"""İnteraktif Shindei pampam uwu-S1 Donanım Kulesi ve Canlı Çok-Dedektörlü Fizik Arayüzü (Faz 1A/1B)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __app_name__, __version__
from ..core.chemistry_db import COLUMN_PRESETS, SAMPLE_MIXES
from ..core.models import (
    DetectorMethod,
    GradientStep,
    InstrumentState,
    MethodFile,
    MRMTransition,
    OvenMethod,
    PumpMethod,
)
from ..physics.chromatography import ElutionResult, simulate_elution_profiles
from ..physics.detectors_sim import DetectorBus, DetectorOutput, extract_spectrum_at_time
from ..physics.faults import FaultConfig, active_fault_summary
from ..physics.hydraulics import compute_backpressure_mpa, evaluate_pressure_protection

_SIGNAL_COLORS = [
    (0, 102, 204),
    (204, 51, 51),
    (0, 153, 76),
    (153, 51, 204),
    (217, 119, 6),
    (13, 148, 136),
]

_STATE_LED_COLORS = {
    InstrumentState.READY: ("#16a34a", "READY"),
    InstrumentState.RUNNING: ("#2563eb", "RUN"),
    InstrumentState.PURGE_A: ("#eab308", "PURGE"),
    InstrumentState.WARM_UP: ("#eab308", "WARM"),
    InstrumentState.ERROR: ("#dc2626", "ERROR"),
    InstrumentState.SLEEP: ("#ea580c", "SLEEP"),
    InstrumentState.POWER_OFF: ("#64748b", "OFF"),
}


def _module_frame(title: str, accent: str = "#0ea5e9") -> tuple[QtWidgets.QFrame, QtWidgets.QVBoxLayout]:
    frame = QtWidgets.QFrame()
    frame.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
    frame.setStyleSheet(
        f"QFrame {{ background: #f8fafc; border: 1px solid #cbd5e1; border-left: 4px solid {accent}; border-radius: 5px; }}"
    )
    layout = QtWidgets.QVBoxLayout(frame)
    layout.setContentsMargins(8, 6, 8, 6)
    layout.setSpacing(4)
    hdr = QtWidgets.QLabel(title)
    hdr.setStyleSheet("font-weight: 700; font-size: 11px; color: #0f172a; border: none;")
    layout.addWidget(hdr)
    return frame, layout


def _vfd_label(initial_text: str) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(initial_text)
    lbl.setStyleSheet(
        "background: #0b1320; color: #38bdf8; font-family: 'Consolas', 'Courier New', monospace; "
        "font-size: 11px; padding: 5px 7px; border-radius: 3px; border: 1px solid #1e293b;"
    )
    lbl.setWordWrap(True)
    return lbl


class HardwareRackWidget(QtWidgets.QWidget):
    """pampam uwu-S1 çift kule donanım temsili (etkileşimli butonlar ve vana)."""

    parametersChanged = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.pump_on = True
        self.purging = False
        self.purge_valve_open = False
        self.system_protect = False
        self.volatile_buffer = True
        self.organic_solvent = "ACN"
        self.detector_type = "uwu-UV"
        self.current_state = InstrumentState.READY

        self._build_ui()

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        title = QtWidgets.QLabel("Shindei pampam uwu-S1 — Modüler Donanım Kulesi")
        title.setStyleSheet("font-weight: 700; font-size: 13px; color: #0f172a;")
        root.addWidget(title)

        towers = QtWidgets.QHBoxLayout()
        towers.setSpacing(8)
        left_col = QtWidgets.QVBoxLayout()
        left_col.setSpacing(6)
        right_col = QtWidgets.QVBoxLayout()
        right_col.setSpacing(6)

        # --- SOL KULE ---
        f_tray, l_tray = _module_frame("Solvent Tray (Mobil Faz & Yıkama)", "#64748b")
        row_org = QtWidgets.QHBoxLayout()
        row_org.addWidget(QtWidgets.QLabel("Organik Faz (B):"))
        self.organic_combo = QtWidgets.QComboBox()
        self.organic_combo.addItems(["ACN", "MeOH"])
        self.organic_combo.currentTextChanged.connect(self._on_organic_changed)
        row_org.addWidget(self.organic_combo)
        self.volatile_chk = QtWidgets.QCheckBox("Uçucu Tampon")
        self.volatile_chk.setChecked(True)
        self.volatile_chk.setToolTip("MS dedektörü için amonyum asetat/formik asit gibi uçucu tampon gereklidir.")
        self.volatile_chk.toggled.connect(self._on_volatile_toggled)
        row_org.addWidget(self.volatile_chk)
        l_tray.addLayout(row_org)

        self.tray_info = _vfd_label("A: Uçucu Tampon | B: ACN\nRinse: İPA:Su 1:1 (480 mL)")
        l_tray.addWidget(self.tray_info)
        left_col.addWidget(f_tray)

        f_dgu, l_dgu = _module_frame("uwu-Deg5 — Degasser", "#16a34a")
        self.dgu_lcd = _vfd_label("POWER: ON  |  VACUUM: OK (3.8 kPa)  |  5-CH")
        l_dgu.addWidget(self.dgu_lcd)
        left_col.addWidget(f_dgu)

        f_pump, l_pump = _module_frame("uwu-P1 — Solvent İletim Pompası", "#0284c7")
        self.pump_lcd = _vfd_label("FLOW: 1.000 mL/min   B.CONC: 35.0 %\nPRESS: 7.42 MPa (74 bar)  |  P.MAX: 40.0")
        l_pump.addWidget(self.pump_lcd)

        pump_btns = QtWidgets.QHBoxLayout()
        self.btn_pump = QtWidgets.QPushButton("PUMP: ON")
        self.btn_pump.setCheckable(True)
        self.btn_pump.setChecked(True)
        self.btn_pump.clicked.connect(self._on_pump_toggled)

        self.btn_purge = QtWidgets.QPushButton("PURGE: OFF")
        self.btn_purge.setCheckable(True)
        self.btn_purge.clicked.connect(self._on_purge_toggled)

        self.btn_protect = QtWidgets.QPushButton("SYS PROTECT: OFF")
        self.btn_protect.setCheckable(True)
        self.btn_protect.clicked.connect(self._on_protect_toggled)

        pump_btns.addWidget(self.btn_pump)
        pump_btns.addWidget(self.btn_purge)
        pump_btns.addWidget(self.btn_protect)
        l_pump.addLayout(pump_btns)

        self.btn_valve = QtWidgets.QPushButton("Drain / Purge Vanası: KAPALI (Kolona Akış)")
        self.btn_valve.setCheckable(True)
        self.btn_valve.setStyleSheet(
            "QPushButton { background: #1e293b; color: #f8fafc; font-weight: 600; padding: 5px; border-radius: 4px; }"
            "QPushButton:checked { background: #b45309; color: #ffffff; }"
        )
        self.btn_valve.clicked.connect(self._on_valve_toggled)
        l_pump.addWidget(self.btn_valve)
        left_col.addWidget(f_pump)

        f_sil, l_sil = _module_frame("uwu-AS1 — Oto-Örnekleyici", "#0ea5e9")
        self.sil_lcd = _vfd_label("COOLER: 15.0 °C  |  Rack 1.5mL 70 vials\nVIAL: #1  |  INJ VOL: 10.0 µL")
        l_sil.addWidget(self.sil_lcd)
        sil_btns = QtWidgets.QHBoxLayout()
        self.btn_rinse = QtWidgets.QPushButton("Rinse")
        self.btn_rinse.clicked.connect(lambda: self._flash_cbm("uwu-AS1: İğne yıkama (İPA:Su 500 µL) tamam."))
        self.btn_inject = QtWidgets.QPushButton("Tekrar Simüle Et")
        self.btn_inject.clicked.connect(self.parametersChanged.emit)
        sil_btns.addWidget(self.btn_rinse)
        sil_btns.addWidget(self.btn_inject)
        l_sil.addLayout(sil_btns)
        left_col.addWidget(f_sil)
        left_col.addStretch(1)

        # --- SAĞ KULE ---
        f_cbm, l_cbm = _module_frame("uwu-Ctl — Sistem Kontrolcü", "#334155")
        led_row = QtWidgets.QHBoxLayout()
        self.led_badge = QtWidgets.QLabel("● READY")
        self.led_badge.setStyleSheet("color: #16a34a; font-weight: 700; font-size: 12px; border: none;")
        led_row.addWidget(self.led_badge)
        led_row.addStretch(1)
        self.btn_clear_err = QtWidgets.QPushButton("Hatayı Temizle [CE]")
        self.btn_clear_err.clicked.connect(self._on_clear_error)
        led_row.addWidget(self.btn_clear_err)
        l_cbm.addLayout(led_row)
        self.cbm_lcd = _vfd_label("LINK: Optical Fiber + LAN (5001)\nMSG: Sistem analize hazır.")
        l_cbm.addWidget(self.cbm_lcd)
        right_col.addWidget(f_cbm)

        f_det, l_det = _module_frame("Modüler Dedektör Yuvası", "#7c3aed")
        det_row = QtWidgets.QHBoxLayout()
        det_row.addWidget(QtWidgets.QLabel("Aktif Dedektör:"))
        self.detector_combo = QtWidgets.QComboBox()
        self.detector_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.detector_combo.setMinimumContentsLength(10)
        self.detector_combo.addItems(["uwu-UV", "uwu-PDA", "uwu-FL", "uwu-RI", "uwu-MS1", "uwu-MS3"])
        self.detector_combo.currentTextChanged.connect(self._on_detector_changed)
        det_row.addWidget(self.detector_combo)
        l_det.addLayout(det_row)
        self.det_lcd = _vfd_label("uwu-UV UV-Vis  |  D2 LAMP: ON\nCH1: 254 nm  |  CELL: 40.0 °C")
        l_det.addWidget(self.det_lcd)
        right_col.addWidget(f_det)

        f_oven, l_oven = _module_frame("uwu-Ov1 — Kolon Fırını", "#d97706")
        self.oven_lcd = _vfd_label("SET: 40.0 °C  |  ACTUAL: 40.0 °C  |  T.MAX: 85 °C\nCOLUMN: 150x4.6 mm (5 µm, Type B)")
        l_oven.addWidget(self.oven_lcd)
        right_col.addWidget(f_oven)
        right_col.addStretch(1)

        towers.addLayout(left_col, 1)
        towers.addLayout(right_col, 1)
        root.addLayout(towers)

    def _on_organic_changed(self, text: str) -> None:
        self.organic_solvent = text
        self.parametersChanged.emit()

    def _on_volatile_toggled(self, checked: bool) -> None:
        self.volatile_buffer = checked
        self.parametersChanged.emit()

    def _on_pump_toggled(self, checked: bool) -> None:
        self.pump_on = checked
        self.btn_pump.setText("PUMP: ON" if checked else "PUMP: OFF")
        self.parametersChanged.emit()

    def _on_purge_toggled(self, checked: bool) -> None:
        self.purging = checked
        self.btn_purge.setText("PURGE: ON" if checked else "PURGE: OFF")
        self.parametersChanged.emit()

    def _on_protect_toggled(self, checked: bool) -> None:
        self.system_protect = checked
        self.btn_protect.setText("SYS PROTECT: ON" if checked else "SYS PROTECT: OFF")
        self.parametersChanged.emit()

    def _on_valve_toggled(self, checked: bool) -> None:
        self.purge_valve_open = checked
        if checked:
            self.btn_valve.setText("Drain / Purge Vanası: AÇIK (Atığa Baypas)")
        else:
            self.btn_valve.setText("Drain / Purge Vanası: KAPALI (Kolona Akış)")
        self.parametersChanged.emit()

    def _on_detector_changed(self, text: str) -> None:
        self.detector_type = text
        self.parametersChanged.emit()

    def _on_clear_error(self) -> None:
        if self.purging and not self.purge_valve_open:
            self.purging = False
            self.btn_purge.setChecked(False)
            self.btn_purge.setText("PURGE: OFF")
        self.parametersChanged.emit()

    def _flash_cbm(self, msg: str) -> None:
        self.cbm_lcd.setText(f"LINK: Optical Fiber + LAN (5001)\nMSG: {msg}")

    def update_readouts(
        self,
        method: MethodFile,
        pressure_mpa: float,
        eff_flow: float,
        inj_vol_ul: float,
        status_code: str,
        message: str | None,
    ) -> None:
        bar = pressure_mpa * 10.0
        self.tray_info.setText(
            f"A: {'Uçucu' if self.volatile_buffer else 'Fosfat'} Tampon | B: {self.organic_solvent}\n"
            "Rinse: İPA:Su 1:1 (480 mL)"
        )
        self.pump_lcd.setText(
            f"FLOW: {eff_flow:.3f} mL/min   B.CONC: {method.pump.b_conc:.1f} %\n"
            f"PRESS: {pressure_mpa:.2f} MPa ({bar:.0f} bar)  |  P.MAX: {method.pump.p_max_mpa:.1f}"
        )
        self.sil_lcd.setText(
            f"COOLER: {method.autosampler.cooler_temp_c:.1f} °C  |  {method.autosampler.rack_type}\n"
            f"VIAL: #1  |  INJ VOL: {inj_vol_ul:.1f} µL"
        )
        col = method.column
        self.oven_lcd.setText(
            f"SET: {method.oven.temp_c:.1f} °C  |  ACTUAL: {method.oven.temp_c:.1f} °C  |  T.MAX: {method.oven.max_temp_c:.0f} °C\n"
            f"COL: {col.length_mm:.0f}x{col.id_mm:.1f}mm ({col.particle_um:.1f}µm, Type {col.silica_type}) | Vm={col.column_volume_ml:.2f}mL"
        )

        det = method.detectors[0]
        det_desc = {
            "uwu-UV": f"uwu-UV UV-Vis | D2 {det.lamp} | Ch1: {det.wavelength_ch1_nm:.0f} nm",
            "uwu-PDA": f"uwu-PDA PDA | 190–400 nm 3D | Ch1: {det.wavelength_ch1_nm:.0f} nm",
            "uwu-FL": f"uwu-FL Floresans | Ex {det.ex_nm:.0f} / Em {det.em_nm:.0f} nm",
            "uwu-RI": "uwu-RI Ref. İndeks | Yalnız İzokratik",
            "uwu-MS1": f"uwu-MS1 Single Quad | {det.ms_ion_source} {det.ms_mode}",
            "uwu-MS3": f"uwu-MS3 Triple Quad | {det.ms_ion_source} {det.ms_mode}",
        }.get(self.detector_type, self.detector_type)
        self.det_lcd.setText(det_desc)

        if status_code == "ERROR":
            state = InstrumentState.ERROR
        elif self.purging:
            state = InstrumentState.PURGE_A
        elif not self.pump_on or eff_flow <= 0.0:
            state = InstrumentState.SLEEP
        else:
            state = InstrumentState.READY
        self.current_state = state
        color, tag = _STATE_LED_COLORS.get(state, ("#16a34a", "READY"))
        self.led_badge.setText(f"● {tag}")
        self.led_badge.setStyleSheet(f"color: {color}; font-weight: 700; font-size: 12px; border: none;")
        msg_txt = message or "Sistem normal fiziksel akışta."
        self.cbm_lcd.setText(f"LINK: Optical Fiber + LAN (5001)\nMSG: {msg_txt}")


class HardwarePhysicsWindow(QtWidgets.QMainWindow):
    """Faz 1A/1B: İnteraktif pampam uwu-S1 kulesi + çok-dedektörlü canlı fizik paneli."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{__app_name__} v{__version__} — Faz 1B Donanım, Dedektör & Arıza Motoru")
        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1220, max(900, avail.width() - 48))
            h = min(700, max(560, avail.height() - 60))
        else:
            w, h = 1180, 680
        self.resize(w, h)
        self.last_result: ElutionResult | None = None
        self.last_detector_output: DetectorOutput | None = None
        self.last_status: tuple[str, float, str | None] = ("OK", 1.0, None)

        self._build_ui()
        self.recompute_physics()

    def _build_ui(self) -> None:
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        self.rack = HardwareRackWidget()
        self.rack.parametersChanged.connect(self.recompute_physics)

        rack_scroll = QtWidgets.QScrollArea(splitter)
        rack_scroll.setWidgetResizable(True)
        rack_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        rack_scroll.setMinimumWidth(320)
        rack_scroll.setWidget(self.rack)
        splitter.addWidget(rack_scroll)

        right_panel = QtWidgets.QWidget(splitter)
        right_panel.setMinimumWidth(460)
        r_layout = QtWidgets.QVBoxLayout(right_panel)
        r_layout.setContentsMargins(6, 6, 6, 6)
        r_layout.setSpacing(5)

        # --- Kontrol Çubuğu ---
        ctrl_box = QtWidgets.QGroupBox("Yöntem, Dedektör ve Fiziksel Arıza Enjeksiyon Parametreleri")
        grid = QtWidgets.QGridLayout(ctrl_box)
        grid.setSpacing(4)

        self.mix_combo = QtWidgets.QComboBox()
        self.mix_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.mix_combo.setMinimumContentsLength(12)
        self.mix_combo.addItems(list(SAMPLE_MIXES.keys()))
        self.mix_combo.currentTextChanged.connect(self.recompute_physics)

        self.col_combo = QtWidgets.QComboBox()
        self.col_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.col_combo.setMinimumContentsLength(12)
        self.col_combo.addItems(list(COLUMN_PRESETS.keys()))
        self.col_combo.currentTextChanged.connect(self.recompute_physics)

        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.mode_combo.setMinimumContentsLength(10)
        self.mode_combo.addItems(["İzokratik", "Gradyan (LPGE)"])
        self.mode_combo.currentTextChanged.connect(self.recompute_physics)

        self.flow_spin = QtWidgets.QDoubleSpinBox()
        self.flow_spin.setRange(0.1, 10.0)
        self.flow_spin.setSingleStep(0.1)
        self.flow_spin.setValue(1.0)
        self.flow_spin.setSuffix(" mL/dk")
        self.flow_spin.valueChanged.connect(self.recompute_physics)

        self.b_start_spin = QtWidgets.QDoubleSpinBox()
        self.b_start_spin.setRange(0.0, 100.0)
        self.b_start_spin.setValue(35.0)
        self.b_start_spin.setSuffix(" %B")
        self.b_start_spin.valueChanged.connect(self.recompute_physics)

        self.b_end_spin = QtWidgets.QDoubleSpinBox()
        self.b_end_spin.setRange(0.0, 100.0)
        self.b_end_spin.setValue(85.0)
        self.b_end_spin.setSuffix(" %B son")
        self.b_end_spin.valueChanged.connect(self.recompute_physics)

        self.temp_spin = QtWidgets.QDoubleSpinBox()
        self.temp_spin.setRange(4.0, 90.0)
        self.temp_spin.setValue(40.0)
        self.temp_spin.setSuffix(" °C")
        self.temp_spin.valueChanged.connect(self.recompute_physics)

        self.ph_spin = QtWidgets.QDoubleSpinBox()
        self.ph_spin.setRange(1.5, 11.0)
        self.ph_spin.setSingleStep(0.5)
        self.ph_spin.setValue(7.0)
        self.ph_spin.valueChanged.connect(self.recompute_physics)

        self.inj_spin = QtWidgets.QDoubleSpinBox()
        self.inj_spin.setRange(0.5, 200.0)
        self.inj_spin.setValue(10.0)
        self.inj_spin.setSuffix(" µL")
        self.inj_spin.valueChanged.connect(self.recompute_physics)

        self.pmax_spin = QtWidgets.QDoubleSpinBox()
        self.pmax_spin.setRange(1.0, 130.0)
        self.pmax_spin.setValue(40.0)
        self.pmax_spin.setSuffix(" MPa")
        self.pmax_spin.valueChanged.connect(self.recompute_physics)

        self.stop_spin = QtWidgets.QDoubleSpinBox()
        self.stop_spin.setRange(2.0, 60.0)
        self.stop_spin.setValue(15.0)
        self.stop_spin.setSuffix(" dk")
        self.stop_spin.valueChanged.connect(self.recompute_physics)

        # Dedektör hızlı kontrolleri
        self.wl_spin = QtWidgets.QDoubleSpinBox()
        self.wl_spin.setRange(190.0, 700.0)
        self.wl_spin.setValue(254.0)
        self.wl_spin.setSuffix(" nm")
        self.wl_spin.valueChanged.connect(self.recompute_physics)

        self.ms_mode_combo = QtWidgets.QComboBox()
        self.ms_mode_combo.addItems(["SCAN", "SIM", "MRM"])
        self.ms_mode_combo.currentTextChanged.connect(self.recompute_physics)

        self.polarity_combo = QtWidgets.QComboBox()
        self.polarity_combo.addItems(["+", "-"])
        self.polarity_combo.currentTextChanged.connect(self.recompute_physics)

        # 9 kök nedenli fiziksel arıza kontrolleri
        self.chk_air = QtWidgets.QCheckBox("Hava Kabarcığı")
        self.chk_clog = QtWidgets.QCheckBox("Frit Tıkanması")
        self.chk_leak = QtWidgets.QCheckBox("Ön-Kolon Sızıntı")
        self.chk_post_leak = QtWidgets.QCheckBox("Enj. Sonrası Sızıntı")
        self.chk_eq = QtWidgets.QCheckBox("Yetersiz Dengeleme")
        self.chk_aged_lamp = QtWidgets.QCheckBox("Yaşlı Lamba/Spike")
        self.chk_ghost = QtWidgets.QCheckBox("Ghost Pik")
        self.chk_needle = QtWidgets.QCheckBox("Tıkalı İğne")
        self.chk_aged = QtWidgets.QCheckBox("Yaşlı Kolon (1500CV)")
        for chk in (
            self.chk_air,
            self.chk_clog,
            self.chk_leak,
            self.chk_post_leak,
            self.chk_eq,
            self.chk_aged_lamp,
            self.chk_ghost,
            self.chk_needle,
            self.chk_aged,
        ):
            chk.toggled.connect(self.recompute_physics)

        grid.addWidget(QtWidgets.QLabel("Örnek:"), 0, 0)
        grid.addWidget(self.mix_combo, 0, 1, 1, 2)
        grid.addWidget(QtWidgets.QLabel("Kolon:"), 0, 3)
        grid.addWidget(self.col_combo, 0, 4, 1, 2)

        grid.addWidget(QtWidgets.QLabel("Mod / Akış:"), 1, 0)
        mf_row = QtWidgets.QHBoxLayout()
        mf_row.addWidget(self.mode_combo)
        mf_row.addWidget(self.flow_spin)
        grid.addLayout(mf_row, 1, 1, 1, 2)
        grid.addWidget(QtWidgets.QLabel("%B Başl. / Son:"), 1, 3)
        b_row = QtWidgets.QHBoxLayout()
        b_row.addWidget(self.b_start_spin)
        b_row.addWidget(self.b_end_spin)
        grid.addLayout(b_row, 1, 4, 1, 2)

        grid.addWidget(QtWidgets.QLabel("Fırın / pH:"), 2, 0)
        tp_row = QtWidgets.QHBoxLayout()
        tp_row.addWidget(self.temp_spin)
        tp_row.addWidget(self.ph_spin)
        grid.addLayout(tp_row, 2, 1)
        grid.addWidget(QtWidgets.QLabel("Enj. / Süre / P.MAX:"), 2, 2)
        is_row = QtWidgets.QHBoxLayout()
        is_row.addWidget(self.inj_spin)
        is_row.addWidget(self.stop_spin)
        is_row.addWidget(self.pmax_spin)
        grid.addLayout(is_row, 2, 3, 1, 3)

        grid.addWidget(QtWidgets.QLabel("Dedektör Ayarı (λ / MS / Pol):"), 3, 0, 1, 2)
        det_ctrl = QtWidgets.QHBoxLayout()
        det_ctrl.addWidget(self.wl_spin)
        det_ctrl.addWidget(self.ms_mode_combo)
        det_ctrl.addWidget(self.polarity_combo)
        grid.addLayout(det_ctrl, 3, 2, 1, 4)

        f_grid = QtWidgets.QGridLayout()
        fault_widgets = [
            self.chk_air,
            self.chk_clog,
            self.chk_leak,
            self.chk_post_leak,
            self.chk_eq,
            self.chk_aged_lamp,
            self.chk_ghost,
            self.chk_needle,
            self.chk_aged,
        ]
        for idx, w in enumerate(fault_widgets):
            f_grid.addWidget(w, idx // 3, idx % 3)
        grid.addLayout(f_grid, 4, 0, 1, 6)

        r_layout.addWidget(ctrl_box)

        # --- Üst Grafik: Gerçek Dedektör Kromatogramı ---
        self.elution_plot = pg.PlotWidget(title="Dedektör Kromatogramı")
        self.elution_plot.setBackground("w")
        self.elution_plot.setLabel("bottom", "Zaman", units="dk")
        self.elution_plot.setLabel("left", "Sinyal", units="mAU")
        self.elution_plot.showGrid(x=True, y=True, alpha=0.25)
        self.elution_plot.addLegend(offset=(10, 10))
        self.elution_plot.setMinimumHeight(140)
        r_layout.addWidget(self.elution_plot, 3)

        # --- Alt Sekmeler: Basınç & Canlı Spektrum ---
        self.lower_tabs = QtWidgets.QTabWidget()
        self.lower_tabs.setMinimumHeight(120)

        self.pressure_plot = pg.PlotWidget(title="Hidrolik Geri Basınç ΔP(t) (MPa)")
        self.pressure_plot.setBackground("w")
        self.pressure_plot.setLabel("bottom", "Zaman", units="dk")
        self.pressure_plot.setLabel("left", "Basınç", units="MPa")
        self.pressure_plot.showGrid(x=True, y=True, alpha=0.25)
        self.pressure_plot.setXLink(self.elution_plot)
        self.lower_tabs.addTab(self.pressure_plot, "Hidrolik Basınç ΔP(t)")

        self.spectrum_plot = pg.PlotWidget(title="Canlı Spektrum (PDA UV / MS m/z)")
        self.spectrum_plot.setBackground("w")
        self.spectrum_plot.setLabel("bottom", "Eksen")
        self.spectrum_plot.setLabel("left", "Şiddet")
        self.spectrum_plot.showGrid(x=True, y=True, alpha=0.25)
        self.lower_tabs.addTab(self.spectrum_plot, "Canlı Spektrum (PDA / MS)")
        r_layout.addWidget(self.lower_tabs, 2)

        # --- Özet & Pik Tablosu ---
        self.summary_label = QtWidgets.QLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Minimum
        )
        self.summary_label.setStyleSheet(
            "background: #e2e8f0; color: #0f172a; padding: 5px 8px; border-radius: 4px; font-weight: 600;"
        )
        r_layout.addWidget(self.summary_label)

        self.peak_table = QtWidgets.QTableWidget(0, 7)
        self.peak_table.setHorizontalHeaderLabels(
            ["Analit", "t_R (dk)", "k'", "N (Plaka)", "σ (dk)", "τ Asimetri (dk)", "Maks. Kons. (mg/L)"]
        )
        self.peak_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.peak_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.peak_table.setMinimumHeight(90)
        self.peak_table.setMaximumHeight(135)
        r_layout.addWidget(self.peak_table)

        splitter.addWidget(right_panel)
        splitter.setSizes([400, 780])
        self.setCentralWidget(splitter)

    def _build_fault_config(self) -> FaultConfig:
        return FaultConfig(
            purge_valve_open=self.rack.purge_valve_open,
            pump_air_bubble=0.8 if self.chk_air.isChecked() else 0.0,
            frit_or_column_clog=0.6 if self.chk_clog.isChecked() else 0.0,
            pre_column_leak_frac=0.30 if self.chk_leak.isChecked() else 0.0,
            post_injector_leak_frac=0.45 if self.chk_post_leak.isChecked() else 0.0,
            insufficient_equilibration=0.85 if self.chk_eq.isChecked() else 0.0,
            immiscible_or_aged_lamp=0.80 if self.chk_aged_lamp.isChecked() else 0.0,
            late_eluting_carryover=self.chk_ghost.isChecked(),
            needle_blocked=self.chk_needle.isChecked(),
        )

    def _build_current_method(self) -> MethodFile:
        col = COLUMN_PRESETS[self.col_combo.currentText()]
        if self.chk_aged.isChecked():
            col = replace(col, age_column_volumes=1500.0, health=0.72)

        is_grad = self.mode_combo.currentText().startswith("Gradyan")
        self.b_end_spin.setEnabled(is_grad)
        flow = 4.0 if self.rack.purging else (self.flow_spin.value() if self.rack.pump_on else 0.0)
        stop_t = self.stop_spin.value()

        pump = PumpMethod(
            mode="low_pressure_gradient" if is_grad else "isocratic",
            flow_ml_min=flow,
            b_conc=self.b_start_spin.value(),
            p_max_mpa=self.pmax_spin.value(),
            p_min_mpa=0.5 if flow > 0 else 0.0,
            system_protect=self.rack.system_protect,
            volatile_buffer=self.rack.volatile_buffer,
        )

        time_prog: list[GradientStep] = []
        if is_grad:
            t_end = max(1.0, stop_t - 3.0)
            time_prog = [
                GradientStep(0.10, "Pumps", "B.CONC", self.b_start_spin.value()),
                GradientStep(t_end, "Pumps", "B.CONC", self.b_end_spin.value()),
                GradientStep(stop_t, "Pumps", "B.CONC", self.b_start_spin.value()),
            ]

        det_type = self.rack.detector_type
        is_ms = det_type in ("uwu-MS1", "uwu-MS3")
        self.wl_spin.setEnabled(det_type in ("uwu-UV", "uwu-PDA"))
        self.ms_mode_combo.setEnabled(is_ms)

        ms_mode = self.ms_mode_combo.currentText()
        if det_type == "uwu-MS1" and ms_mode == "MRM":
            ms_mode = "SCAN"
        analytes = SAMPLE_MIXES[self.mix_combo.currentText()]
        sim_mzs = [round(a.ms_adduct_pos or (a.monoisotopic_mass + 1.0073), 4) for a in analytes[:3]]
        mrm_trs = [
            MRMTransition(
                precursor_mz=a.ms_adduct_pos or (a.monoisotopic_mass + 1.0073),
                product_mz=a.ms_mrm_product_mz or max(50.0, a.monoisotopic_mass - 42.0),
                collision_energy_ev=22.0,
                name=a.name,
            )
            for a in analytes
        ]

        det = DetectorMethod(
            detector_type=det_type,
            polarity=1 if self.polarity_combo.currentText() == "+" else -1,
            wavelength_ch1_nm=self.wl_spin.value(),
            ms_mode=ms_mode,
            ms_sim_mz=sim_mzs,
            ms_mrm_transitions=mrm_trs,
        )

        return MethodFile(
            name="Phase1B_Live",
            stop_time_min=stop_t,
            pump=pump,
            oven=OvenMethod(enabled=True, temp_c=self.temp_spin.value(), max_temp_c=85.0),
            detectors=[det],
            time_program=time_prog,
            column=col,
        )

    def recompute_physics(self) -> None:
        method = self._build_current_method()
        analytes = SAMPLE_MIXES[self.mix_combo.currentText()]
        faults = self._build_fault_config()

        validation_msg: str | None = None
        try:
            method.validate()
        except ValueError as exc:
            validation_msg = str(exc)

        h_init = compute_backpressure_mpa(
            flow_ml_min=method.pump.flow_ml_min,
            column=method.column,
            temp_c=method.oven.temp_c,
            phi_b=method.pump.b_conc,
            organic=self.rack.organic_solvent,
            extra_resistance=45.0 * faults.frit_or_column_clog,
            purge_valve_open=faults.purge_valve_open,
            pre_column_leak_frac=faults.pre_column_leak_frac,
            air_bubble_severity=faults.pump_air_bubble,
        )
        status_code, adj_flow, prot_msg = evaluate_pressure_protection(
            pressure_mpa=h_init.pressure_mpa,
            flow_ml_min=method.pump.flow_ml_min,
            p_max_mpa=method.pump.p_max_mpa,
            p_min_mpa=method.pump.p_min_mpa,
            system_protect=method.pump.system_protect,
            purging=self.rack.purging,
            purge_valve_open=faults.purge_valve_open,
        )
        if status_code in ("PROTECT_HALVED", "ERROR"):
            method.pump.flow_ml_min = adj_flow

        result = simulate_elution_profiles(
            method=method,
            analytes=analytes,
            inj_volume_ul=self.inj_spin.value(),
            organic=self.rack.organic_solvent,
            mobile_phase_ph=self.ph_spin.value(),
            faults=faults,
        )
        self.last_result = result

        det_outputs = DetectorBus.run_detectors(method, analytes, result, faults=faults, seed=42)
        det_out = det_outputs[0]
        self.last_detector_output = det_out

        # Dedektör kromatogramını çiz
        self.elution_plot.clear()
        self.elution_plot.setTitle(f"Dedektör Kromatogramı — {det_out.detector_type}")
        self.elution_plot.setLabel("left", "Sinyal", units=det_out.y_unit)
        for idx, ch_name in enumerate(det_out.channel_labels):
            color = _SIGNAL_COLORS[idx % len(_SIGNAL_COLORS)]
            self.elution_plot.plot(
                det_out.time_min,
                det_out.signals[ch_name],
                pen=pg.mkPen(color=color, width=2),
                name=ch_name,
            )

        # Basınç grafiğini güncelle
        self.pressure_plot.clear()
        self.pressure_plot.plot(
            result.time_min,
            result.pressure_mpa_trace,
            pen=pg.mkPen(color=(15, 118, 110), width=2),
            name="Basınç (MPa)",
        )
        self.pressure_plot.addItem(
            pg.InfiniteLine(
                pos=method.pump.p_max_mpa,
                angle=0,
                pen=pg.mkPen(color=(220, 38, 38), width=1.5, style=QtCore.Qt.PenStyle.DashLine),
            )
        )

        # Canlı Spektrum (PDA veya MS SCAN)
        self.spectrum_plot.clear()
        if det_out.spectrum_matrix is not None and det_out.spectrum_axis is not None:
            eluted_peaks = [p for p in result.peaks if p.eluted and np.isfinite(p.t_r_min)]
            if eluted_peaks:
                best_pk = max(eluted_peaks, key=lambda p: p.peak_conc_mg_l)
                spec = extract_spectrum_at_time(det_out, best_pk.t_r_min)
                if spec is not None:
                    ax, vals = spec
                    self.spectrum_plot.setTitle(
                        f"Spektrum @ t_R={best_pk.t_r_min:.2f} dk ({best_pk.analyte})"
                    )
                    self.spectrum_plot.setLabel("bottom", det_out.spectrum_axis_unit)
                    self.spectrum_plot.setLabel("left", f"Şiddet ({det_out.y_unit})")
                    self.spectrum_plot.plot(ax, vals, pen=pg.mkPen(color=(124, 58, 237), width=2))
        else:
            self.spectrum_plot.setTitle("Spektrum yalnız uwu-PDA (PDA) ve LCMS SCAN modunda aktiftir")

        # Pik tablosunu güncelle
        self.peak_table.setRowCount(len(result.peaks))
        for row_idx, pk in enumerate(result.peaks):
            vals = [
                pk.analyte,
                f"{pk.t_r_min:.3f}" if np.isfinite(pk.t_r_min) else "Elüe olmadı",
                f"{pk.k_eff:.2f}" if np.isfinite(pk.k_eff) else "-",
                f"{pk.plates_n:.0f}",
                f"{pk.sigma_min:.4f}",
                f"{pk.tau_min:+.4f}",
                f"{pk.peak_conc_mg_l:.3f}",
            ]
            for col_idx, txt in enumerate(vals):
                self.peak_table.setItem(row_idx, col_idx, QtWidgets.QTableWidgetItem(txt))

        warn_list = ([validation_msg] if validation_msg else []) + ([prot_msg] if prot_msg else []) + det_out.warnings
        if h_init.warning and not warn_list:
            warn_list.append(h_init.warning)
        fault_tags = active_fault_summary(faults)
        final_msg = " | ".join(warn_list) if warn_list else (", ".join(fault_tags) if fault_tags else None)
        self.last_status = (status_code, method.pump.flow_ml_min, final_msg)

        visc_0 = float(result.viscosity_mpa_s_trace[0]) if len(result.viscosity_mpa_s_trace) else 0.0
        t0_txt = f"{result.dead_time_min:.2f} dk" if np.isfinite(result.dead_time_min) else "∞"
        self.summary_label.setText(
            f"t₀: {t0_txt}  |  η(t=0): {visc_0:.3f} mPa·s  |  "
            f"ΔP_ort: {result.avg_pressure_mpa:.2f} MPa  |  ΔP_maks: {result.max_pressure_mpa:.2f} MPa  |  "
            f"Durum: {final_msg or 'OK'}"
        )

        self.rack.update_readouts(
            method=method,
            pressure_mpa=result.avg_pressure_mpa,
            eff_flow=method.pump.flow_ml_min,
            inj_vol_ul=self.inj_spin.value(),
            status_code="ERROR" if validation_msg else status_code,
            message=final_msg,
        )
