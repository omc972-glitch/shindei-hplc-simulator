"""Otantik Shindei labgotory / LCliving Masaüstü Arayüzü (Real Time + Postrun + anane)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __app_name__, __version__
from ..core.chemistry_db import COLUMN_PRESETS, SAMPLE_MIXES, resolve_vial_analytes
from ..core.instrument_state import PampamInstrument
from ..core.method_presets import METHOD_PRESETS, make_low_flow_da_method
from ..core.models import (
    BatchFile,
    BatchRow,
    DetectorMethod,
    GradientStep,
    IntegrationParams,
    ManualIntegrationEvent,
    MethodFile,
    MRMTransition,
    OvenMethod,
    PumpMethod,
    VialSample,
)
from ..core.project_store import (
    ElectronicSignature,
    load_lab_project,
    save_lab_project,
    sign_content,
    verify_signature,
)
from ..physics.chromatography import ElutionResult, simulate_elution_profiles
from ..physics.detectors_sim import DetectorBus, DetectorOutput, extract_spectrum_at_time
from ..physics.faults import FaultConfig, active_fault_summary
from ..physics.hydraulics import compute_backpressure_mpa, evaluate_pressure_protection
from ..processing.calibration import (
    CalibrationCurve,
    QuantifiedPeak,
    ReplicateStats,
    compute_repeatability_rsd,
    fit_calibration_curves,
    quantify_run,
)
from ..processing.importers import import_chromatogram_csv, import_mzml_tic
from ..processing.integrator import IntegrationEngine, IntegrationResult
from ..processing.reporting import build_analysis_report_html
from .calibration_panel import CalibrationReportPanel
from .column_manager_dialog import ColumnLibraryDialog
from .labgotory_theme import LABGOTORY_STYLESHEET, DataMonitorBar
from .method_dev_dialog import MethodDevDialog
from .pda_panel import PDAContourPanel
from .training_dialog import TroubleshootingDialog
from .vial_rack_editor import VialRackPanel
from .virtual_instrument import VirtualInstrumentWidget


@dataclass
class AcquiredRun:
    """Tamamlanan bir `.lcd` analiz kaydı."""

    data_file: str
    sample_name: str
    sample_id: str
    vial_num: int
    inj_vol_ul: float
    method: MethodFile
    elution: ElutionResult
    detector_output: DetectorOutput
    faults: FaultConfig
    acquired_utc: str
    sample_type: str = "Unknown"
    level_num: int = 0
    dilution_factor: float = 1.0
    vial: VialSample | None = None
    analyte_concs: dict[str, float] | None = None
    integration_cache: IntegrationResult | None = None


def _compact_combo(items: list[str], min_chars: int = 12) -> QtWidgets.QComboBox:
    cb = QtWidgets.QComboBox()
    cb.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    cb.setMinimumContentsLength(min_chars)
    cb.addItems(items)
    return cb


def _wrap_scroll(widget: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    sa = QtWidgets.QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    sa.setWidget(widget)
    return sa


def _sanitize_filename(raw: str, fallback: str = "DefaultMethod") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", (raw or "").strip())
    cleaned = cleaned.replace("..", "_").strip(" .")
    return cleaned or fallback


def _cell_text(table: QtWidgets.QTableWidget, row: int, col: int, default: str = "") -> str:
    item = table.item(row, col)
    return item.text().strip() if item is not None else default


class _DetachedInstrumentWindow(QtWidgets.QWidget):
    """QDockWidget::startDrag Wayland çökmesini önleyen güvenli ayrılmış cihaz penceresi."""

    reDockRequested = QtCore.Signal()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.reDockRequested.emit()
        event.accept()


class LabgotoryWindow(QtWidgets.QMainWindow):
    """Shindei labgotory / LCliving tarzı Real Time + Postrun + anane ana penceresi."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"labgotory LCliving — {__app_name__} v{__version__}")
        self.setStyleSheet(LABGOTORY_STYLESHEET)

        screen = QtGui.QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1240, max(920, avail.width() - 48))
            h = min(700, max(560, avail.height() - 60))
        else:
            w, h = 1180, 680
        self.resize(w, h)

        self.download_pending = False
        self.is_acquiring = False
        self.is_paused = False
        self.stream_idx = 0
        self.active_batch_queue: list[int] = []
        self.active_batch_row_idx: int | None = None

        self.acquired_runs: list[AcquiredRun] = []
        self.current_run: AcquiredRun | None = None
        self.manual_events: list[ManualIntegrationEvent] = []
        self.last_integration: IntegrationResult | None = None
        self.last_compare_integration: IntegrationResult | None = None
        self.last_curves: dict[str, CalibrationCurve] = {}
        self.last_quantified: list[QuantifiedPeak] = []
        self.last_repeatability: list[ReplicateStats] = []
        self._suppress_pending = False
        self._toggling_float = False
        self._hw_float_win: _DetachedInstrumentWindow | None = None
        self.current_operator: str = "Admin"
        self.current_role: str = "Admin"
        self.project_signatures: list[ElectronicSignature] = []
        self.blank_subtraction_enabled: bool = False
        self._override_faults: FaultConfig | None = None
        self.instrument = PampamInstrument()

        self.stream_timer = QtCore.QTimer(self)
        self.stream_timer.setInterval(40)
        self.stream_timer.timeout.connect(self._on_stream_tick)

        self._build_menus_and_toolbar()
        self._build_central_workspace()
        self._build_docks()

        # Başlangıçta hazır bir metot indir ve bir başlangıç koşusu üret ki Postrun hemen dolu olsun
        self.rack.sync_vials(self.vial_panel.vials)
        self._sync_batch_default_rows()
        self._download_method(log_it=False)
        self._execute_instant_acquisition("Standart-1-01.lcd", "QC Paraben (Koruyucu-MT)", "Std-L3", 4, 10.0)
        self._log("labgotory LCliving oturumu hazır (User: Admin). Başlangıç verisi yüklendi.")

    # ------------------------------------------------------------------ UI Kurulumu
    def _build_menus_and_toolbar(self) -> None:
        mb = self.menuBar()
        m_file = mb.addMenu("&File")
        m_file.addAction("Save Method (.lcm.json)...", self._save_method_dialog)
        m_file.addAction("Load Method (.lcm.json)...", self._load_method_dialog)
        m_file.addSeparator()
        m_file.addAction("Save Batch (.lcb.json)...", self._save_batch_dialog)
        m_file.addAction("Load Batch (.lcb.json)...", self._load_batch_dialog)
        m_file.addSeparator()
        m_file.addAction("Save Project (.labproj.json)...", self._save_project_dialog)
        m_file.addAction("Load Project (.labproj.json)...", self._load_project_dialog)
        m_file.addAction("Import Chromatogram (CSV / mzML)...", self._import_chromatogram_dialog)
        m_file.addSeparator()
        m_file.addAction("Operator / Role Login...", self._operator_login_dialog)
        m_file.addSeparator()
        m_file.addAction("Exit", self.close)

        m_inst = mb.addMenu("&Instrument")
        m_inst.addAction("Download Parameters", lambda: self._download_method(log_it=True))
        m_inst.addAction("Toggle Pump", lambda: self.rack.btn_pump.click())
        m_inst.addAction("Toggle Purge", lambda: self.rack.btn_purge.click())

        m_acq = mb.addMenu("&Acquisition")
        m_acq.addAction("Single Start", self.start_single_run)
        m_acq.addAction("Batch Start", self.start_batch_run)
        m_acq.addAction("Pause / Restart", self.toggle_pause_run)
        m_acq.addAction("Stop", self.stop_run)

        m_post = mb.addMenu("&Postrun")
        m_post.addAction("Switch to LC Postrun Analysis", lambda: self.set_workspace_mode("postrun"))
        m_post.addAction("Analyse (Integrate)", self.run_postrun_analysis)

        m_tools = mb.addMenu("&Tools")
        m_tools.addAction("Troubleshooting Laboratuvarı (8 Senaryo)...", self._open_troubleshooting_dialog)
        m_tools.addAction("AQbD Metot Geliştirme (%B × °C)...", self._open_method_dev_dialog)

        self.m_view = mb.addMenu("&View")

        tb = self.addToolBar("MainToolbar")
        tb.setMovable(False)

        self.btn_mode_rt = QtWidgets.QToolButton()
        self.btn_mode_rt.setText("LC Real Time Analysis")
        self.btn_mode_rt.setCheckable(True)
        self.btn_mode_rt.setChecked(True)
        self.btn_mode_rt.clicked.connect(lambda: self.set_workspace_mode("realtime"))

        self.btn_mode_pr = QtWidgets.QToolButton()
        self.btn_mode_pr.setText("LC Postrun Analysis")
        self.btn_mode_pr.setCheckable(True)
        self.btn_mode_pr.clicked.connect(lambda: self.set_workspace_mode("postrun"))

        tb.addWidget(self.btn_mode_rt)
        tb.addWidget(self.btn_mode_pr)
        tb.addSeparator()

        self.btn_download = QtWidgets.QToolButton()
        self.btn_download.setText("Download")
        self.btn_download.clicked.connect(lambda: self._download_method(log_it=True))

        self.btn_single_start = QtWidgets.QToolButton()
        self.btn_single_start.setText("▶ Single Start")
        self.btn_single_start.clicked.connect(self.start_single_run)

        self.btn_batch_start = QtWidgets.QToolButton()
        self.btn_batch_start.setText("▶▶ Batch Start")
        self.btn_batch_start.clicked.connect(self.start_batch_run)

        self.btn_pause = QtWidgets.QToolButton()
        self.btn_pause.setText("⏸ Pause/Restart")
        self.btn_pause.clicked.connect(self.toggle_pause_run)

        self.btn_stop = QtWidgets.QToolButton()
        self.btn_stop.setText("■ Stop")
        self.btn_stop.clicked.connect(self.stop_run)

        tb.addWidget(self.btn_download)
        tb.addWidget(self.btn_single_start)
        tb.addWidget(self.btn_batch_start)
        tb.addWidget(self.btn_pause)
        tb.addWidget(self.btn_stop)
        tb.addSeparator()

        tb.addWidget(QtWidgets.QLabel(" Hız: "))
        self.speed_combo = _compact_combo(["Anlık", "60×", "10×", "1×"], min_chars=5)
        self.speed_combo.setCurrentText("Anlık")
        tb.addWidget(self.speed_combo)
        tb.addSeparator()

        self.btn_toggle_hw = QtWidgets.QToolButton()
        self.btn_toggle_hw.setText("pampam Cihazım")
        self.btn_toggle_hw.setCheckable(True)
        self.btn_toggle_hw.setChecked(True)
        tb.addWidget(self.btn_toggle_hw)

        self.btn_float_hw = QtWidgets.QToolButton()
        self.btn_float_hw.setText("Cihazı Ayır / Pencere")
        self.btn_float_hw.setCheckable(True)
        tb.addWidget(self.btn_float_hw)

    def _build_central_workspace(self) -> None:
        central = QtWidgets.QWidget(self)
        outer = QtWidgets.QHBoxLayout(central)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(0)

        self.main_splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, central)

        left_host = QtWidgets.QWidget(self.main_splitter)
        root = QtWidgets.QHBoxLayout(left_host)
        root.setContentsMargins(0, 0, 2, 0)
        root.setSpacing(4)

        # --- Sol Dikey Assistant Bar ---
        assistant = QtWidgets.QFrame()
        assistant.setFixedWidth(152)
        assistant.setStyleSheet(
            "QFrame { background: #dce3ed; border: 1px solid #9aa5b4; border-radius: 3px; }"
            "QPushButton { text-align: left; padding: 6px 8px; background: #f8fafc; }"
        )
        a_lay = QtWidgets.QVBoxLayout(assistant)
        a_lay.setContentsMargins(6, 6, 6, 6)
        a_lay.setSpacing(5)
        a_hdr = QtWidgets.QLabel("Assistant Bar")
        a_hdr.setStyleSheet(
            "background: #1c4e80; color: #ffffff; font-weight: 700; padding: 4px 6px; border: none;"
        )
        a_lay.addWidget(a_hdr)

        self.assistant_stack = QtWidgets.QStackedWidget()
        # Real Time assistant buttons
        rt_asst = QtWidgets.QWidget()
        rt_al = QtWidgets.QVBoxLayout(rt_asst)
        rt_al.setContentsMargins(0, 4, 0, 0)
        rt_al.setSpacing(4)
        for text, slot in (
            ("Top / Acquisition", lambda: self.rt_lower_tabs.setCurrentIndex(0)),
            ("Instrument Params", lambda: self.rt_lower_tabs.setCurrentIndex(0)),
            ("Download Method", lambda: self._download_method(log_it=True)),
            ("Single Start", self.start_single_run),
            ("Batch Processing", lambda: self.rt_lower_tabs.setCurrentIndex(1)),
            ("Stop Run", self.stop_run),
            ("Data Analysis →", lambda: self.set_workspace_mode("postrun")),
        ):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            rt_al.addWidget(b)
        rt_al.addStretch(1)
        self.assistant_stack.addWidget(rt_asst)

        # Postrun assistant buttons
        pr_asst = QtWidgets.QWidget()
        pr_al = QtWidgets.QVBoxLayout(pr_asst)
        pr_al.setContentsMargins(0, 4, 0, 0)
        pr_al.setSpacing(4)
        for text, slot in (
            ("← Real Time'a Dön", lambda: self.set_workspace_mode("realtime")),
            ("anane Modu", lambda: self._set_postrun_mode("anane")),
            ("uwu-Classic Modu", lambda: self._set_postrun_mode("uwu-Classic")),
            ("Algoritma Karşılaştır", lambda: self._set_postrun_mode("Karşılaştır")),
            ("Analyse (Entegre Et)", self.run_postrun_analysis),
            ("Peak Table (SST)", lambda: self.pr_lower_tabs.setCurrentIndex(0)),
            ("PDA / MS Spektrum", lambda: self.pr_lower_tabs.setCurrentIndex(1)),
        ):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            pr_al.addWidget(b)
        pr_al.addStretch(1)
        self.assistant_stack.addWidget(pr_asst)

        a_lay.addWidget(self.assistant_stack)
        root.addWidget(assistant)

        # --- Sağ Ana Çalışma Alanı (Stacked: Real Time / Postrun) ---
        self.mode_stack = QtWidgets.QStackedWidget()
        self.mode_stack.addWidget(self._build_realtime_page())
        self.mode_stack.addWidget(self._build_postrun_page())
        root.addWidget(self.mode_stack, 1)

        self.main_splitter.addWidget(left_host)
        self.main_splitter.addWidget(self._build_instrument_panel())
        self.main_splitter.setStretchFactor(0, 3)
        self.main_splitter.setStretchFactor(1, 2)
        self.main_splitter.setSizes([780, 420])
        outer.addWidget(self.main_splitter)

        self.setCentralWidget(central)

    def _build_realtime_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(4)

        self.monitor_bar = DataMonitorBar(page)
        lay.addWidget(self.monitor_bar)

        # Üst Canlı Kromatogram / Basınç Sekmeleri
        self.rt_plot_tabs = QtWidgets.QTabWidget()
        self.rt_plot_tabs.setMinimumHeight(150)

        self.rt_chrom_plot = pg.PlotWidget(title="Data Acquisition — Canlı Kromatogram")
        self.rt_chrom_plot.setBackground("w")
        self.rt_chrom_plot.setLabel("bottom", "Time", units="min")
        self.rt_chrom_plot.setLabel("left", "Intensity", units="mAU")
        self.rt_chrom_plot.showGrid(x=True, y=True, alpha=0.25)
        self.rt_chrom_plot.addLegend(offset=(10, 10))
        self.rt_plot_tabs.addTab(self.rt_chrom_plot, "Chromatogram View")

        self.rt_press_plot = pg.PlotWidget(title="Pump Pressure Monitor ΔP(t)")
        self.rt_press_plot.setBackground("w")
        self.rt_press_plot.setLabel("bottom", "Time", units="min")
        self.rt_press_plot.setLabel("left", "Pressure", units="MPa")
        self.rt_press_plot.showGrid(x=True, y=True, alpha=0.25)
        self.rt_plot_tabs.addTab(self.rt_press_plot, "Pump Pressure Monitor")
        lay.addWidget(self.rt_plot_tabs, 3)

        # Alt Alan: Instrument Parameters View + Batch Table + Sample / Vial Rack
        self.vial_panel = VialRackPanel()
        self.vial_panel.qcBatchRequested.connect(self._load_qc_batch_rows)
        self.vial_panel.vialsChanged.connect(self._sync_vial_combo)
        self.vial_panel.mixLibraryChanged.connect(self._on_mix_library_changed)

        self.rt_lower_tabs = QtWidgets.QTabWidget()
        self.rt_lower_tabs.setMinimumHeight(180)
        self.rt_lower_tabs.addTab(_wrap_scroll(self._build_instrument_params_widget()), "Instrument Parameters")
        self.rt_lower_tabs.addTab(_wrap_scroll(self._build_batch_widget()), "Batch Table")
        self.rt_lower_tabs.addTab(_wrap_scroll(self.vial_panel), "Sample / Vial Rack")
        lay.addWidget(self.rt_lower_tabs, 3)

        return page

    def _build_instrument_params_widget(self) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        top_bar = QtWidgets.QHBoxLayout()
        top_bar.addWidget(QtWidgets.QLabel("Görünüm:"))
        self.param_view_combo = _compact_combo(["Advanced", "Normal"], min_chars=8)
        self.param_view_combo.currentTextChanged.connect(self._on_param_view_changed)
        top_bar.addWidget(self.param_view_combo)

        top_bar.addWidget(QtWidgets.QLabel("Hazır Metot:"))
        self.preset_combo = _compact_combo(list(METHOD_PRESETS.keys()), min_chars=12)
        self.preset_combo.currentTextChanged.connect(self._on_preset_selected)
        top_bar.addWidget(self.preset_combo)

        self.method_name_edit = QtWidgets.QLineEdit("Koruyucu-MT")
        self.method_name_edit.setMaximumWidth(140)
        self.method_name_edit.textChanged.connect(self._mark_download_pending)
        top_bar.addWidget(self.method_name_edit)

        self.btn_make_da = QtWidgets.QPushButton("-da Oluştur")
        self.btn_make_da.setToolTip("Düşük akışlı (0.1/0.2 mL/dk) bekleme metoduna dönüştürür.")
        self.btn_make_da.clicked.connect(self._create_da_method)
        top_bar.addWidget(self.btn_make_da)

        self.lbl_download_state = QtWidgets.QLabel("Cihaz ile senkron")
        self.lbl_download_state.setStyleSheet("color: #15803d; font-weight: 700;")
        self.lbl_download_state.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        top_bar.addWidget(self.lbl_download_state, 1)

        btn_dl_inner = QtWidgets.QPushButton("Download → Cihaz")
        btn_dl_inner.clicked.connect(lambda: self._download_method(log_it=True))
        top_bar.addWidget(btn_dl_inner)
        lay.addLayout(top_bar)

        self.param_tabs = QtWidgets.QTabWidget()

        # 1. Data Acquisition
        t_acq = QtWidgets.QWidget()
        f_acq = QtWidgets.QFormLayout(t_acq)
        self.stop_time_spin = QtWidgets.QDoubleSpinBox()
        self.stop_time_spin.setRange(2.0, 60.0)
        self.stop_time_spin.setValue(15.0)
        self.stop_time_spin.setSuffix(" min")
        self.stop_time_spin.valueChanged.connect(self._mark_download_pending)
        self.sampling_hz_spin = QtWidgets.QDoubleSpinBox()
        self.sampling_hz_spin.setRange(1.0, 50.0)
        self.sampling_hz_spin.setValue(2.0)
        self.sampling_hz_spin.setSuffix(" Hz")
        self.sampling_hz_spin.valueChanged.connect(self._mark_download_pending)
        self.acq_end_label = QtWidgets.QLabel("15.00 min")
        btn_apply_all = QtWidgets.QPushButton("Apply to All acquisition time")
        btn_apply_all.clicked.connect(self._apply_all_acq_time)
        f_acq.addRow("LC Stop Time:", self.stop_time_spin)
        f_acq.addRow("Sampling Frequency (Detector A):", self.sampling_hz_spin)
        f_acq.addRow("Detector A End Time:", self.acq_end_label)
        f_acq.addRow("", btn_apply_all)
        self.param_tabs.addTab(_wrap_scroll(t_acq), "Data Acquisition")

        # 2. LC Time Prog.
        t_prog = QtWidgets.QWidget()
        v_prog = QtWidgets.QVBoxLayout(t_prog)
        p_btns = QtWidgets.QHBoxLayout()
        btn_add_step = QtWidgets.QPushButton("Add Step")
        btn_add_step.clicked.connect(self._add_time_prog_row)
        btn_del_step = QtWidgets.QPushButton("Remove Step")
        btn_del_step.clicked.connect(self._remove_time_prog_row)
        p_btns.addWidget(btn_add_step)
        p_btns.addWidget(btn_del_step)
        p_btns.addWidget(QtWidgets.QLabel("Not: Shindei kuralı gereği 0.00 dk yerine >= 0.01 dk girilir."))
        p_btns.addStretch(1)
        v_prog.addLayout(p_btns)
        self.time_prog_table = QtWidgets.QTableWidget(3, 4)
        self.time_prog_table.setHorizontalHeaderLabels(["Time (min)", "Module", "Action", "Value"])
        self.time_prog_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        defaults = [("0.10", "Pumps", "B.CONC", "35.0"), ("9.00", "Pumps", "B.CONC", "85.0"), ("15.00", "Pumps", "B.CONC", "35.0")]
        for r, row_vals in enumerate(defaults):
            for c, val in enumerate(row_vals):
                self.time_prog_table.setItem(r, c, QtWidgets.QTableWidgetItem(val))
        self.time_prog_table.itemChanged.connect(lambda _: self._mark_download_pending())
        v_prog.addWidget(self.time_prog_table)
        self.param_tabs.addTab(_wrap_scroll(t_prog), "LC Time Prog.")

        # 3. Pump
        t_pump = QtWidgets.QWidget()
        f_pump = QtWidgets.QFormLayout(t_pump)
        self.pump_mode_combo = _compact_combo(["Isocratic flow", "Low pressure gradient"], min_chars=14)
        self.pump_mode_combo.currentTextChanged.connect(self._mark_download_pending)
        self.pump_flow_spin = QtWidgets.QDoubleSpinBox()
        self.pump_flow_spin.setRange(0.05, 10.0)
        self.pump_flow_spin.setSingleStep(0.1)
        self.pump_flow_spin.setValue(1.0)
        self.pump_flow_spin.setSuffix(" mL/min")
        self.pump_flow_spin.valueChanged.connect(self._mark_download_pending)
        self.pump_b_spin = QtWidgets.QDoubleSpinBox()
        self.pump_b_spin.setRange(0.0, 100.0)
        self.pump_b_spin.setValue(35.0)
        self.pump_b_spin.setSuffix(" %")
        self.pump_b_spin.valueChanged.connect(self._mark_download_pending)
        self.pump_pmax_spin = QtWidgets.QDoubleSpinBox()
        self.pump_pmax_spin.setRange(1.0, 130.0)
        self.pump_pmax_spin.setValue(40.0)
        self.pump_pmax_spin.setSuffix(" MPa")
        self.pump_pmax_spin.valueChanged.connect(self._mark_download_pending)
        self.pump_pmin_spin = QtWidgets.QDoubleSpinBox()
        self.pump_pmin_spin.setRange(0.0, 40.0)
        self.pump_pmin_spin.setValue(0.5)
        self.pump_pmin_spin.setSuffix(" MPa")
        self.pump_pmin_spin.valueChanged.connect(self._mark_download_pending)
        f_pump.addRow("Mode:", self.pump_mode_combo)
        f_pump.addRow("Pump A Flow:", self.pump_flow_spin)
        f_pump.addRow("Solvent B Conc.:", self.pump_b_spin)
        f_pump.addRow("Pressure Max (P.MAX):", self.pump_pmax_spin)
        f_pump.addRow("Pressure Min (P.MIN):", self.pump_pmin_spin)
        self.param_tabs.addTab(_wrap_scroll(t_pump), "Pump")

        # 4. Detector A
        t_det = QtWidgets.QWidget()
        f_det = QtWidgets.QFormLayout(t_det)
        self.det_type_combo = _compact_combo(
            ["uwu-UV", "uwu-PDA", "uwu-FL", "uwu-RI", "uwu-MS1", "uwu-MS3"], min_chars=12
        )
        self.det_type_combo.currentTextChanged.connect(self._on_det_type_changed)
        self.det_lamp_combo = _compact_combo(["D2", "W", "D2+W", "Xe", "OFF"], min_chars=6)
        self.det_lamp_combo.currentTextChanged.connect(self._on_lamp_combo_changed)
        self.det_wl1_spin = QtWidgets.QDoubleSpinBox()
        self.det_wl1_spin.setRange(190.0, 700.0)
        self.det_wl1_spin.setValue(254.0)
        self.det_wl1_spin.setSuffix(" nm")
        self.det_wl1_spin.valueChanged.connect(self._mark_download_pending)
        self.det_pol_combo = _compact_combo(["+", "-"], min_chars=4)
        self.det_pol_combo.currentTextChanged.connect(self._mark_download_pending)
        self.det_resp_spin = QtWidgets.QDoubleSpinBox()
        self.det_resp_spin.setRange(0.05, 10.0)
        self.det_resp_spin.setValue(1.0)
        self.det_resp_spin.setSuffix(" sec")
        self.det_resp_spin.valueChanged.connect(self._mark_download_pending)
        self.det_ms_mode_combo = _compact_combo(["SCAN", "SIM", "MRM"], min_chars=6)
        self.det_ms_mode_combo.currentTextChanged.connect(self._mark_download_pending)
        f_det.addRow("Model:", self.det_type_combo)
        f_det.addRow("Lamp:", self.det_lamp_combo)
        f_det.addRow("Wavelength Ch1 (UV/PDA):", self.det_wl1_spin)
        f_det.addRow("Polarity:", self.det_pol_combo)
        f_det.addRow("Response Time:", self.det_resp_spin)
        f_det.addRow("MS Mode (LCMS):", self.det_ms_mode_combo)
        self.param_tabs.addTab(_wrap_scroll(t_det), "Detector A")

        # 5. Column Oven
        t_oven = QtWidgets.QWidget()
        f_oven = QtWidgets.QFormLayout(t_oven)
        self.oven_enable_chk = QtWidgets.QCheckBox("Enable Oven (uwu-Ov1)")
        self.oven_enable_chk.setChecked(True)
        self.oven_enable_chk.toggled.connect(self._on_oven_chk_toggled)
        self.oven_temp_spin = QtWidgets.QDoubleSpinBox()
        self.oven_temp_spin.setRange(4.0, 90.0)
        self.oven_temp_spin.setValue(40.0)
        self.oven_temp_spin.setSuffix(" °C")
        self.oven_temp_spin.valueChanged.connect(self._mark_download_pending)
        self.col_preset_combo = _compact_combo(list(COLUMN_PRESETS.keys()), min_chars=14)
        self.col_preset_combo.currentTextChanged.connect(self._on_col_combo_changed)
        self.btn_col_library = QtWidgets.QPushButton("Repertuvar / Ekle...")
        self.btn_col_library.clicked.connect(self._open_column_library)
        col_row = QtWidgets.QHBoxLayout()
        col_row.addWidget(self.col_preset_combo, 1)
        col_row.addWidget(self.btn_col_library)

        self.ph_spin = QtWidgets.QDoubleSpinBox()
        self.ph_spin.setRange(1.5, 11.0)
        self.ph_spin.setSingleStep(0.5)
        self.ph_spin.setValue(7.0)
        self.ph_spin.valueChanged.connect(self._mark_download_pending)
        self.lbl_col_specs = QtWidgets.QLabel("")
        self.lbl_col_specs.setWordWrap(True)
        self.lbl_col_specs.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.lbl_col_specs.setStyleSheet("color: #334155; font-size: 10px;")

        f_oven.addRow("", self.oven_enable_chk)
        f_oven.addRow("Oven Temperature:", self.oven_temp_spin)
        f_oven.addRow("Column:", col_row)
        f_oven.addRow("Mobile Phase pH:", self.ph_spin)
        f_oven.addRow("Özellikler:", self.lbl_col_specs)
        self._refresh_col_specs_label()
        self.param_tabs.addTab(_wrap_scroll(t_oven), "Column Oven")

        # 6. Controller
        t_ctrl = QtWidgets.QWidget()
        f_ctrl = QtWidgets.QFormLayout(t_ctrl)
        self.gxp_chk = QtWidgets.QCheckBox("Enhanced GxP Support (Ready kilitleme + Audit)")
        self.gxp_chk.setChecked(True)
        f_ctrl.addRow("Model:", QtWidgets.QLabel("uwu-Ctl / uwu-CtlL (Optical Fiber + LAN 5001)"))
        f_ctrl.addRow("Compliance:", self.gxp_chk)
        self.param_tabs.addTab(_wrap_scroll(t_ctrl), "Controller")

        # 7. Autosampler
        t_as = QtWidgets.QWidget()
        f_as = QtWidgets.QFormLayout(t_as)
        self.rack_combo = _compact_combo(["Rack 1.5mL 70 vials", "Rack 1.5mL 105 vials"], min_chars=12)
        self.rack_combo.currentTextChanged.connect(self._mark_download_pending)
        self.cooler_spin = QtWidgets.QDoubleSpinBox()
        self.cooler_spin.setRange(4.0, 45.0)
        self.cooler_spin.setValue(15.0)
        self.cooler_spin.setSuffix(" °C")
        self.cooler_spin.valueChanged.connect(self._mark_download_pending)
        self.single_vial_combo = _compact_combo(
            [f"#{v.vial_num} - {v.name}" for v in self.vial_panel.vials], min_chars=14
        )
        self.single_vial_combo.setCurrentIndex(3)  # Vial #4 (100% Std) veya ilk numune
        self.sample_mix_combo = _compact_combo(list(SAMPLE_MIXES.keys()), min_chars=14)
        self.sample_mix_combo.currentTextChanged.connect(self._mark_download_pending)
        self.inj_vol_spin = QtWidgets.QDoubleSpinBox()
        self.inj_vol_spin.setRange(0.5, 200.0)
        self.inj_vol_spin.setValue(10.0)
        self.inj_vol_spin.setSuffix(" µL")
        self.inj_vol_spin.valueChanged.connect(self._mark_download_pending)
        f_as.addRow("Sample Rack:", self.rack_combo)
        f_as.addRow("Cooler Temperature:", self.cooler_spin)
        f_as.addRow("Single Start Vial:", self.single_vial_combo)
        f_as.addRow("Default Sample Mix:", self.sample_mix_combo)
        f_as.addRow("Injection Volume:", self.inj_vol_spin)
        self.param_tabs.addTab(_wrap_scroll(t_as), "Autosampler")

        # 8. Auto Purge
        t_ap = QtWidgets.QWidget()
        f_ap = QtWidgets.QFormLayout(t_ap)
        f_ap.addRow("Bilgi:", QtWidgets.QLabel("İpucu: Purge için Donanım Kulesi ön panel vanasını açıp PURGE basın."))
        btn_open_hw = QtWidgets.QPushButton("Donanım Kulesini Göster")
        btn_open_hw.clicked.connect(lambda: self.btn_toggle_hw.setChecked(True))
        f_ap.addRow("", btn_open_hw)
        self.param_tabs.addTab(_wrap_scroll(t_ap), "Auto Purge")

        lay.addWidget(self.param_tabs, 1)
        return box

    def _build_batch_widget(self) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        tb = QtWidgets.QHBoxLayout()
        for txt, slot in (
            ("Add Row", self._batch_add_row),
            ("Fill Series", self._batch_fill_series),
            ("Fill Down", self._batch_fill_down),
            ("Add -da (-1) Row", self._batch_add_da_row),
            ("▶ Batch Start", self.start_batch_run),
        ):
            b = QtWidgets.QPushButton(txt)
            b.clicked.connect(slot)
            tb.addWidget(b)
        tb.addStretch(1)
        lay.addLayout(tb)

        self.batch_table = QtWidgets.QTableWidget(0, 8)
        self.batch_table.setHorizontalHeaderLabels(
            ["Vial#", "Tray", "Sample Name", "Sample ID", "Sample Type", "Method File", "Data File", "Inj. Vol (µL)"]
        )
        self.batch_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.batch_table)
        return box

    def _build_postrun_page(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        h_split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, page)

        # Sol: Data Explorer (Çoklu Overlay + Blank Çıkarımı destekli)
        left = QtWidgets.QWidget()
        l_lay = QtWidgets.QVBoxLayout(left)
        l_lay.setContentsMargins(2, 2, 2, 2)
        l_lay.addWidget(QtWidgets.QLabel("<b>Data Explorer (.lcd)</b>"))
        self.data_list = QtWidgets.QListWidget()
        self.data_list.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        self.data_list.currentRowChanged.connect(self._on_selected_run_changed)
        self.data_list.itemSelectionChanged.connect(self._on_data_list_selection_changed)
        l_lay.addWidget(self.data_list)
        de_btns = QtWidgets.QHBoxLayout()
        self.btn_blank_sub = QtWidgets.QPushButton("Blank Çıkar")
        self.btn_blank_sub.setCheckable(True)
        self.btn_blank_sub.toggled.connect(self._toggle_blank_subtraction)
        self.btn_clear_overlay = QtWidgets.QPushButton("Tekli Seç")
        self.btn_clear_overlay.clicked.connect(self._clear_postrun_overlay)
        de_btns.addWidget(self.btn_blank_sub)
        de_btns.addWidget(self.btn_clear_overlay)
        l_lay.addLayout(de_btns)
        h_split.addWidget(left)

        # Sağ: Grafik + Entegrasyon + SST Tablosu
        right = QtWidgets.QWidget()
        r_lay = QtWidgets.QVBoxLayout(right)
        r_lay.setContentsMargins(2, 2, 2, 2)
        r_lay.setSpacing(4)

        self.pr_chrom_plot = pg.PlotWidget(title="Postrun Chromatogram View")
        self.pr_chrom_plot.setBackground("w")
        self.pr_chrom_plot.setLabel("bottom", "Time", units="min")
        self.pr_chrom_plot.setLabel("left", "Intensity", units="mAU")
        self.pr_chrom_plot.showGrid(x=True, y=True, alpha=0.25)
        self.pr_chrom_plot.addLegend(offset=(10, 10))
        self.pr_chrom_plot.setMinimumHeight(165)
        r_lay.addWidget(self.pr_chrom_plot, 3)

        # Entegrasyon & Manuel Müdahale Kontrolleri
        int_panel = QtWidgets.QWidget()
        ig = QtWidgets.QGridLayout(int_panel)
        ig.setContentsMargins(4, 4, 4, 4)
        ig.setSpacing(4)

        self.pr_algo_combo = _compact_combo(["anane", "uwu-Classic", "Karşılaştır"], min_chars=12)
        self.pr_algo_combo.currentTextChanged.connect(self.run_postrun_analysis)

        self.pr_nr_spin = QtWidgets.QDoubleSpinBox()
        self.pr_nr_spin.setRange(0.5, 50.0)
        self.pr_nr_spin.setValue(5.0)
        self.pr_nr_spin.setPrefix("NR=")
        self.pr_nr_spin.valueChanged.connect(self.run_postrun_analysis)

        self.pr_minw_spin = QtWidgets.QDoubleSpinBox()
        self.pr_minw_spin.setRange(0.5, 60.0)
        self.pr_minw_spin.setValue(1.5)
        self.pr_minw_spin.setSuffix(" s")
        self.pr_minw_spin.valueChanged.connect(self.run_postrun_analysis)

        self.pr_btype_combo = _compact_combo(["standard_auto", "vertical_division", "base_to_base"], min_chars=12)
        self.pr_btype_combo.currentTextChanged.connect(self.run_postrun_analysis)

        self.pr_bmethod_combo = _compact_combo(["airpls", "snip", "asls", "linear"], min_chars=8)
        self.pr_bmethod_combo.currentTextChanged.connect(self.run_postrun_analysis)

        self.pr_shoulder_chk = QtWidgets.QCheckBox("Detect Shoulder")
        self.pr_shoulder_chk.setChecked(True)
        self.pr_shoulder_chk.toggled.connect(self.run_postrun_analysis)

        self.pr_neg_chk = QtWidgets.QCheckBox("Negatif Pik")
        self.pr_neg_chk.toggled.connect(self.run_postrun_analysis)

        self.pr_thresh_band_chk = QtWidgets.QCheckBox("Eşik Bandı")
        self.pr_thresh_band_chk.toggled.connect(self.run_postrun_analysis)

        self.pr_slope_spin = QtWidgets.QDoubleSpinBox()
        self.pr_slope_spin.setRange(1.0, 5000.0)
        self.pr_slope_spin.setValue(50.0)
        self.pr_slope_spin.setPrefix("Slope=")
        self.pr_slope_spin.valueChanged.connect(self.run_postrun_analysis)

        self.btn_analyse = QtWidgets.QPushButton("Analyse")
        self.btn_analyse.setStyleSheet("background: #1c4e80; color: #ffffff; font-weight: 700;")
        self.btn_analyse.clicked.connect(self.run_postrun_analysis)

        # Manuel Entegrasyon (21 CFR Part 11 izlenebilirlik simülasyonu)
        self.man_cutoff_spin = QtWidgets.QDoubleSpinBox()
        self.man_cutoff_spin.setRange(0.0, 60.0)
        self.man_cutoff_spin.setValue(2.5)
        self.man_cutoff_spin.setSuffix(" dk")
        self.btn_man_on_time = QtWidgets.QPushButton("Integration On + Time")
        self.btn_man_on_time.clicked.connect(self._manual_integration_on_time)
        self.btn_man_reject = QtWidgets.QPushButton("Reject Selected Peak")
        self.btn_man_reject.clicked.connect(self._manual_reject_selected_peak)
        self.btn_man_reset = QtWidgets.QPushButton("Reset Manual")
        self.btn_man_reset.clicked.connect(self._manual_reset)

        self.lbl_audit_badge = QtWidgets.QLabel("21 CFR Part 11: Parametrik (Clean)")
        self.lbl_audit_badge.setStyleSheet("color: #15803d; font-weight: 700;")
        self.lbl_audit_badge.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)

        ig.addWidget(QtWidgets.QLabel("Algoritma:"), 0, 0)
        ig.addWidget(self.pr_algo_combo, 0, 1)
        ig.addWidget(self.pr_nr_spin, 0, 2)
        ig.addWidget(self.pr_minw_spin, 0, 3)
        ig.addWidget(self.pr_btype_combo, 0, 4)
        ig.addWidget(self.pr_bmethod_combo, 0, 5)
        ig.addWidget(self.btn_analyse, 0, 6)

        ig.addWidget(self.pr_shoulder_chk, 1, 0)
        ig.addWidget(self.pr_neg_chk, 1, 1)
        ig.addWidget(self.pr_thresh_band_chk, 1, 2)
        ig.addWidget(self.pr_slope_spin, 1, 3)
        ig.addWidget(self.lbl_audit_badge, 1, 4, 1, 3)

        ig.addWidget(QtWidgets.QLabel("Manuel:"), 2, 0)
        ig.addWidget(self.man_cutoff_spin, 2, 1)
        ig.addWidget(self.btn_man_on_time, 2, 2, 1, 2)
        ig.addWidget(self.btn_man_reject, 2, 4, 1, 2)
        ig.addWidget(self.btn_man_reset, 2, 6)

        self.pr_compare_lbl = QtWidgets.QLabel("")
        self.pr_compare_lbl.setWordWrap(True)
        self.pr_compare_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Minimum)
        self.pr_compare_lbl.setStyleSheet("background: #e2e8f0; padding: 3px 6px; font-weight: 600;")
        ig.addWidget(self.pr_compare_lbl, 3, 0, 1, 7)

        r_lay.addWidget(_wrap_scroll(int_panel), 1)

        # Alt Sekmeler: View Peak Table (Ph. Eur. 11.0 SST) & Spektrum
        self.pr_lower_tabs = QtWidgets.QTabWidget()
        self.pr_lower_tabs.setMinimumHeight(120)

        self.pr_peak_table = QtWidgets.QTableWidget(0, 11)
        self.pr_peak_table.setHorizontalHeaderLabels(
            ["#", "Analit", "t_R (dk)", "Alan", "Alan %", "Yükseklik", "Tip", "N (EP)", "R_s (EP)", "A_s (0.8-1.8)", "S/N (EP)"]
        )
        self.pr_peak_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.pr_peak_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.pr_peak_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.pr_lower_tabs.addTab(self.pr_peak_table, "View Peak Table (Ph. Eur. 11.0 SST)")

        self.pr_spec_plot = pg.PlotWidget(title="PDA / MS Spektrum")
        self.pr_spec_plot.setBackground("w")
        self.pr_spec_plot.showGrid(x=True, y=True, alpha=0.25)
        self.pr_lower_tabs.addTab(self.pr_spec_plot, "PDA / MS Spektrum")

        self.cal_panel = CalibrationReportPanel()
        self.cal_panel.forceZeroChanged.connect(self.run_postrun_analysis)
        self.cal_panel.calSettingsChanged.connect(self.run_postrun_analysis)
        self.cal_panel.signRequested.connect(self._sign_current_analysis)
        self.pr_lower_tabs.addTab(_wrap_scroll(self.cal_panel), "Kalibrasyon, Assay, %RSD & Rapor")

        self.pda_panel = PDAContourPanel()
        self.pr_lower_tabs.addTab(_wrap_scroll(self.pda_panel), "PDA 2D & anane45")
        r_lay.addWidget(self.pr_lower_tabs, 2)

        h_split.addWidget(right)
        h_split.setSizes([175, 860])

        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(h_split)
        return page

    def _build_instrument_panel(self) -> QtWidgets.QFrame:
        """QSplitter içinde Wayland-güvenli pampam uwu-S1 sanal cihaz panelini kurar."""
        self.hw_dock = QtWidgets.QFrame()
        self.hw_dock.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.hw_dock_lay = QtWidgets.QVBoxLayout(self.hw_dock)
        self.hw_dock_lay.setContentsMargins(2, 2, 2, 2)
        self.hw_dock_lay.setSpacing(3)

        hdr_bar = QtWidgets.QFrame()
        hdr_bar.setStyleSheet("background: #1e293b; border-radius: 3px;")
        hl = QtWidgets.QHBoxLayout(hdr_bar)
        hl.setContentsMargins(6, 3, 4, 3)
        hl.setSpacing(4)
        hl_lbl = QtWidgets.QLabel("pampam uwu-S1 — Sanal Cihaz & Arıza Lab")
        hl_lbl.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 11px;")
        hl_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        btn_pop = QtWidgets.QPushButton("Ayır")
        btn_pop.setToolTip("Cihazı bağımsız pencereye ayır")
        btn_pop.clicked.connect(self.btn_float_hw.click)
        btn_hide = QtWidgets.QPushButton("×")
        btn_hide.setToolTip("Cihaz panelini gizle")
        btn_hide.clicked.connect(lambda: self.btn_toggle_hw.setChecked(False))
        hl.addWidget(hl_lbl, 1)
        hl.addWidget(btn_pop)
        hl.addWidget(btn_hide)
        self.hw_dock_lay.addWidget(hdr_bar)

        hw_container = QtWidgets.QWidget()
        hw_lay = QtWidgets.QVBoxLayout(hw_container)
        hw_lay.setContentsMargins(4, 4, 4, 4)

        self.rack = VirtualInstrumentWidget(self.instrument)
        self.rack.parametersChanged.connect(self._on_rack_changed)
        self.rack.vialSelected.connect(self._on_rack_vial_selected)
        self.rack.columnChanged.connect(self._on_rack_column_changed)
        self.rack.columnLibraryRequested.connect(self._open_column_library)
        self.rack.lampToggled.connect(self._on_rack_lamp_toggled)
        self.rack.ovenToggled.connect(self._on_rack_oven_toggled)
        self.rack.autoZeroRequested.connect(self._on_rack_auto_zero)
        self.rack.pumpPurgeRequested.connect(self._on_rack_pump_purge)
        self.rack.injectRequested.connect(self.start_single_run)
        self.rack.logMessage.connect(self._log)
        hw_lay.addWidget(self.rack)

        fault_box = QtWidgets.QGroupBox("Fiziksel Arıza Enjeksiyonu (Troubleshooting)")
        fg = QtWidgets.QGridLayout(fault_box)
        self.chk_air = QtWidgets.QCheckBox("Hava Kabarcığı")
        self.chk_clog = QtWidgets.QCheckBox("Frit Tıkanması")
        self.chk_leak = QtWidgets.QCheckBox("Ön-Kolon Sızıntı")
        self.chk_post_leak = QtWidgets.QCheckBox("Enj. Sonrası Sızıntı")
        self.chk_eq = QtWidgets.QCheckBox("Yetersiz Dengeleme")
        self.chk_aged_lamp = QtWidgets.QCheckBox("Yaşlı Lamba/Spike")
        self.chk_ghost = QtWidgets.QCheckBox("Ghost Pik")
        self.chk_needle = QtWidgets.QCheckBox("Tıkalı İğne")
        self.chk_aged = QtWidgets.QCheckBox("Yaşlı Kolon (1500CV)")
        for idx, chk in enumerate(
            (
                self.chk_air,
                self.chk_clog,
                self.chk_leak,
                self.chk_post_leak,
                self.chk_eq,
                self.chk_aged_lamp,
                self.chk_ghost,
                self.chk_needle,
                self.chk_aged,
            )
        ):
            chk.toggled.connect(self._on_fault_toggled)
            fg.addWidget(chk, idx // 3, idx % 3)
        hw_lay.addWidget(fault_box)

        self.hw_scroll = _wrap_scroll(hw_container)
        self.hw_scroll.setMinimumWidth(330)
        self.hw_scroll.setMinimumHeight(200)
        self.hw_dock_lay.addWidget(self.hw_scroll, 1)
        return self.hw_dock

    def _build_docks(self) -> None:
        # Alt Dock: Message / LogFile (Qt 6.12 Wayland QDockWidget::startDrag segfault'unu önlemek için sürükleme kapalı)
        self.log_dock = QtWidgets.QDockWidget("Message / LogFile", self)
        self.log_dock.setFeatures(QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.log_dock.setAllowedAreas(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea)
        self.log_list = QtWidgets.QListWidget()
        self.log_list.setMaximumHeight(90)
        self.log_dock.setWidget(self.log_list)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)

        self.act_view_hw = QtGui.QAction("pampam Cihaz Paneli", self)
        self.act_view_hw.setCheckable(True)
        self.act_view_hw.setChecked(True)
        self.act_view_hw.toggled.connect(self.btn_toggle_hw.setChecked)
        self.m_view.addAction(self.act_view_hw)
        self.m_view.addAction(self.log_dock.toggleViewAction())

        self.btn_toggle_hw.toggled.connect(self._set_hw_visible)
        self.btn_float_hw.toggled.connect(self._set_hw_floating)

    def _set_hw_visible(self, visible: bool) -> None:
        if self._hw_float_win is not None:
            self._hw_float_win.setVisible(visible)
        else:
            self.hw_dock.setVisible(visible)
        self.act_view_hw.blockSignals(True)
        self.act_view_hw.setChecked(visible)
        self.act_view_hw.blockSignals(False)

    def _set_hw_floating(self, floating: bool) -> None:
        if self._toggling_float:
            return
        self._toggling_float = True
        try:
            if floating:
                if self._hw_float_win is None:
                    win = _DetachedInstrumentWindow()
                    win.setWindowFlags(QtCore.Qt.WindowType.Window)
                    win.setWindowTitle("pampam uwu-S1 — Sanal Cihaz")
                    win.resize(440, 680)
                    fl = QtWidgets.QVBoxLayout(win)
                    fl.setContentsMargins(4, 4, 4, 4)
                    self.hw_dock_lay.removeWidget(self.hw_scroll)
                    fl.addWidget(self.hw_scroll)
                    win.reDockRequested.connect(lambda: self._set_hw_floating(False))
                    self._hw_float_win = win
                self.hw_dock.setVisible(False)
                if self.btn_toggle_hw.isChecked():
                    self._hw_float_win.show()
            else:
                if self._hw_float_win is not None:
                    w = self._hw_float_win
                    self._hw_float_win = None
                    w.layout().removeWidget(self.hw_scroll)
                    self.hw_dock_lay.addWidget(self.hw_scroll, 1)
                    w.close()
                    w.deleteLater()
                self.hw_dock.setVisible(self.btn_toggle_hw.isChecked())
            self.btn_float_hw.blockSignals(True)
            self.btn_float_hw.setChecked(floating)
            self.btn_float_hw.blockSignals(False)
        finally:
            self._toggling_float = False

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        self.stream_timer.stop()
        self.rack.flow_canvas.anim_timer.stop()
        if self._hw_float_win is not None:
            w = self._hw_float_win
            self._hw_float_win = None
            w.layout().removeWidget(self.hw_scroll)
            self.hw_dock_lay.addWidget(self.hw_scroll, 1)
            w.close()
            w.deleteLater()
        super().closeEvent(event)

    # ------------------------------------------------------------------ Yardımcılar & Metot İnşası
    def _log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_list.addItem(f"[{ts}] {msg}")
        self.log_list.scrollToBottom()

    def set_workspace_mode(self, mode: str) -> None:
        is_rt = mode == "realtime"
        self.mode_stack.setCurrentIndex(0 if is_rt else 1)
        self.assistant_stack.setCurrentIndex(0 if is_rt else 1)
        self.btn_mode_rt.setChecked(is_rt)
        self.btn_mode_pr.setChecked(not is_rt)
        if not is_rt:
            self.run_postrun_analysis()

    def _set_postrun_mode(self, mode_text: str) -> None:
        self.pr_algo_combo.setCurrentText(mode_text)
        self.run_postrun_analysis()

    def _mark_download_pending(self) -> None:
        if getattr(self, "_suppress_pending", False):
            return
        self.download_pending = True
        self.btn_download.setStyleSheet(
            "background: #f59e0b; color: #111827; font-weight: 700; border: 1px solid #b45309;"
        )
        self.lbl_download_state.setText("Değişiklik bekliyor — Download basın!")
        self.lbl_download_state.setStyleSheet("color: #b45309; font-weight: 700;")

    def _on_preset_selected(self, preset_name: str) -> None:
        m = METHOD_PRESETS.get(preset_name)
        if m is not None:
            self._apply_method_to_ui(m)
            mix_hint = {
                "Analgesic": "Analgesic QC Mix",
                "Basic-Pharma": "Basic Pharma (Silanol Test)",
                "NSAID": "NSAID Ağrı Kesici Paneli",
                "Vitamin": "Suda Çözünen Vitaminler (C, B6, B2)",
                "Polifenol": "Gıda Koruyucu & Polifenol",
                "Şeker": "Şeker Profili (RID / HILIC)",
                "Koruyucu": "QC Paraben (Koruyucu-MT)",
            }
            for k, target_mix in mix_hint.items():
                if k in preset_name and target_mix in SAMPLE_MIXES:
                    self.sample_mix_combo.setCurrentText(target_mix)
                    break
            self._mark_download_pending()
            self._log(f"Hazır metot yüklendi: {preset_name} (Cihaza aktarmak için Download basın).")

    def _create_da_method(self) -> None:
        da_m = make_low_flow_da_method(self._build_method_from_ui())
        self._apply_method_to_ui(da_m)
        self._mark_download_pending()
        self._log(f"Düşük akış (-da) metodu oluşturuldu: {da_m.name} ({da_m.pump.flow_ml_min} mL/dk).")

    def _apply_method_to_ui(self, m: MethodFile) -> None:
        """Verilen MethodFile nesnesini tüm Instrument Parameters sekmelerine çift yönlü uygular."""
        self._suppress_pending = True
        try:
            self.method_name_edit.setText(m.name)
            self.stop_time_spin.setValue(m.stop_time_min)
            self.acq_end_label.setText(f"{m.stop_time_min:.2f} min")
            det = m.detectors[0] if m.detectors else DetectorMethod()
            self.sampling_hz_spin.setValue(det.sampling_hz)

            # Time Program
            self.time_prog_table.blockSignals(True)
            self.time_prog_table.setRowCount(len(m.time_program))
            for r, st in enumerate(m.time_program):
                for c, txt in enumerate((f"{st.time_min:.2f}", st.module, st.action, f"{st.value:.1f}")):
                    self.time_prog_table.setItem(r, c, QtWidgets.QTableWidgetItem(txt))
            self.time_prog_table.blockSignals(False)

            # Pump
            self.pump_mode_combo.setCurrentText(
                "Low pressure gradient" if m.pump.mode == "low_pressure_gradient" else "Isocratic flow"
            )
            self.pump_flow_spin.setValue(max(0.05, m.pump.flow_ml_min))
            self.pump_b_spin.setValue(m.pump.b_conc)
            self.pump_pmax_spin.setValue(m.pump.p_max_mpa)
            self.pump_pmin_spin.setValue(m.pump.p_min_mpa)
            self.rack.volatile_chk.setChecked(m.pump.volatile_buffer)
            self.rack.volatile_buffer = m.pump.volatile_buffer

            # Detector A
            self.det_type_combo.setCurrentText(det.detector_type)
            self.rack.detector_combo.blockSignals(True)
            self.rack.detector_combo.setCurrentText(det.detector_type)
            self.rack.detector_combo.blockSignals(False)
            self.rack.detector_type = det.detector_type
            self.det_lamp_combo.blockSignals(True)
            self.det_lamp_combo.setCurrentText(det.lamp)
            self.det_lamp_combo.blockSignals(False)
            self.rack.sync_lamp(det.lamp)
            self.det_wl1_spin.setValue(det.wavelength_ch1_nm)
            self.det_pol_combo.setCurrentText("+" if det.polarity >= 0 else "-")
            self.det_resp_spin.setValue(det.response_sec)
            self.det_ms_mode_combo.setCurrentText(det.ms_mode)

            # Oven & Column
            self.oven_enable_chk.blockSignals(True)
            self.oven_enable_chk.setChecked(m.oven.enabled)
            self.oven_enable_chk.blockSignals(False)
            self.rack.sync_oven(m.oven.enabled)
            self.oven_temp_spin.setValue(m.oven.temp_c)
            if m.column.name in COLUMN_PRESETS:
                if self.col_preset_combo.findText(m.column.name) < 0:
                    self.col_preset_combo.addItem(m.column.name)
                self.col_preset_combo.blockSignals(True)
                self.col_preset_combo.setCurrentText(m.column.name)
                self.col_preset_combo.blockSignals(False)
            self._refresh_col_specs_label()
            self.rack.sync_column(m.column.name)

            # Autosampler
            self.rack_combo.setCurrentText(m.autosampler.rack_type)
            self.cooler_spin.setValue(m.autosampler.cooler_temp_c)

            # Postrun Integration
            algo_lbl = "uwu-Classic" if m.integration.algorithm == "uwu_classic" else "anane"
            self.pr_algo_combo.blockSignals(True)
            self.pr_algo_combo.setCurrentText(algo_lbl)
            self.pr_algo_combo.blockSignals(False)
            self.pr_nr_spin.setValue(m.integration.detection_threshold)
            self.pr_minw_spin.setValue(m.integration.min_half_width_sec)
            self.pr_shoulder_chk.setChecked(m.integration.detect_shoulder_peaks)
            self.pr_btype_combo.setCurrentText(m.integration.baseline_type)
            self.pr_bmethod_combo.setCurrentText(m.integration.baseline_method)
        finally:
            self._suppress_pending = False

    def _sync_vial_combo(self) -> None:
        cur_idx = self.single_vial_combo.currentIndex()
        self.single_vial_combo.blockSignals(True)
        self.single_vial_combo.clear()
        self.single_vial_combo.addItems([f"#{v.vial_num} - {v.name}" for v in self.vial_panel.vials])
        if 0 <= cur_idx < self.single_vial_combo.count():
            self.single_vial_combo.setCurrentIndex(cur_idx)
        self.single_vial_combo.blockSignals(False)
        self.rack.sync_vials(self.vial_panel.vials)

    def _load_qc_batch_rows(self, rows: list[BatchRow]) -> None:
        self.batch_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [
                str(row.vial_num),
                row.tray_name,
                row.sample_name,
                row.sample_id,
                row.sample_type,
                row.method_file,
                row.data_file,
                f"{row.inj_volume_ul:.1f}",
            ]
            for c, v in enumerate(vals):
                self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))
        self.rt_lower_tabs.setCurrentIndex(1)
        self._log(f"QC Sequence Batch oluşturuldu ({len(rows)} satır: Blank → Std L1-L4 → Tekrarlar → Numuneler → -da).")

    def _on_param_view_changed(self, text: str) -> None:
        is_adv = text == "Advanced"
        for idx in (1, 5, 7):
            self.param_tabs.setTabEnabled(idx, is_adv)

    def _on_det_type_changed(self, det_name: str) -> None:
        self.rack.detector_combo.blockSignals(True)
        self.rack.detector_combo.setCurrentText(det_name)
        self.rack.detector_combo.blockSignals(False)
        self.rack.detector_type = det_name
        self._mark_download_pending()

    def _on_rack_changed(self) -> None:
        self.det_type_combo.blockSignals(True)
        self.det_type_combo.setCurrentText(self.rack.detector_type)
        self.det_type_combo.blockSignals(False)
        self._update_idle_telemetry()

    def _on_lamp_combo_changed(self, lamp_txt: str) -> None:
        self.rack.sync_lamp(lamp_txt)
        self._mark_download_pending()
        self._update_idle_telemetry()

    def _on_oven_chk_toggled(self, enabled: bool) -> None:
        self.rack.sync_oven(enabled)
        self._mark_download_pending()
        self._update_idle_telemetry()

    def _on_col_combo_changed(self, col_name: str) -> None:
        self.rack.sync_column(col_name)
        self._refresh_col_specs_label()
        self._mark_download_pending()
        self._update_idle_telemetry()

    def _refresh_col_specs_label(self) -> None:
        col = COLUMN_PRESETS.get(self.col_preset_combo.currentText())
        if col is None:
            return
        ptype = getattr(col, "particle_type", "FPP")
        pmin = getattr(col, "ph_min", 2.0)
        pmax = getattr(col, "ph_max", 8.0)
        self.lbl_col_specs.setText(
            f"Faz: {col.stationary_phase} | {col.length_mm:.0f}×{col.id_mm:.1f}mm ({col.particle_um:.1f}µm {ptype}) | "
            f"Vm={col.column_volume_ml:.2f}mL | P.max={col.max_pressure_mpa:.0f}MPa | pH {pmin:.1f}–{pmax:.1f}"
        )

    def _open_column_library(self) -> None:
        dlg = ColumnLibraryDialog(self.col_preset_combo.currentText(), self)
        res = dlg.exec()
        cur = dlg.selected_column_name if (res == QtWidgets.QDialog.DialogCode.Accepted and dlg.selected_column_name) else self.col_preset_combo.currentText()
        self.col_preset_combo.blockSignals(True)
        self.col_preset_combo.clear()
        self.col_preset_combo.addItems(list(COLUMN_PRESETS.keys()))
        if cur in COLUMN_PRESETS:
            self.col_preset_combo.setCurrentText(cur)
        self.col_preset_combo.blockSignals(False)
        self.rack.refresh_column_choices(self.col_preset_combo.currentText())
        self._refresh_col_specs_label()
        if res == QtWidgets.QDialog.DialogCode.Accepted and dlg.selected_column_name:
            self._mark_download_pending()
            self._update_idle_telemetry()
            self._log(f"Kolon seçildi: {dlg.selected_column_name}")

    def _on_mix_library_changed(self, mix_name: str) -> None:
        self.sample_mix_combo.blockSignals(True)
        self.sample_mix_combo.clear()
        self.sample_mix_combo.addItems(list(SAMPLE_MIXES.keys()))
        if mix_name in SAMPLE_MIXES:
            self.sample_mix_combo.setCurrentText(mix_name)
        self.sample_mix_combo.blockSignals(False)
        self._log(f"Yeni örnek karışımı kütüphaneye eklendi: {mix_name}")

    def _on_rack_vial_selected(self, vial_num: int) -> None:
        for idx, v in enumerate(self.vial_panel.vials):
            if v.vial_num == vial_num:
                self.single_vial_combo.setCurrentIndex(idx)
                self._log(f"uwu-AS1 rafından Vial #{vial_num} ({v.name}) seçildi.")
                break
        self._update_idle_telemetry()

    def _on_rack_column_changed(self, col_name: str) -> None:
        if col_name in COLUMN_PRESETS:
            if self.col_preset_combo.findText(col_name) < 0:
                self.col_preset_combo.addItem(col_name)
            self.col_preset_combo.blockSignals(True)
            self.col_preset_combo.setCurrentText(col_name)
            self.col_preset_combo.blockSignals(False)
            self._refresh_col_specs_label()
            self._mark_download_pending()
            self._update_idle_telemetry()
            self._log(f"uwu-Ov1 içi kolon değiştirildi: {col_name}")

    def _on_rack_lamp_toggled(self, on: bool) -> None:
        lamp_val = "D2" if on else "OFF"
        self.det_lamp_combo.blockSignals(True)
        self.det_lamp_combo.setCurrentText(lamp_val)
        self.det_lamp_combo.blockSignals(False)
        if getattr(self, "downloaded_method", None) is not None and self.downloaded_method.detectors:
            new_det0 = replace(self.downloaded_method.detectors[0], lamp=lamp_val)
            self.downloaded_method = replace(
                self.downloaded_method, detectors=[new_det0, *self.downloaded_method.detectors[1:]]
            )
        self._log(f"Dedektör ön panel lambası {'AÇILDI (D2)' if on else 'KAPATILDI (OFF)'}.")
        self._update_idle_telemetry()

    def _on_rack_oven_toggled(self, on: bool) -> None:
        self.oven_enable_chk.blockSignals(True)
        self.oven_enable_chk.setChecked(on)
        self.oven_enable_chk.blockSignals(False)
        if getattr(self, "downloaded_method", None) is not None:
            self.downloaded_method = replace(
                self.downloaded_method, oven=replace(self.downloaded_method.oven, enabled=on)
            )
        self._log(f"uwu-Ov1 fırın kontrolü {'AÇIK' if on else 'KAPALI (25 °C ortam)'}.")
        self._update_idle_telemetry()

    def _on_rack_auto_zero(self) -> None:
        if not self.instrument.det_power:
            self._log("Dedektör kapalı — Auto Zero yapılamadı.")
            return
        self.instrument.auto_zero_offset = round(
            self.instrument.auto_zero_offset + self.instrument.current_signal, 4
        )
        self.instrument.current_signal = 0.0
        self._log("Dedektör ön paneli: Auto Zero uygulandı (taban sıfırlandı).")
        self._update_idle_telemetry()

    def _on_rack_pump_purge(self) -> None:
        ok, msg = self.instrument.perform_pump_purge()
        self._log(msg)
        if ok and self.chk_air.isChecked():
            self.chk_air.blockSignals(True)
            self.chk_air.setChecked(False)
            self.chk_air.blockSignals(False)
            self._log("Purge sonrası pompa hattındaki hava kabarcığı temizlendi.")
        self._update_idle_telemetry()

    def _on_fault_toggled(self) -> None:
        self._override_faults = None
        self._update_idle_telemetry()

    def _apply_all_acq_time(self) -> None:
        self.acq_end_label.setText(f"{self.stop_time_spin.value():.2f} min")
        self._mark_download_pending()
        self._log(f"Apply to All acquisition time: {self.stop_time_spin.value():.2f} min")

    def _add_time_prog_row(self) -> None:
        r = self.time_prog_table.rowCount()
        self.time_prog_table.insertRow(r)
        for c, txt in enumerate(("10.00", "Pumps", "B.CONC", "50.0")):
            self.time_prog_table.setItem(r, c, QtWidgets.QTableWidgetItem(txt))
        self._mark_download_pending()

    def _remove_time_prog_row(self) -> None:
        r = self.time_prog_table.currentRow()
        if r >= 0:
            self.time_prog_table.removeRow(r)
            self._mark_download_pending()

    def _build_fault_config(self) -> FaultConfig:
        if self._override_faults is not None:
            return self._override_faults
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

    def _read_time_program(self) -> list[GradientStep]:
        steps: list[GradientStep] = []
        for r in range(self.time_prog_table.rowCount()):
            try:
                t_val = float(self.time_prog_table.item(r, 0).text())
                mod = self.time_prog_table.item(r, 1).text().strip()
                act = self.time_prog_table.item(r, 2).text().strip()
                val = float(self.time_prog_table.item(r, 3).text())
                steps.append(GradientStep(t_val, mod, act, val))
            except Exception:
                continue
        return steps

    def _build_method_from_ui(self) -> MethodFile:
        col = COLUMN_PRESETS.get(self.col_preset_combo.currentText()) or next(iter(COLUMN_PRESETS.values()))
        if self.chk_aged.isChecked():
            col = replace(col, age_column_volumes=1500.0, health=0.72)

        is_grad = self.pump_mode_combo.currentText().startswith("Low")
        flow = self.pump_flow_spin.value()
        det_type = self.det_type_combo.currentText()
        analytes = SAMPLE_MIXES.get(self.sample_mix_combo.currentText()) or next(iter(SAMPLE_MIXES.values()))
        ms_mode = self.det_ms_mode_combo.currentText()
        if det_type == "uwu-MS1" and ms_mode == "MRM":
            ms_mode = "SCAN"

        det = DetectorMethod(
            detector_type=det_type,
            lamp=self.det_lamp_combo.currentText(),
            polarity=1 if self.det_pol_combo.currentText() == "+" else -1,
            wavelength_ch1_nm=self.det_wl1_spin.value(),
            response_sec=self.det_resp_spin.value(),
            sampling_hz=self.sampling_hz_spin.value(),
            ms_mode=ms_mode,
            ms_sim_mz=[round(a.ms_adduct_pos or (a.monoisotopic_mass + 1.0073), 4) for a in analytes[:3]],
            ms_mrm_transitions=[
                MRMTransition(
                    precursor_mz=a.ms_adduct_pos or (a.monoisotopic_mass + 1.0073),
                    product_mz=a.ms_mrm_product_mz or max(50.0, a.monoisotopic_mass - 42.0),
                    collision_energy_ev=22.0,
                    name=a.name,
                )
                for a in analytes
            ],
        )

        int_params = IntegrationParams(
            algorithm="uwu_classic" if self.pr_algo_combo.currentText() == "uwu-Classic" else "anane",
            detection_threshold=self.pr_nr_spin.value(),
            min_half_width_sec=self.pr_minw_spin.value(),
            detect_shoulder_peaks=self.pr_shoulder_chk.isChecked(),
            baseline_type=self.pr_btype_combo.currentText(),
            baseline_method=self.pr_bmethod_combo.currentText(),
            detect_negative_peaks=self.pr_neg_chk.isChecked(),
            slope_threshold=self.pr_slope_spin.value(),
        )

        return MethodFile(
            name=self.method_name_edit.text().strip() or "DefaultMethod",
            stop_time_min=self.stop_time_spin.value(),
            pump=PumpMethod(
                mode="low_pressure_gradient" if is_grad else "isocratic",
                flow_ml_min=flow,
                b_conc=self.pump_b_spin.value(),
                p_max_mpa=self.pump_pmax_spin.value(),
                p_min_mpa=self.pump_pmin_spin.value(),
                system_protect=self.rack.system_protect,
                volatile_buffer=self.rack.volatile_buffer,
            ),
            oven=OvenMethod(enabled=self.oven_enable_chk.isChecked(), temp_c=self.oven_temp_spin.value()),
            detectors=[det],
            time_program=self._read_time_program() if is_grad else [],
            column=col,
            integration=int_params,
        )

    def _download_method(self, log_it: bool = True) -> bool:
        ok_dl, dl_err = self.instrument.can_download()
        if not ok_dl:
            self._log(f"HATA (Download reddedildi): {dl_err}")
            self.monitor_bar.set_status("ERROR")
            self._update_idle_telemetry()
            return False

        method = self._build_method_from_ui()
        try:
            method.validate()
        except ValueError as exc:
            self._log(f"HATA (Download reddedildi): {exc}")
            self.monitor_bar.set_status("ERROR")
            return False

        det0 = method.detectors[0] if method.detectors else DetectorMethod()
        self.instrument.lamp_on = det0.lamp.upper() != "OFF"
        self.instrument.oven_on = method.oven.enabled
        self.instrument.column_name = method.column.name
        self.instrument.detector_type = det0.detector_type
        self.instrument.set_temp_c = method.oven.temp_c
        self.instrument.wavelength_nm = det0.wavelength_ch1_nm
        self.instrument.b_conc = method.pump.b_conc
        self.instrument.p_max_mpa = method.pump.p_max_mpa
        self.instrument.auto_zero_offset = 0.0
        self.rack.sync_lamp(det0.lamp)
        self.rack.sync_oven(method.oven.enabled)
        self.rack.sync_column(method.column.name)

        self.downloaded_method = method
        self.download_pending = False
        self.btn_download.setStyleSheet("")
        self.lbl_download_state.setText("Cihaz ile senkron")
        self.lbl_download_state.setStyleSheet("color: #15803d; font-weight: 700;")
        self._update_idle_telemetry()
        if log_it:
            self._log(f"Download tamam: '{method.name}' cihaza aktarıldı.")
        return True

    def _update_idle_telemetry(self) -> None:
        m = getattr(self, "downloaded_method", None) or self._build_method_from_ui()
        faults = self._build_fault_config()
        self.instrument.leak_detected = self.chk_leak.isChecked() or self.chk_post_leak.isChecked()
        eff_temp = self.instrument.effective_oven_temp_c()
        eff_flow = m.pump.flow_ml_min if (self.instrument.pump_power and self.instrument.pump_on) else 0.0
        if self.instrument.pump_power and self.instrument.pump_purging:
            eff_flow = 4.0

        hs = compute_backpressure_mpa(
            flow_ml_min=eff_flow,
            column=m.column,
            temp_c=eff_temp,
            phi_b=m.pump.b_conc,
            organic=self.rack.organic_solvent,
            extra_resistance=45.0 * faults.frit_or_column_clog,
            purge_valve_open=faults.purge_valve_open,
            pre_column_leak_frac=faults.pre_column_leak_frac,
            air_bubble_severity=faults.pump_air_bubble,
        )
        st, _, msg = evaluate_pressure_protection(
            hs.pressure_mpa,
            eff_flow,
            m.pump.p_max_mpa,
            m.pump.p_min_mpa,
            m.pump.system_protect,
            self.rack.purging,
            faults.purge_valve_open,
        )
        ok_lock, lock_msg = self.instrument.can_run_acquisition(b_conc_override=m.pump.b_conc)
        if not ok_lock and st == "OK":
            msg = lock_msg
            if not self.instrument.cbm_power or self.instrument.sil_door_open or not self.instrument.rack_seated or not self.instrument.column_installed:
                st = "ERROR"

        if not self.instrument.cbm_power:
            ui_st = "OFF"
        elif self.instrument.sil_door_open or not self.instrument.rack_seated:
            ui_st = "LOCK"
        elif st == "ERROR":
            ui_st = "ERROR"
        elif self.rack.purging:
            ui_st = "PURGE"
        elif not self.rack.pump_on or not self.instrument.pump_power:
            ui_st = "SLEEP"
        else:
            ui_st = "READY"

        self.monitor_bar.update_telemetry(
            ui_st,
            eff_flow,
            hs.pressure_mpa,
            m.pump.b_conc,
            eff_temp,
            0.0,
            "mAU",
            0.0,
            m.stop_time_min,
        )
        self.rack.update_readouts(
            m,
            hs.pressure_mpa,
            eff_flow,
            self.inj_vol_spin.value(),
            st,
            msg,
            active_vial=self.instrument.active_vial,
            current_signal=0.0,
            signal_unit="mAU",
            faults=faults,
            is_running=False,
        )

    # ------------------------------------------------------------------ Batch & Acquisition
    def _sync_batch_default_rows(self) -> None:
        rows = [
            BatchRow(1, "1", "QC Paraben (Koruyucu-MT)", "Std-1", "Standard", "Koruyucu-MT.lcm.json", "Std-1-01.lcd", 1, 10.0),
            BatchRow(2, "1", "QC Paraben (Koruyucu-MT)", "Numune-1", "Unknown", "Koruyucu-MT.lcm.json", "Numune-01.lcd", 0, 10.0),
            BatchRow(-1, "1", "Bekleme (-da)", "LowFlow", "Blank", "Koruyucu-da.lcm.json", "da.lcd", 0, 0.0),
        ]
        self.batch_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [str(row.vial_num), row.tray_name, row.sample_name, row.sample_id, row.sample_type, row.method_file, row.data_file, f"{row.inj_volume_ul:.1f}"]
            for c, v in enumerate(vals):
                self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))

    def _batch_add_row(self) -> None:
        r = self.batch_table.rowCount()
        self.batch_table.insertRow(r)
        vals = [str(r + 1), "1", self.sample_mix_combo.currentText(), f"S-{r + 1}", "Unknown", f"{self.method_name_edit.text()}.lcm.json", f"Run-{r + 1:02d}.lcd", f"{self.inj_vol_spin.value():.1f}"]
        for c, v in enumerate(vals):
            self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))

    def _batch_add_da_row(self) -> None:
        r = self.batch_table.rowCount()
        self.batch_table.insertRow(r)
        vals = ["-1", "1", "Bekleme (-da)", "LowFlow", "Blank", f"{self.method_name_edit.text()}-da.lcm.json", "da.lcd", "0.0"]
        for c, v in enumerate(vals):
            self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))

    def _batch_fill_series(self) -> None:
        r = self.batch_table.currentRow()
        if r < 0 or self.batch_table.rowCount() <= r + 1:
            return
        try:
            base_vial = int(float(_cell_text(self.batch_table, r, 0, "1")))
        except ValueError:
            self._log("HATA (Fill Series): Seçili satırda Vial# geçerli sayı değil.")
            return
        for idx in range(r + 1, self.batch_table.rowCount()):
            self.batch_table.setItem(idx, 0, QtWidgets.QTableWidgetItem(str(base_vial + (idx - r))))
            self.batch_table.setItem(idx, 6, QtWidgets.QTableWidgetItem(f"Run-{idx + 1:02d}.lcd"))

    def _batch_fill_down(self) -> None:
        r = self.batch_table.currentRow()
        if r < 0:
            return
        for c in (2, 4, 5, 7):
            txt = _cell_text(self.batch_table, r, c, "")
            for idx in range(r + 1, self.batch_table.rowCount()):
                self.batch_table.setItem(idx, c, QtWidgets.QTableWidgetItem(txt))

    def start_single_run(self) -> None:
        if self.is_acquiring:
            self._log("Aktif analiz devam ediyor — önce Stop basın.")
            return
        if self.download_pending and not self._download_method(log_it=True):
            return
        self.active_batch_queue = []
        self.active_batch_row_idx = None
        v_idx = self.single_vial_combo.currentIndex()
        vial = self.vial_panel.vials[v_idx] if 0 <= v_idx < len(self.vial_panel.vials) else None
        vial_num = vial.vial_num if vial else 1
        sample_mix = vial.mix_name if vial else self.sample_mix_combo.currentText()
        s_id = vial.name if vial else "Single"
        safe_name = _sanitize_filename(self.method_name_edit.text(), "Single")
        data_name = f"{safe_name}_V{vial_num}_{len(self.acquired_runs) + 1:02d}.lcd"
        self._launch_acquisition(data_name, sample_mix, s_id, vial_num, self.inj_vol_spin.value())

    def start_batch_run(self) -> None:
        if self.is_acquiring:
            self._log("Aktif analiz devam ediyor — önce Stop basın.")
            return
        if self.download_pending and not self._download_method(log_it=True):
            return
        if self.batch_table.rowCount() == 0:
            return
        self.active_batch_queue = list(range(self.batch_table.rowCount()))
        if self.speed_combo.currentText() == "Anlık":
            # Özyinelemesiz düz döngü: yüzlerce satırlı batch dosyasında RecursionError önler
            while self.active_batch_queue:
                self._start_next_batch_row()
                if self.is_acquiring:
                    break
            if not self.active_batch_queue and not self.is_acquiring:
                self.active_batch_row_idx = None
                self._log("Batch Processing tamamlandı.")
        else:
            self._start_next_batch_row()

    def _start_next_batch_row(self) -> None:
        if not self.active_batch_queue:
            self.active_batch_row_idx = None
            self._log("Batch Processing tamamlandı.")
            return
        r = self.active_batch_queue.pop(0)
        self.active_batch_row_idx = r
        try:
            vial = int(float(_cell_text(self.batch_table, r, 0, "1")))
            inj_v = float(_cell_text(self.batch_table, r, 7, "10.0"))
            if not math.isfinite(inj_v) or inj_v < 0.0 or inj_v > 2000.0 or vial == 0 or vial < -1:
                raise ValueError(f"Vial={vial}, InjVol={inj_v}")
        except ValueError as exc:
            self._log(f"HATA (Batch satır {r + 1} atlandı): Geçersiz hücre değeri ({exc}).")
            return
        s_name = _cell_text(self.batch_table, r, 2, self.sample_mix_combo.currentText())
        s_id = _cell_text(self.batch_table, r, 3, f"Row-{r + 1}")
        d_file = _cell_text(self.batch_table, r, 6, f"Run-{r + 1:02d}.lcd")
        mix = s_name if s_name in SAMPLE_MIXES else self.sample_mix_combo.currentText()
        if vial == -1:
            self._log(f"Batch satır {r + 1}: Vial#=-1 düşük akış (-da) bekleme adımı çalıştırılıyor.")
        self._launch_acquisition(d_file, mix, s_id, vial, inj_v)

    def _launch_acquisition(
        self, data_file: str, mix_name: str, sample_id: str, vial_num: int, inj_vol_ul: float
    ) -> None:
        run = self._compute_run(data_file, mix_name, sample_id, vial_num, inj_vol_ul)
        if run is None:
            self.active_batch_queue = []
            return
        self.pending_stream_run = run
        if self.speed_combo.currentText() == "Anlık":
            self._finalize_acquisition(run)
            return

        self.is_acquiring = True
        self.is_paused = False
        self.stream_idx = 5
        self.stream_timer.start()
        self._log(f"Acquisition başladı: {data_file} ({mix_name})")

    def _execute_instant_acquisition(
        self, data_file: str, mix_name: str, sample_id: str, vial_num: int, inj_vol_ul: float
    ) -> None:
        run = self._compute_run(data_file, mix_name, sample_id, vial_num, inj_vol_ul)
        if run is not None:
            self._finalize_acquisition(run)

    def _compute_run(
        self, data_file: str, mix_name: str, sample_id: str, vial_num: int, inj_vol_ul: float
    ) -> AcquiredRun | None:
        method = getattr(self, "downloaded_method", None) or self._build_method_from_ui()
        faults = self._build_fault_config()

        ok_lock, lock_err = self.instrument.can_run_acquisition(b_conc_override=method.pump.b_conc, vial_num=vial_num)
        if not ok_lock:
            self._log(f"CİHAZ KİLİDİ / HATA: {lock_err}")
            self.monitor_bar.set_status("ERROR")
            self.rack.update_readouts(
                method,
                self.instrument.pressure_mpa,
                0.0,
                inj_vol_ul,
                "ERROR",
                lock_err,
                active_vial=vial_num if vial_num > 0 else self.instrument.active_vial,
                faults=faults,
                is_running=False,
            )
            return None

        # Fiziksel fırın durumu ve dedektör lambasını koşuya yansıt
        eff_temp = self.instrument.effective_oven_temp_c()
        det_list = list(method.detectors)
        if det_list and not self.instrument.lamp_on:
            det_list[0] = replace(det_list[0], lamp="OFF")
        method = replace(
            method,
            oven=replace(method.oven, enabled=self.instrument.oven_on, temp_c=eff_temp),
            detectors=det_list,
        )
        if vial_num > 0:
            self.instrument.active_vial = vial_num
            self.instrument.needle_pos = "INJECT_PORT"

        vial = self.vial_panel.get_vial(vial_num)
        sample_type = vial.sample_type if vial else "Unknown"
        level_num = vial.level_num if vial else 0
        dilution_factor = vial.dilution_factor if vial else 1.0

        if vial_num == -1:
            # -da düşük akış beklemesi: 0.1-0.2 mL/dk, enjeksiyon yok
            method = replace(
                method,
                pump=replace(method.pump, flow_ml_min=0.2 if method.pump.mode != "isocratic" else 0.1),
            )
            faults = replace(faults, needle_blocked=True)
            analytes = []
            sample_type = "Blank"
        elif vial is not None:
            analytes = resolve_vial_analytes(vial)
            mix_name = vial.mix_name
        else:
            analytes = SAMPLE_MIXES.get(mix_name, SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"])

        # Gerçekçi enjeksiyon/pompa mikro-tekrarlanabilirliği (Std %RSD < 1.0%)
        run_seed = 42 + len(self.acquired_runs)
        rng = np.random.default_rng(run_seed)
        eff_inj = max(0.1, inj_vol_ul * (1.0 + float(rng.normal(0.0, 0.0025)))) if vial_num > 0 else 0.1
        if vial_num > 0 and method.pump.flow_ml_min > 0.0:
            flow_jitter = method.pump.flow_ml_min * (1.0 + float(rng.normal(0.0, 0.0006)))
            method = replace(method, pump=replace(method.pump, flow_ml_min=round(flow_jitter, 5)))

        h_init = compute_backpressure_mpa(
            method.pump.flow_ml_min,
            method.column,
            method.oven.temp_c,
            method.pump.b_conc,
            self.rack.organic_solvent,
            extra_resistance=45.0 * faults.frit_or_column_clog,
            purge_valve_open=faults.purge_valve_open,
            pre_column_leak_frac=faults.pre_column_leak_frac,
            air_bubble_severity=faults.pump_air_bubble,
        )
        st, adj_flow, prot_msg = evaluate_pressure_protection(
            h_init.pressure_mpa,
            method.pump.flow_ml_min,
            method.pump.p_max_mpa,
            method.pump.p_min_mpa,
            method.pump.system_protect,
            self.rack.purging,
            faults.purge_valve_open,
        )
        if st == "ERROR":
            self._log(f"CİHAZ HATASI: {prot_msg}")
            self.monitor_bar.set_status("ERROR")
            return None
        if st == "PROTECT_HALVED":
            method = replace(method, pump=replace(method.pump, flow_ml_min=adj_flow))
            self._log(prot_msg or "SYSTEM PROTECT: Akış yarıya düşürüldü.")

        elution = simulate_elution_profiles(
            method=method,
            analytes=analytes,
            inj_volume_ul=eff_inj,
            organic=self.rack.organic_solvent,
            mobile_phase_ph=self.ph_spin.value(),
            faults=faults,
        )
        det_out = DetectorBus.run_detectors(method, analytes, elution, faults=faults, seed=run_seed)[0]
        if self.instrument.auto_zero_offset != 0.0:
            for ch_lbl in det_out.channel_labels:
                det_out.signals[ch_lbl] = det_out.signals[ch_lbl] - self.instrument.auto_zero_offset
        analyte_concs = {an.name: an.conc_mg_l for an in analytes}
        return AcquiredRun(
            data_file=data_file,
            sample_name=mix_name,
            sample_id=sample_id,
            vial_num=vial_num,
            inj_vol_ul=inj_vol_ul,
            method=method,
            elution=elution,
            detector_output=det_out,
            faults=faults,
            acquired_utc=datetime.now(timezone.utc).isoformat(),
            sample_type=sample_type,
            level_num=level_num,
            dilution_factor=dilution_factor,
            vial=vial,
            analyte_concs=analyte_concs,
        )

    def _on_stream_tick(self) -> None:
        if not self.is_acquiring or self.is_paused:
            return
        # Koşu ortasında kapı/güç/kolon/pompa güvenlik kilidi denetimi
        live_violation: str | None = None
        if not self.instrument.cbm_power or not self.instrument.pc_connected:
            live_violation = "uwu-Ctl gücü kesildi!"
        elif not self.instrument.pump_power or not self.instrument.pump_on:
            live_violation = "uwu-P1 pompası koşu sırasında kapatıldı!"
        elif self.instrument.sil_door_open:
            live_violation = "uwu-AS1 kapısı koşu sırasında açıldı (SAFETY_LOCK)!"
        elif not self.instrument.rack_seated:
            live_violation = "uwu-AS1 vial tablası koşu sırasında çıkarıldı!"
        elif not self.instrument.column_installed:
            live_violation = "uwu-Ov1 içinden kolon koşu sırasında söküldü!"
        if live_violation is not None:
            self.stop_run()
            self.monitor_bar.set_status("ERROR")
            self.rack.update_readouts(
                self.pending_stream_run.method,
                0.0,
                0.0,
                self.pending_stream_run.inj_vol_ul,
                "ERROR",
                live_violation,
                faults=self.pending_stream_run.faults,
                is_running=False,
            )
            self._log(f"ACİL DURDURMA (Koşu Ortası Kilit İhlali): {live_violation}")
            return

        run = self.pending_stream_run
        total_pts = len(run.detector_output.time_min)
        speed_txt = self.speed_combo.currentText()
        step_pts = 80 if speed_txt == "60×" else (18 if speed_txt == "10×" else 2)
        self.stream_idx = min(total_pts, self.stream_idx + step_pts)

        self._render_realtime_plots(run, self.stream_idx)
        idx = max(0, self.stream_idx - 1)
        ch0 = run.detector_output.channel_labels[0]
        cur_p = float(run.elution.pressure_mpa_trace[idx])
        cur_b = float(run.elution.phi_b_trace[idx])
        cur_sig = float(run.detector_output.signals[ch0][idx])
        self.monitor_bar.update_telemetry(
            "RUN",
            run.method.pump.flow_ml_min,
            cur_p,
            cur_b,
            run.method.oven.temp_c,
            cur_sig,
            run.detector_output.y_unit,
            float(run.detector_output.time_min[idx]),
            run.method.stop_time_min,
        )
        self.rack.update_readouts(
            run.method,
            cur_p,
            run.method.pump.flow_ml_min,
            run.inj_vol_ul,
            "RUN",
            f"Koşuyor: {run.data_file}",
            active_vial=run.vial_num,
            current_signal=cur_sig,
            signal_unit=run.detector_output.y_unit,
            faults=run.faults,
            is_running=True,
        )
        if self.stream_idx >= total_pts:
            self.stream_timer.stop()
            self.is_acquiring = False
            self._finalize_acquisition(run)
            if self.active_batch_queue:
                self._start_next_batch_row()

    def _render_realtime_plots(self, run: AcquiredRun, upto_idx: int) -> None:
        t = run.detector_output.time_min[:upto_idx]
        self.rt_chrom_plot.clear()
        self.rt_chrom_plot.setTitle(f"Data Acquisition — {run.data_file} ({run.detector_output.detector_type})")
        self.rt_chrom_plot.setLabel("left", "Intensity", units=run.detector_output.y_unit)
        pens = [pg.mkPen(color=(0, 51, 153), width=2), pg.mkPen(color=(180, 40, 40), width=1.8)]
        for idx, ch in enumerate(run.detector_output.channel_labels):
            self.rt_chrom_plot.plot(t, run.detector_output.signals[ch][:upto_idx], pen=pens[idx % len(pens)], name=ch)

        self.rt_press_plot.clear()
        self.rt_press_plot.plot(
            t,
            run.elution.pressure_mpa_trace[:upto_idx],
            pen=pg.mkPen(color=(15, 118, 110), width=2),
            name="Pump A Pressure (MPa)",
        )

    def _finalize_acquisition(self, run: AcquiredRun) -> None:
        defer_ui = bool(self.active_batch_queue) and (self.speed_combo.currentText() == "Anlık")
        if not defer_ui:
            self._render_realtime_plots(run, len(run.detector_output.time_min))
        self.acquired_runs.append(run)
        self.current_run = run
        self.manual_events = []

        # Uzun süreli batch serilerinde 2B PDA/MS spektrum matrisi OOM koruma limiti
        if len(self.acquired_runs) > 25:
            for old_run in self.acquired_runs[:-25]:
                old_run.detector_output.spectrum_matrix = None
        self.data_list.blockSignals(True)
        if len(self.acquired_runs) > 200:
            self.acquired_runs.pop(0)
            self.data_list.takeItem(0)

        self.data_list.addItem(f"{run.data_file}  [{run.detector_output.detector_type}]")
        self.data_list.setCurrentRow(len(self.acquired_runs) - 1)
        self.data_list.blockSignals(False)

        self.instrument.consume_for_run(
            run.method.flow_ml_min if hasattr(run.method, "flow_ml_min") else run.method.pump.flow_ml_min,
            run.method.stop_time_min,
            run.method.pump.b_conc,
            did_inject=(run.vial_num > 0),
        )
        self.instrument.needle_pos = "HOME"

        if not defer_ui:
            self.monitor_bar.update_telemetry(
                "READY",
                run.method.pump.flow_ml_min,
                run.elution.avg_pressure_mpa,
                run.method.pump.b_conc,
                run.method.oven.temp_c,
                0.0,
                run.detector_output.y_unit,
                run.method.stop_time_min,
                run.method.stop_time_min,
            )
            self.rack.update_readouts(
                run.method,
                run.elution.avg_pressure_mpa,
                run.method.pump.flow_ml_min,
                run.inj_vol_ul,
                "OK",
                f"Tamamlandı: {run.data_file}",
                active_vial=run.vial_num if run.vial_num > 0 else self.instrument.active_vial,
                current_signal=0.0,
                signal_unit=run.detector_output.y_unit,
                faults=run.faults,
                is_running=False,
            )
            self._log(f"Veri kaydedildi: {run.data_file} (ΔP_ort={run.elution.avg_pressure_mpa:.2f} MPa)")
            self.run_postrun_analysis()

    def toggle_pause_run(self) -> None:
        if not self.is_acquiring:
            return
        self.is_paused = not self.is_paused
        self.monitor_bar.set_status("PAUSE" if self.is_paused else "RUN")
        self._log("Acquisition duraklatıldı." if self.is_paused else "Acquisition devam ediyor.")

    def stop_run(self) -> None:
        self.stream_timer.stop()
        self.is_acquiring = False
        self.is_paused = False
        self.active_batch_queue = []
        self.monitor_bar.set_status("READY")
        self._log("Acquisition durduruldu.")

    # ------------------------------------------------------------------ Postrun & anane
    def _on_selected_run_changed(self, row: int) -> None:
        if 0 <= row < len(self.acquired_runs):
            self.current_run = self.acquired_runs[row]
            self.manual_events = []
            self.run_postrun_analysis()

    def _current_integration_params(self, algorithm_override: str | None = None) -> IntegrationParams:
        algo_txt = self.pr_algo_combo.currentText()
        algo = algorithm_override or ("uwu_classic" if algo_txt == "uwu-Classic" else "anane")
        return IntegrationParams(
            algorithm=algo,
            detection_threshold=self.pr_nr_spin.value(),
            min_half_width_sec=self.pr_minw_spin.value(),
            detect_shoulder_peaks=self.pr_shoulder_chk.isChecked(),
            baseline_type=self.pr_btype_combo.currentText(),
            baseline_method=self.pr_bmethod_combo.currentText(),
            detect_negative_peaks=self.pr_neg_chk.isChecked(),
            slope_threshold=self.pr_slope_spin.value(),
        )

    def _get_display_signal(self, run: AcquiredRun) -> tuple[np.ndarray, np.ndarray, str]:
        """Aktif kanalın ham veya Blank-çıkarılmış sinyalini döner."""
        det_out = run.detector_output
        ch0 = det_out.channel_labels[0]
        t = det_out.time_min
        y = np.asarray(det_out.signals[ch0], dtype=float)
        if self.blank_subtraction_enabled and run.sample_type != "Blank":
            det_type = det_out.detector_type
            blanks = [
                r for r in self.acquired_runs
                if r.sample_type == "Blank" and r.detector_output.detector_type == det_type
            ]
            if blanks:
                blk = blanks[-1]
                b_ch = blk.detector_output.channel_labels[0]
                bt = blk.detector_output.time_min
                by = np.asarray(blk.detector_output.signals[b_ch], dtype=float)
                if len(bt) >= 2 and len(by) == len(bt):
                    by_interp = np.interp(t, bt, by)
                    y = y - by_interp
        return t, y, ch0

    def run_postrun_analysis(self) -> None:
        run = self.current_run
        if run is None:
            return
        det_out = run.detector_output
        t, y, ch0 = self._get_display_signal(run)

        mode = self.pr_algo_combo.currentText()
        if mode == "Karşılaştır":
            p_ipf = self._current_integration_params("anane")
            p_chr = self._current_integration_params("uwu_classic")
            res_ipf = IntegrationEngine.integrate(
                t, y, p_ipf, run.elution.dead_time_min, self.manual_events, run.elution.peaks
            )
            res_chr = IntegrationEngine.integrate(
                t, y, p_chr, run.elution.dead_time_min, None, run.elution.peaks
            )
            self.last_integration = res_ipf
            self.last_compare_integration = res_chr
            diff_pct = (
                ((res_chr.total_area - res_ipf.total_area) / res_ipf.total_area) * 100.0
                if res_ipf.total_area > 0
                else 0.0
            )
            self.pr_compare_lbl.setText(
                f"Karşılaştırma → anane: {len(res_ipf.peaks)} pik (Alan={res_ipf.total_area:.1f}) | "
                f"uwu-Classic: {len(res_chr.peaks)} pik (Alan={res_chr.total_area:.1f}, Fark={diff_pct:+.1f}%)"
            )
        else:
            params = self._current_integration_params()
            res = IntegrationEngine.integrate(
                t, y, params, run.elution.dead_time_min, self.manual_events, run.elution.peaks
            )
            self.last_integration = res
            self.last_compare_integration = None
            sh_cnt = sum(1 for pk in res.peaks if pk.is_shoulder)
            sigma_avg = float(np.mean(res.noise_trace)) if len(res.noise_trace) else 0.0
            self.pr_compare_lbl.setText(
                f"{mode} → Bulunan Pik: {len(res.peaks)} (Omuz: {sh_cnt}) | "
                f"Tahmini Gürültü σ: {sigma_avg:.4f} {det_out.y_unit} | Toplam Alan: {res.total_area:.1f}"
            )

        self._render_postrun_plot(run, self.last_integration, self.last_compare_integration)
        self._populate_postrun_peak_table(self.last_integration)
        self._render_postrun_spectrum(run)
        if (
            det_out.spectrum_matrix is not None
            and det_out.spectrum_axis is not None
            and det_out.spectrum_axis_unit == "nm"
        ):
            self.pda_panel.set_pda_cube(t, det_out.spectrum_axis, det_out.spectrum_matrix)
        else:
            self.pda_panel.set_pda_cube(None, None, None)

        run.integration_cache = self.last_integration
        self._update_calibration_and_report(run, self.last_integration)

        if self.last_integration.audit_flags:
            self.lbl_audit_badge.setText(f"MANUEL ENTEGRASYON ({len(self.last_integration.audit_flags)} Audit)")
            self.lbl_audit_badge.setStyleSheet("color: #b45309; font-weight: 700;")
        else:
            self.lbl_audit_badge.setText("21 CFR Part 11: Parametrik (Clean)")
            self.lbl_audit_badge.setStyleSheet("color: #15803d; font-weight: 700;")

    def _update_calibration_and_report(self, run: AcquiredRun, integration: IntegrationResult) -> None:
        params = self._current_integration_params("anane" if self.pr_algo_combo.currentText() == "Karşılaştır" else None)
        det_type = run.detector_output.detector_type
        std_records: list[tuple[str, int, dict[str, float], IntegrationResult]] = []
        rep_integrations: list[IntegrationResult] = []

        run_analytes = set((run.analyte_concs or {}).keys())
        exact_stds = [
            r for r in self.acquired_runs
            if r.sample_type == "Standard" and r.detector_output.detector_type == det_type and r.sample_name == run.sample_name
        ]
        matched_stds = exact_stds or [
            r for r in self.acquired_runs
            if r.sample_type == "Standard"
            and r.detector_output.detector_type == det_type
            and bool(set((r.analyte_concs or {}).keys()) & run_analytes)
        ]

        for r in matched_stds:
            if r.integration_cache is None:
                c0 = r.detector_output.channel_labels[0]
                r.integration_cache = IntegrationEngine.integrate(
                    r.detector_output.time_min,
                    r.detector_output.signals[c0],
                    params,
                    r.elution.dead_time_min,
                    None,
                    r.elution.peaks,
                )
            std_records.append((r.data_file, r.level_num, r.analyte_concs or {}, r.integration_cache))
            if r.level_num == 3 or (r.vial_num == 4):
                rep_integrations.append(r.integration_cache)

        force_zero, weighting, order, istd_analyte = self.cal_panel.calibration_options()
        curves = fit_calibration_curves(
            std_records,
            force_zero=force_zero,
            weighting=weighting,
            order=order,
            istd_analyte=istd_analyte,
        )
        if len(rep_integrations) < 2 and len(std_records) >= 2:
            # Aynı seviye tekrar yoksa en çok tekrarlanan seviyeyi seç
            by_lvl: dict[int, list[IntegrationResult]] = {}
            for _, lvl, _, ires in std_records:
                by_lvl.setdefault(lvl, []).append(ires)
            best_lvl = max(by_lvl.values(), key=len)
            if len(best_lvl) >= 2:
                rep_integrations = best_lvl

        repeatability = compute_repeatability_rsd(rep_integrations)
        nom_concs: dict[str, float] = {}
        if run.vial is not None:
            for base_an in SAMPLE_MIXES.get(run.vial.mix_name, []):
                nom_concs[base_an.name] = base_an.conc_mg_l * run.dilution_factor
        else:
            for base_an in SAMPLE_MIXES.get(run.sample_name, []):
                nom_concs[base_an.name] = base_an.conc_mg_l

        quantified = quantify_run(
            integration,
            curves,
            dilution_factor=run.dilution_factor,
            nominal_concs=nom_concs,
            istd_analyte=istd_analyte,
        )
        self.last_curves = curves
        self.last_quantified = quantified
        self.last_repeatability = repeatability

        meta = {
            "data_file": run.data_file,
            "sample_name": run.sample_name,
            "sample_type": run.sample_type,
            "vial_num": run.vial_num,
            "inj_vol_ul": run.inj_vol_ul,
            "method_name": run.method.name,
            "detector": det_type,
        }
        audit_lines = [self.log_list.item(i).text() for i in range(max(0, self.log_list.count() - 8), self.log_list.count())]
        report_html = build_analysis_report_html(
            meta,
            integration,
            curves,
            quantified,
            repeatability,
            audit_lines,
            signatures=self.project_signatures,
        )
        blind_true = run.vial.true_assay_pct if (run.vial and run.vial.is_blind_unknown) else None
        self.cal_panel.update_data(curves, quantified, repeatability, report_html, integration, blind_true)

    def _render_postrun_plot(
        self, run: AcquiredRun, res: IntegrationResult, cmp_res: IntegrationResult | None
    ) -> None:
        t, y, ch0 = self._get_display_signal(run)

        self.pr_chrom_plot.clear()
        blk_tag = " [Blank Subtracted]" if self.blank_subtraction_enabled else ""
        self.pr_chrom_plot.setTitle(f"Postrun — {run.data_file} [{res.algorithm}]{blk_tag}")
        self.pr_chrom_plot.setLabel("left", "Intensity", units=run.detector_output.y_unit)

        # Ana kromatogram eğrisi
        self.pr_chrom_plot.plot(t, y, pen=pg.mkPen(color=(0, 51, 153), width=2), name=f"{run.data_file} ({ch0})")

        # Çoklu seçim varsa diğer kromatogramları üst üste (Overlay) çiz
        overlay_colors = [
            (217, 119, 6),
            (124, 58, 237),
            (5, 150, 105),
            (225, 29, 72),
            (14, 116, 144),
        ]
        sel_rows = sorted({idx.row() for idx in self.data_list.selectedIndexes()})
        ov_idx = 0
        for row_i in sel_rows:
            if not (0 <= row_i < len(self.acquired_runs)):
                continue
            ov_run = self.acquired_runs[row_i]
            if ov_run is run:
                continue
            ot, oy, och = self._get_display_signal(ov_run)
            col = overlay_colors[ov_idx % len(overlay_colors)]
            ov_idx += 1
            self.pr_chrom_plot.plot(
                ot,
                oy,
                pen=pg.mkPen(color=col, width=1.6),
                name=f"Overlay: {ov_run.data_file}",
            )

        # Taban çizgisi
        self.pr_chrom_plot.plot(
            t,
            res.baseline_trace,
            pen=pg.mkPen(color=(21, 128, 61), width=1.6, style=QtCore.Qt.PenStyle.DashLine),
            name="Baseline",
        )
        if cmp_res is not None:
            self.pr_chrom_plot.plot(
                t,
                cmp_res.baseline_trace,
                pen=pg.mkPen(color=(220, 38, 38), width=1.5, style=QtCore.Qt.PenStyle.DotLine),
                name="uwu-Classic Base",
            )

        if self.pr_thresh_band_chk.isChecked():
            self.pr_chrom_plot.plot(
                t,
                res.threshold_trace,
                pen=pg.mkPen(color=(100, 116, 139), width=1.0, style=QtCore.Qt.PenStyle.DashDotLine),
                name="NR Threshold",
            )

        # Alan boyama & vadi dikey bölme çizgileri
        for pk in res.peaks:
            mask = (t >= pk.t_start_min) & (t <= pk.t_end_min)
            if np.sum(mask) < 2:
                continue
            t_seg = t[mask]
            y_seg = y[mask]
            b_seg = np.linspace(pk.y_base_start, pk.y_base_end, len(t_seg)) if pk.split_type in (
                "shoulder", "tangential_skim", "base_to_base", "manual"
            ) else res.baseline_trace[mask]

            if pk.is_manual:
                brush = pg.mkBrush(217, 119, 6, 70)
            elif pk.is_shoulder:
                brush = pg.mkBrush(147, 51, 234, 70)
            elif pk.is_negative:
                brush = pg.mkBrush(220, 38, 38, 65)
            else:
                brush = pg.mkBrush(14, 165, 233, 55)

            c_top = pg.PlotDataItem(t_seg, y_seg)
            c_bot = pg.PlotDataItem(t_seg, b_seg)
            self.pr_chrom_plot.addItem(pg.FillBetweenItem(c_top, c_bot, brush=brush))

            if pk.split_type == "vertical_division":
                i_s = int(np.argmin(np.abs(t - pk.t_start_min)))
                self.pr_chrom_plot.plot(
                    [pk.t_start_min, pk.t_start_min],
                    [float(res.baseline_trace[i_s]), float(y[i_s])],
                    pen=pg.mkPen(color=(51, 65, 85), width=1.2, style=QtCore.Qt.PenStyle.DashDotLine),
                )

            i_a = int(np.argmin(np.abs(t - pk.t_apex_min)))
            tag = f"#{pk.peak_id}" + (" [SH]" if pk.is_shoulder else "")
            lbl = pg.TextItem(tag, color=(15, 23, 42), anchor=(0.5, 1.0))
            lbl.setPos(pk.t_apex_min, float(y[i_a]))
            self.pr_chrom_plot.addItem(lbl)

    def _populate_postrun_peak_table(self, res: IntegrationResult) -> None:
        self.pr_peak_table.setRowCount(len(res.peaks))
        for r, pk in enumerate(res.peaks):
            sst = pk.sst
            vals = [
                str(pk.peak_id),
                pk.matched_analyte or "Unknown",
                f"{pk.t_apex_min:.3f}",
                f"{pk.area:.2f}",
                f"{pk.area_pct:.2f}",
                f"{pk.height:.3f}",
                pk.split_type,
                f"{sst.plates_n:.0f}" if sst else "-",
                f"{sst.resolution_rs:.2f}" if (sst and sst.resolution_rs is not None) else "-",
                f"{sst.symmetry_as:.2f}" if sst else "-",
                f"{sst.signal_to_noise:.1f}" if sst else "-",
            ]
            for c, txt in enumerate(vals):
                item = QtWidgets.QTableWidgetItem(txt)
                if sst is not None:
                    if c == 8 and sst.rs_pass is False:
                        item.setBackground(QtGui.QColor("#fee2e2"))
                    elif c == 9 and not sst.as_pass:
                        item.setBackground(QtGui.QColor("#fef3c7"))
                    elif c == 10 and not sst.sn_pass:
                        item.setBackground(QtGui.QColor("#fee2e2"))
                self.pr_peak_table.setItem(r, c, item)

    def _render_postrun_spectrum(self, run: AcquiredRun) -> None:
        self.pr_spec_plot.clear()
        det_out = run.detector_output
        if det_out.spectrum_matrix is None or det_out.spectrum_axis is None or not self.last_integration or not self.last_integration.peaks:
            self.pr_spec_plot.setTitle("Spektrum yalnız uwu-PDA (PDA) ve LCMS SCAN modunda aktiftir")
            return
        best = max(self.last_integration.peaks, key=lambda p: p.height)
        spec = extract_spectrum_at_time(det_out, best.t_apex_min)
        if spec is not None:
            ax, vals = spec
            self.pr_spec_plot.setTitle(f"Spektrum @ t_R={best.t_apex_min:.2f} min ({best.matched_analyte or 'Peak'})")
            self.pr_spec_plot.setLabel("bottom", det_out.spectrum_axis_unit)
            self.pr_spec_plot.plot(ax, vals, pen=pg.mkPen(color=(124, 58, 237), width=2))

    # ------------------------------------------------------------------ Manuel Entegrasyon & Dosya İşlemleri
    def _manual_integration_on_time(self) -> None:
        cutoff = self.man_cutoff_spin.value()
        ev = ManualIntegrationEvent("integration_on_time", cutoff, reason_code=f"Erken pik dışlama < {cutoff:.2f} dk")
        self.manual_events.append(ev)
        self.run_postrun_analysis()
        self._log(f"21 CFR Part 11 Audit: Integration On >= {cutoff:.2f} dk uygulandı.")

    def _manual_reject_selected_peak(self) -> None:
        row = self.pr_peak_table.currentRow()
        if row < 0 or not self.last_integration or row >= len(self.last_integration.peaks):
            return
        pk = self.last_integration.peaks[row]
        self.manual_events.append(ManualIntegrationEvent("delete_peak", pk.t_apex_min, reason_code="Operatör pik reddi"))
        self.run_postrun_analysis()
        self._log(f"21 CFR Part 11 Audit: #{pk.peak_id} ({pk.t_apex_min:.2f} dk) piki reddedildi.")

    def _manual_reset(self) -> None:
        self.manual_events = []
        self.run_postrun_analysis()
        self._log("Manuel entegrasyon sıfırlandı; parametrik sonuca dönüldü.")

    def _save_method_dialog(self) -> None:
        default_name = f"{_sanitize_filename(self.method_name_edit.text(), 'DefaultMethod')}.lcm.json"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Method", default_name, "Method (*.lcm.json)")
        if path:
            try:
                m = self._build_method_from_ui()
                m.validate()
                m.save(path)
                self._log(f"Metot kaydedildi: {path}")
            except Exception as exc:
                self._log(f"HATA (Metot kaydedilemedi): {exc}")
                self.monitor_bar.set_status("ERROR")

    def _load_method_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Method", "", "Method (*.lcm.json *.json)")
        if path:
            try:
                m = MethodFile.load(path)
                self._apply_method_to_ui(m)
                self._mark_download_pending()
                self._log(f"Metot yüklendi: {path}")
            except Exception as exc:
                self._log(f"HATA (Geçersiz metot dosyası): {exc}")
                self.monitor_bar.set_status("ERROR")

    def _save_batch_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Batch", "batch.lcb.json", "Batch (*.lcb.json)")
        if path:
            try:
                rows = []
                for r in range(self.batch_table.rowCount()):
                    row = BatchRow(
                        int(float(_cell_text(self.batch_table, r, 0, "1"))),
                        _cell_text(self.batch_table, r, 1, "1"),
                        _cell_text(self.batch_table, r, 2, "Sample"),
                        _cell_text(self.batch_table, r, 3, f"ID-{r + 1}"),
                        _cell_text(self.batch_table, r, 4, "Unknown"),
                        _cell_text(self.batch_table, r, 5, "default.lcm.json"),
                        _cell_text(self.batch_table, r, 6, f"Run-{r + 1:02d}.lcd"),
                        0,
                        float(_cell_text(self.batch_table, r, 7, "10.0")),
                    )
                    row.validate()
                    rows.append(row)
                BatchFile(name="labgotoryBatch", rows=rows).save(path)
                self._log(f"Batch kaydedildi: {path}")
            except Exception as exc:
                self._log(f"HATA (Batch kaydedilemedi): {exc}")
                self.monitor_bar.set_status("ERROR")

    def _load_batch_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Batch", "", "Batch (*.lcb.json *.json)")
        if path:
            try:
                b = BatchFile.load(path)
                self.batch_table.setRowCount(len(b.rows))
                for r, row in enumerate(b.rows):
                    vals = [str(row.vial_num), row.tray_name, row.sample_name, row.sample_id, row.sample_type, row.method_file, row.data_file, f"{row.inj_volume_ul:.1f}"]
                    for c, v in enumerate(vals):
                        self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))
                self._log(f"Batch yüklendi: {path}")
            except Exception as exc:
                self._log(f"HATA (Geçersiz batch dosyası): {exc}")
                self.monitor_bar.set_status("ERROR")

    # ------------------------------------------------------------------ Faz 7: Proje, İçe Aktarma, Eğitim & İmza
    def _on_data_list_selection_changed(self) -> None:
        if self.current_run is not None and self.last_integration is not None:
            self._render_postrun_plot(self.current_run, self.last_integration, self.last_compare_integration)

    def _toggle_blank_subtraction(self, checked: bool) -> None:
        self.blank_subtraction_enabled = bool(checked)
        self.run_postrun_analysis()
        self._log("Postrun Blank çıkarımı açıldı." if checked else "Postrun Blank çıkarımı kapatıldı.")

    def _clear_postrun_overlay(self) -> None:
        row = self.data_list.currentRow()
        self.data_list.clearSelection()
        if 0 <= row < self.data_list.count():
            self.data_list.setCurrentRow(row)
        self._on_data_list_selection_changed()

    def _apply_operator_role(self, operator: str, role: str) -> None:
        self.current_operator = (operator or "Admin").strip() or "Admin"
        self.current_role = role if role in ("Admin", "Analist", "İzleyici") else "Analist"
        readonly = self.current_role == "İzleyici"
        for btn in (
            self.btn_download,
            self.btn_single_start,
            self.btn_batch_start,
            self.btn_man_on_time,
            self.btn_man_reject,
            self.btn_man_reset,
            self.cal_panel.btn_esign,
        ):
            btn.setEnabled(not readonly)
        self.setWindowTitle(
            f"labgotory LCliving — {__app_name__} v{__version__} [{self.current_operator} / {self.current_role}]"
        )
        self._log(
            f"Operatör oturumu güncellendi: {self.current_operator} (Rol: {self.current_role})"
            + (" — Salt-Okunur Mod" if readonly else "")
        )

    def _operator_login_dialog(self) -> None:
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("21 CFR Part 11 — Operatör / Rol Girişi")
        lay = QtWidgets.QFormLayout(dlg)
        ed_op = QtWidgets.QLineEdit(self.current_operator)
        cb_role = QtWidgets.QComboBox()
        cb_role.addItems(["Admin", "Analist", "İzleyici"])
        cb_role.setCurrentText(self.current_role)
        lay.addRow("Operatör Adı:", ed_op)
        lay.addRow("Yetki Rolü:", cb_role)
        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addRow(bb)
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._apply_operator_role(ed_op.text(), cb_role.currentText())

    def _sign_current_analysis(self) -> None:
        if self.current_role == "İzleyici":
            self._log("YETKİ HATASI: İzleyici rolü elektronik imza atamaz.")
            return
        run = self.current_run
        if run is None or self.last_integration is None:
            return
        reason, ok = QtWidgets.QInputDialog.getText(
            self,
            "Elektronik İmza (21 CFR Part 11)",
            f"Operatör: {self.current_operator} ({self.current_role})\nİmza Gerekçesi:",
            text="Analiz ve SST Sonuçları Onaylandı",
        )
        if not ok:
            return
        payload = {
            "data_file": run.data_file,
            "sample_name": run.sample_name,
            "total_area": round(float(self.last_integration.total_area), 4),
            "peak_count": len(self.last_integration.peaks),
        }
        sig = sign_content(
            payload,
            operator=self.current_operator,
            role=self.current_role,
            reason=reason,
            record_id=run.data_file,
        )
        self.project_signatures.append(sig)
        self._log(
            f"21 CFR Part 11 E-İmza eklendi: {sig.operator} ({sig.role}) — {sig.signature_hash[:12]}..."
        )
        self.run_postrun_analysis()

    def _serialize_acquired_run(self, r: AcquiredRun) -> dict[str, object]:
        det = r.detector_output
        t = det.time_min
        ch0 = det.channel_labels[0]
        entry: dict[str, object] = {
            "run_id": r.data_file,
            "sample_name": r.sample_name,
            "sample_type": r.sample_type,
            "vial": str(r.vial_num),
            "conc_level": float(r.level_num),
            "dilution_factor": float(r.dilution_factor),
            "inj_vol_uL": float(r.inj_vol_ul),
            "timestamp": r.acquired_utc,
            "active_channel": ch0,
            "detector_type": det.detector_type,
            "y_unit": det.y_unit,
            "pressure_bar_mean": float(r.elution.avg_pressure_mpa * 10.0),
            "time": t,
            "channels": det.signals,
            "nominal_concs": r.analyte_concs or {},
            "method_dict": r.method.to_dict(),
        }
        if det.spectrum_matrix is not None and det.spectrum_axis is not None and det.spectrum_axis_unit == "nm":
            entry["pda_time"] = t
            entry["pda_wl"] = det.spectrum_axis
            entry["pda_matrix"] = det.spectrum_matrix
        return entry

    def _save_project_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save Project", "Shindei_Project.labproj.json", "labgotory Project (*.labproj.json)"
        )
        if not path:
            return
        try:
            method = self._build_method_from_ui()
            rows = []
            for r in range(self.batch_table.rowCount()):
                rows.append(
                    BatchRow(
                        int(float(_cell_text(self.batch_table, r, 0, "1"))),
                        _cell_text(self.batch_table, r, 1, "1"),
                        _cell_text(self.batch_table, r, 2, "Sample"),
                        _cell_text(self.batch_table, r, 3, f"ID-{r + 1}"),
                        _cell_text(self.batch_table, r, 4, "Unknown"),
                        _cell_text(self.batch_table, r, 5, "default.lcm.json"),
                        _cell_text(self.batch_table, r, 6, f"Run-{r + 1:02d}.lcd"),
                        0,
                        float(_cell_text(self.batch_table, r, 7, "10.0")),
                    )
                )
            batch = BatchFile(name="labgotoryBatch", rows=rows)
            ser_runs = [self._serialize_acquired_run(r) for r in self.acquired_runs]
            save_lab_project(
                path,
                method=method,
                batch=batch,
                runs=ser_runs,
                signatures=self.project_signatures,
                operator=self.current_operator,
                role=self.current_role,
            )
            self._log(f"Proje kaydedildi: {path} ({len(ser_runs)} koşu, {len(self.project_signatures)} imza)")
        except Exception as exc:
            self._log(f"HATA (Proje kaydedilemedi): {exc}")

    def _load_project_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load Project", "", "labgotory Project (*.labproj.json *.json)"
        )
        if not path:
            return
        self.load_project_file(path)

    def load_project_file(self, path: str) -> None:
        try:
            proj = load_lab_project(path, register_library=True)
            self._apply_method_to_ui(proj["method"])
            b: BatchFile = proj["batch"]
            if b.rows:
                self.batch_table.setRowCount(len(b.rows))
                for r, row in enumerate(b.rows):
                    vals = [
                        str(row.vial_num),
                        row.tray_name,
                        row.sample_name,
                        row.sample_id,
                        row.sample_type,
                        row.method_file,
                        row.data_file,
                        f"{row.inj_volume_ul:.1f}",
                    ]
                    for c, v in enumerate(vals):
                        self.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))
            self.project_signatures = list(proj.get("signatures") or [])
            self._apply_operator_role(proj.get("operator", "Admin"), proj.get("role", "Admin"))

            loaded_runs: list[AcquiredRun] = []
            for rd in proj.get("runs") or []:
                t = np.asarray(rd.get("time", []), dtype=float)
                ch_dict = rd.get("channels") or {}
                if len(t) < 2 or not ch_dict:
                    continue
                labels = list(ch_dict.keys())
                ch0 = labels[0]
                sig0 = np.asarray(ch_dict[ch0], dtype=float)
                m_obj = rd.get("method") if isinstance(rd.get("method"), MethodFile) else proj["method"]
                pda_mat = rd.get("pda_matrix")
                pda_wl = rd.get("pda_wl")
                det_out = DetectorOutput(
                    detector_type=str(rd.get("detector_type", "PDA")),
                    channel_labels=labels,
                    y_unit=str(rd.get("y_unit", "mAU")),
                    time_min=t,
                    signals=ch_dict,
                    spectrum_axis=np.asarray(pda_wl, dtype=float) if pda_wl is not None else None,
                    spectrum_matrix=np.asarray(pda_mat, dtype=float) if pda_mat is not None else None,
                    spectrum_axis_unit="nm" if pda_mat is not None else "",
                )
                elu = ElutionResult(
                    time_min=t,
                    phi_b_trace=np.full_like(t, float(m_obj.pump.b_conc)),
                    pressure_mpa_trace=np.full_like(t, float(rd.get("pressure_bar_mean", 0.0)) / 10.0),
                    viscosity_mpa_s_trace=np.full_like(t, 0.89),
                    analyte_traces={},
                    total_trace=sig0,
                    peaks=[],
                    dead_time_min=0.8,
                    avg_pressure_mpa=float(rd.get("pressure_bar_mean", 0.0)) / 10.0,
                    max_pressure_mpa=float(rd.get("pressure_bar_mean", 0.0)) / 10.0,
                )
                v_raw = str(rd.get("vial", "1"))
                v_num = int(v_raw) if v_raw.lstrip("-").isdigit() else 1
                loaded_runs.append(
                    AcquiredRun(
                        data_file=str(rd.get("run_id", "Loaded.lcd")),
                        sample_name=str(rd.get("sample_name", "Loaded")),
                        sample_id=str(rd.get("run_id", "")),
                        vial_num=v_num,
                        inj_vol_ul=float(rd.get("inj_vol_uL", 10.0)),
                        method=m_obj,
                        elution=elu,
                        detector_output=det_out,
                        faults=FaultConfig(),
                        acquired_utc=str(rd.get("timestamp", "")),
                        sample_type=str(rd.get("sample_type", "Unknown")),
                        level_num=int(float(rd.get("conc_level", 0) or 0)),
                        dilution_factor=float(rd.get("dilution_factor", 1.0)),
                        analyte_concs=rd.get("nominal_concs") or None,
                    )
                )

            if loaded_runs:
                self.acquired_runs = loaded_runs
                self.data_list.blockSignals(True)
                self.data_list.clear()
                for lr in loaded_runs:
                    self.data_list.addItem(f"{lr.data_file}  [{lr.detector_output.detector_type}]")
                self.data_list.setCurrentRow(len(loaded_runs) - 1)
                self.data_list.blockSignals(False)
                self.current_run = loaded_runs[-1]
                self.run_postrun_analysis()
            self._log(f"Proje yüklendi: {path} ({len(loaded_runs)} koşu)")
        except Exception as exc:
            self._log(f"HATA (Proje yüklenemedi): {exc}")

    def _import_chromatogram_dialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Import Chromatogram", "", "Chromatogram (*.csv *.tsv *.txt *.mzML *.mzml)"
        )
        if not path:
            return
        self.import_chromatogram_file(path)

    def import_chromatogram_file(self, path: str) -> AcquiredRun | None:
        try:
            low = path.lower()
            rd = import_mzml_tic(path) if low.endswith(".mzml") else import_chromatogram_csv(path)
            t = np.asarray(rd["time"], dtype=float)
            ch_dict = rd["channels"]
            labels = list(ch_dict.keys())
            ch0 = labels[0]
            sig0 = np.asarray(ch_dict[ch0], dtype=float)
            det_out = DetectorOutput(
                detector_type="IMPORT",
                channel_labels=labels,
                y_unit="mAU" if not low.endswith(".mzml") else "cps",
                time_min=t,
                signals=ch_dict,
            )
            elu = ElutionResult(
                time_min=t,
                phi_b_trace=np.zeros_like(t),
                pressure_mpa_trace=np.zeros_like(t),
                viscosity_mpa_s_trace=np.full_like(t, 0.89),
                analyte_traces={},
                total_trace=sig0,
                peaks=[],
                dead_time_min=0.8,
                avg_pressure_mpa=0.0,
                max_pressure_mpa=0.0,
            )
            run = AcquiredRun(
                data_file=str(rd.get("run_id", "Imported.csv")),
                sample_name=str(rd.get("sample_name", "Imported")),
                sample_id="IMP",
                vial_num=1,
                inj_vol_ul=float(rd.get("inj_vol_uL", 10.0)),
                method=self._build_method_from_ui(),
                elution=elu,
                detector_output=det_out,
                faults=FaultConfig(),
                acquired_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                sample_type=str(rd.get("sample_type", "Unknown")),
                dilution_factor=float(rd.get("dilution_factor", 1.0)),
            )
            self.acquired_runs.append(run)
            self.current_run = run
            self.data_list.blockSignals(True)
            self.data_list.addItem(f"{run.data_file}  [IMPORT]")
            self.data_list.setCurrentRow(len(self.acquired_runs) - 1)
            self.data_list.blockSignals(False)
            self.set_workspace_mode("postrun")
            self.run_postrun_analysis()
            self._log(f"Gerçek kromatogram içe aktarıldı: {path} ({len(t)} nokta)")
            return run
        except Exception as exc:
            self._log(f"HATA (İçe aktarma başarısız): {exc}")
            return None

    def _open_troubleshooting_dialog(self) -> None:
        dlg = TroubleshootingDialog(self)
        dlg.faultInjectRequested.connect(self._apply_troubleshooting_faults)
        dlg.clearFaultsRequested.connect(self._clear_all_faults)
        dlg.exec()

    def _apply_troubleshooting_faults(self, faults: FaultConfig, title: str) -> None:
        self._override_faults = faults
        chk_map = (
            (self.chk_air, faults.pump_air_bubble > 0.0),
            (self.chk_clog, faults.frit_or_column_clog > 0.0),
            (self.chk_leak, faults.pre_column_leak_frac > 0.0),
            (self.chk_post_leak, faults.post_injector_leak_frac > 0.0),
            (self.chk_eq, faults.insufficient_equilibration > 0.0),
            (self.chk_aged_lamp, faults.immiscible_or_aged_lamp > 0.0),
            (self.chk_ghost, bool(faults.late_eluting_carryover)),
            (self.chk_needle, bool(faults.needle_blocked)),
        )
        for chk, val in chk_map:
            chk.blockSignals(True)
            chk.setChecked(val)
            chk.blockSignals(False)
        self._update_idle_telemetry()
        self._log(f"Troubleshooting Kör Arıza Enjekte Edildi: {title} — Analizi çalıştırıp semptomu gözlemleyin.")

    def _clear_all_faults(self) -> None:
        self._override_faults = None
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
            chk.blockSignals(True)
            chk.setChecked(False)
            chk.blockSignals(False)
        self._update_idle_telemetry()
        self._log("Tüm fiziksel cihaz arızaları sıfırlandı.")

    def _open_method_dev_dialog(self) -> None:
        cur_m = self._build_method_from_ui()
        dlg = MethodDevDialog(
            cur_m,
            default_mix=self.sample_mix_combo.currentText(),
            inj_vol_ul=self.inj_vol_spin.value(),
            parent=self,
        )
        dlg.applyOptimumMethodRequested.connect(self._on_apply_optimum_method)
        dlg.exec()

    def _on_apply_optimum_method(self, opt_method: MethodFile) -> None:
        self._apply_method_to_ui(opt_method)
        self._download_method(log_it=True)
        self._log(
            f"AQbD optimum metodu uygulandı: %B={opt_method.pump.b_conc:.1f}%, "
            f"Fırın={opt_method.oven.temp_c:.1f}°C, Süre={opt_method.stop_time_min:.1f} dk"
        )
