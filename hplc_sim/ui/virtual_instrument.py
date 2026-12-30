"""Shindei pampam uwu-S1 Gerçekçi Sanal Cihaz Arayüzü (Shindei pampam donanım mimarisi).

Bu modül cihazın fiziksel ön panellerini, açılır fırın/oto-örnekleyici kapaklarını,
döner purge vanasını, solvent/atık şişelerini ve canlı hidrolik akış yolunu
labgotory yazılımı ile çift yönlü senkronize eder.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from ..core.chemistry_db import COLUMN_PRESETS
from ..core.instrument_state import PampamInstrument
from ..core.models import InstrumentState, MethodFile, VialSample
from ..physics.faults import FaultConfig

_STATE_LED_COLORS = {
    InstrumentState.READY: ("#22c55e", "READY"),
    InstrumentState.RUNNING: ("#38bdf8", "RUN"),
    InstrumentState.PURGE_A: ("#eab308", "PURGE"),
    InstrumentState.WARM_UP: ("#eab308", "WARM"),
    InstrumentState.ERROR: ("#ef4444", "ERROR"),
    InstrumentState.SAFETY_LOCK: ("#ef4444", "LOCK"),
    InstrumentState.SLEEP: ("#f97316", "SLEEP"),
    InstrumentState.POWER_OFF: ("#64748b", "OFF"),
}

_VFD_ON_STYLE = (
    "background: #09131c; color: #38e8ff; font-family: 'Menlo', 'SF Mono', 'Consolas', 'Courier New', monospace; "
    "font-size: 10px; padding: 4px 6px; border-radius: 3px; border: 1px solid #1e293b;"
)
_VFD_OFF_STYLE = (
    "background: #0f172a; color: #334155; font-family: 'Menlo', 'SF Mono', 'Consolas', 'Courier New', monospace; "
    "font-size: 10px; padding: 4px 6px; border-radius: 3px; border: 1px solid #1e293b;"
)


def _render_pampam_schematic(dual_pump: bool = False) -> QtGui.QPixmap:
    """Üçüncü taraf fotoğraf olmadan Shindei pampam akış mimarisini çizen özgün vektör şema."""
    pm = QtGui.QPixmap(720, 420)
    pm.fill(QtGui.QColor("#f8fafc"))
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)

    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.setBrush(QtGui.QColor("#1e293b"))
    p.drawRect(0, 0, 720, 44)
    p.setPen(QtGui.QColor("#f8fafc"))
    p.setFont(QtGui.QFont("Sans Serif", 11, QtGui.QFont.Weight.Bold))
    title = (
        "Shindei pampam Çift Pompa + PDA Akış Mimarisi"
        if dual_pump
        else "Shindei pampam Tek Pompa + UV-Vis Akış Mimarisi"
    )
    p.drawText(16, 28, title)

    boxes = [
        (36, 90, 120, 68, "Solvent Şişeleri", "A / B / Rinse", "#0284c7"),
        (196, 90, 120, 68, "Degasser", "uwu-Deg5", "#334155"),
        (356, 90, 130, 68, "Pompa Ünitesi", "Pump A + B" if dual_pump else "Pump A (LPGE)", "#0f766e"),
        (526, 90, 150, 68, "Oto-Örnekleyici", "uwu-AS1 (Enj.)", "#1c4e80"),
        (526, 230, 150, 68, "Kolon Fırını", "uwu-Ov1 + kalinka", "#b45309"),
        (356, 230, 130, 68, "Dedektör", "PDA (190-400 nm)" if dual_pump else "UV-Vis (Ch1)", "#7c3aed"),
        (196, 230, 120, 68, "Atık Şişesi", "Waste", "#475569"),
    ]
    p.setPen(QtGui.QPen(QtGui.QColor("#0f766e"), 3))
    p.drawLine(156, 124, 196, 124)
    p.drawLine(316, 124, 356, 124)
    p.drawLine(486, 124, 526, 124)
    p.drawLine(601, 158, 601, 230)
    p.drawLine(526, 264, 486, 264)
    p.drawLine(356, 264, 316, 264)

    for x, y, w, h, hdr, sub, col in boxes:
        p.setPen(QtGui.QPen(QtGui.QColor("#0f172a"), 1.5))
        p.setBrush(QtGui.QColor("#ffffff"))
        p.drawRoundedRect(x, y, w, h, 6, 6)
        p.setBrush(QtGui.QColor(col))
        p.drawRoundedRect(x, y, w, 24, 4, 4)
        p.setPen(QtGui.QColor("#ffffff"))
        p.setFont(QtGui.QFont("Sans Serif", 9, QtGui.QFont.Weight.Bold))
        p.drawText(x + 8, y + 16, hdr)
        p.setPen(QtGui.QColor("#1e293b"))
        p.setFont(QtGui.QFont("Sans Serif", 9))
        p.drawText(QtCore.QRect(x + 6, y + 28, w - 12, h - 32), QtCore.Qt.AlignmentFlag.AlignCenter, sub)

    p.setPen(QtGui.QColor("#475569"))
    p.setFont(QtGui.QFont("Sans Serif", 9))
    p.drawText(36, 360, "Özgün vektör mimari şeması — harici telifli fotoğraf kullanılmaz.")
    p.end()
    return pm


class _PurgeValveKnob(QtWidgets.QAbstractButton):
    """uwu-P1 ön panel sağındaki siyah döner Drain / Purge vanası."""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(34, 34)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Drain / Purge Vanası: Kapalı (dikey) = Kolona Akış | Açık (-110°) = Atığa Baypas")

    def sizeHint(self) -> QtCore.QSize:
        return QtCore.QSize(34, 34)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r = min(self.width(), self.height()) / 2.0 - 3.0

        # Dış halka (açıkken amber uyarı halkası)
        ring_col = QtGui.QColor("#f59e0b") if self.isChecked() else QtGui.QColor("#64748b")
        p.setPen(QtGui.QPen(ring_col, 2.2))
        p.setBrush(QtGui.QColor("#1e293b"))
        p.drawEllipse(QtCore.QPointF(cx, cy), r, r)

        # Vana kavrama kolu açısı
        p.save()
        p.translate(cx, cy)
        p.rotate(-110.0 if self.isChecked() else 0.0)
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#090d16"))
        p.drawRoundedRect(QtCore.QRectF(-3.0, -r + 2.0, 6.0, 2.0 * (r - 2.0)), 2.5, 2.5)
        p.setBrush(QtGui.QColor("#fbbf24" if self.isChecked() else "#38bdf8"))
        p.drawEllipse(QtCore.QPointF(0.0, -r + 5.0), 2.0, 2.0)
        p.restore()


class _SolventBottlesWidget(QtWidgets.QWidget):
    """Üst Solvent Tray içindeki canlı sıvı seviyeli 4 şişe (A, B, Rinse, Waste)."""

    bottleClicked = QtCore.Signal(str)

    def __init__(self, instrument: PampamInstrument, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.instrument = instrument
        self.setMinimumHeight(62)
        self.setMaximumHeight(68)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Şişelere tıklayarak ilgili hattı (daldır/çıkar) test edebilirsiniz.")

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        idx = int(4 * event.position().x() / max(1.0, self.width()))
        keys = ("A", "B", "R", "W")
        if 0 <= idx < 4:
            self.bottleClicked.emit(keys[idx])
        super().mousePressEvent(event)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QtGui.QColor("#e2e8f0"))

        specs = [
            ("A Tampon", self.instrument.bottle_a_ml, self.instrument.max_bottle_ml, QtGui.QColor("#38bdf8"), self.instrument.line_a_immersed),
            (f"B {self.instrument.organic_solvent}", self.instrument.bottle_b_ml, self.instrument.max_bottle_ml, QtGui.QColor("#818cf8"), self.instrument.line_b_immersed),
            ("İPA:Su", self.instrument.rinse_ml, self.instrument.max_rinse_ml, QtGui.QColor("#34d399"), self.instrument.rinse_lines_immersed),
            ("Atık", self.instrument.waste_ml, self.instrument.max_waste_ml, QtGui.QColor("#f59e0b"), True),
        ]
        slot_w = w / 4.0
        for idx, (lbl, vol, mx, col, immersed) in enumerate(specs):
            bx = idx * slot_w + (slot_w - 30.0) / 2.0
            by = 12.0
            bw, bh = 30.0, h - 26.0

            # Şişe boynu
            p.setPen(QtGui.QPen(QtGui.QColor("#475569"), 1.2))
            p.setBrush(QtGui.QColor("#f8fafc"))
            p.drawRoundedRect(QtCore.QRectF(bx + 8.0, by - 5.0, 14.0, 6.0), 1.5, 1.5)
            p.drawRoundedRect(QtCore.QRectF(bx, by, bw, bh), 4.0, 4.0)

            frac = max(0.0, min(1.0, vol / max(1.0, mx)))
            if idx == 3 and frac >= 0.9:
                col = QtGui.QColor("#ef4444")
            fill_h = (bh - 3.0) * frac
            if fill_h > 0.5:
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QtCore.QRectF(bx + 1.5, by + bh - 1.5 - fill_h, bw - 3.0, fill_h), 2.5, 2.5)

            # PTFE emiş borusu
            tube_end_y = by + bh - 4.0 if immersed else by + 4.0
            tube_col = QtGui.QColor("#0f172a") if immersed else QtGui.QColor("#dc2626")
            p.setPen(QtGui.QPen(tube_col, 1.5))
            p.drawLine(QtCore.QPointF(bx + 15.0, by - 9.0), QtCore.QPointF(bx + 15.0, tube_end_y))

            p.setPen(QtGui.QColor("#0f172a"))
            font = p.font()
            font.setPointSize(7)
            font.setBold(True)
            p.setFont(font)
            p.drawText(
                QtCore.QRectF(idx * slot_w, h - 14.0, slot_w, 14.0),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                f"{lbl}:{vol:.0f}",
            )


class _FlowPathCanvas(QtWidgets.QWidget):
    """Canlı pampam hidrolik akış yolu ve hareketli damlacık şeması."""

    def __init__(self, instrument: PampamInstrument, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.instrument = instrument
        self.faults = FaultConfig()
        self.is_running = False
        self.phase = 0.0
        self.setMinimumHeight(76)
        self.setMaximumHeight(82)

        self.anim_timer = QtCore.QTimer(self)
        self.anim_timer.setInterval(120)
        self.anim_timer.timeout.connect(self._tick)

    def sync_animation(self, faults: FaultConfig | None = None, is_running: bool = False) -> None:
        if faults is not None:
            self.faults = faults
        self.is_running = is_running
        flowing = self.instrument.cbm_power and self.instrument.pump_power and (self.instrument.pump_on or self.instrument.pump_purging)
        if flowing and self.isVisible():
            if not self.anim_timer.isActive():
                self.anim_timer.start()
        else:
            self.anim_timer.stop()
        self.update()

    def _tick(self) -> None:
        speed = 0.14 if (self.is_running or self.instrument.pump_purging) else 0.06
        self.phase = (self.phase + speed) % 1.0
        self.update()

    def showEvent(self, event: QtGui.QShowEvent) -> None:
        super().showEvent(event)
        self.sync_animation(self.faults, self.is_running)

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        self.anim_timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QtGui.QColor("#0b1320"))

        nodes = [
            ("A/B", "#38bdf8"),
            ("DGU", "#22c55e" if self.instrument.dgu_power else "#475569"),
            ("uwu-P1", "#0ea5e9" if self.instrument.pump_on and self.instrument.pump_power else "#475569"),
            ("uwu-AS1", "#f59e0b" if self.instrument.needle_pos != "HOME" else "#38bdf8"),
            ("uwu-Ov-Kolon", "#fb923c" if self.instrument.column_installed else "#ef4444"),
            (self.instrument.detector_type[:8], "#a855f7" if self.instrument.det_power else "#475569"),
            ("Atık", "#94a3b8"),
        ]
        n = len(nodes)
        xs = [24.0 + i * (w - 48.0) / (n - 1) for i in range(n)]
        cy = 34.0

        # Ana boru hattı
        bypass = self.instrument.purge_valve_open
        flowing = self.instrument.pump_power and (self.instrument.pump_on or self.instrument.pump_purging)
        for i in range(n - 1):
            active_seg = flowing and (not bypass or i < 2)
            col = QtGui.QColor("#38bdf8") if active_seg else QtGui.QColor("#334155")
            p.setPen(QtGui.QPen(col, 2.5))
            p.drawLine(QtCore.QPointF(xs[i], cy), QtCore.QPointF(xs[i + 1], cy))
            if active_seg:
                dot_x = xs[i] + self.phase * (xs[i + 1] - xs[i])
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(QtGui.QColor("#fbbf24" if self.faults.pump_air_bubble > 0 else "#e0f2fe"))
                p.drawEllipse(QtCore.QPointF(dot_x, cy), 3.0, 3.0)

        # Purge vana açıkken uwu-P1 -> Atık baypas hattı
        if bypass:
            p.setPen(QtGui.QPen(QtGui.QColor("#f59e0b"), 2.2, QtCore.Qt.PenStyle.DashLine))
            p.drawLine(QtCore.QPointF(xs[2], cy), QtCore.QPointF(xs[2], 60.0))
            p.drawLine(QtCore.QPointF(xs[2], 60.0), QtCore.QPointF(xs[-1], 60.0))
            p.drawLine(QtCore.QPointF(xs[-1], 60.0), QtCore.QPointF(xs[-1], cy))
            p.setPen(QtGui.QColor("#fbbf24"))
            font = p.font()
            font.setPointSize(7)
            p.setFont(font)
            p.drawText(QtCore.QRectF(xs[2], 58.0, xs[-1] - xs[2], 14.0), QtCore.Qt.AlignmentFlag.AlignCenter, "BAYPAS → ATIK (Vana Açık)")

        # Sızıntı damlaları (Leak fault)
        if self.faults.pre_column_leak_frac > 0.0 or self.faults.post_injector_leak_frac > 0.0:
            leak_x = xs[3] if self.faults.post_injector_leak_frac > 0.0 else xs[2]
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor("#ef4444"))
            p.drawEllipse(QtCore.QPointF(leak_x + 12.0, cy + 12.0 + 6.0 * self.phase), 3.0, 4.0)

        # Modül düğümleri
        font = p.font()
        font.setPointSize(7)
        font.setBold(True)
        p.setFont(font)
        for i, (label, col_hex) in enumerate(nodes):
            p.setPen(QtGui.QPen(QtGui.QColor("#0f172a"), 1.5))
            p.setBrush(QtGui.QColor(col_hex))
            p.drawEllipse(QtCore.QPointF(xs[i], cy), 9.0, 9.0)
            p.setPen(QtGui.QColor("#cbd5e1"))
            p.drawText(QtCore.QRectF(xs[i] - 26.0, 6.0, 52.0, 14.0), QtCore.Qt.AlignmentFlag.AlignCenter, label)


class _AutosamplerBayWidget(QtWidgets.QWidget):
    """uwu-AS1 alt kapı alanı: kapalı görünüm veya açılır renk kodlu Vial Rack seçici."""

    vialClicked = QtCore.Signal(int)
    rackSeatedToggled = QtCore.Signal(bool)

    def __init__(self, instrument: PampamInstrument, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.instrument = instrument
        self.vials: list[VialSample] = []
        self._vial_buttons: list[QtWidgets.QPushButton] = []

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.closed_plate = QtWidgets.QFrame()
        self.closed_plate.setStyleSheet(
            "QFrame { background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 3px; }"
        )
        cp_lay = QtWidgets.QHBoxLayout(self.closed_plate)
        cp_lay.setContentsMargins(8, 6, 8, 6)
        self.closed_lbl = QtWidgets.QLabel("uwu-AS1 Alt Kapı: KAPALI\nAktif Vial #1 • İğne: HOME")
        self.closed_lbl.setStyleSheet("color: #334155; font-size: 10px; font-weight: 600; border: none;")
        self.closed_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        cp_lay.addWidget(self.closed_lbl)
        lay.addWidget(self.closed_plate)

        self.open_panel = QtWidgets.QFrame()
        self.open_panel.setStyleSheet(
            "QFrame { background: #1e293b; border: 1px solid #475569; border-radius: 4px; }"
        )
        op_lay = QtWidgets.QVBoxLayout(self.open_panel)
        op_lay.setContentsMargins(6, 5, 6, 5)
        op_lay.setSpacing(4)

        top_row = QtWidgets.QHBoxLayout()
        self.chk_rack_seated = QtWidgets.QCheckBox("Tabla Oturmuş")
        self.chk_rack_seated.setChecked(True)
        self.chk_rack_seated.setStyleSheet("color: #e2e8f0; font-size: 10px;")
        self.chk_rack_seated.toggled.connect(self.rackSeatedToggled.emit)
        top_row.addWidget(self.chk_rack_seated)
        op_lay.addLayout(top_row)

        self.grid_widget = QtWidgets.QWidget()
        self.grid_lay = QtWidgets.QGridLayout(self.grid_widget)
        self.grid_lay.setContentsMargins(0, 0, 0, 0)
        self.grid_lay.setSpacing(3)
        op_lay.addWidget(self.grid_widget)
        self.open_panel.setVisible(False)
        lay.addWidget(self.open_panel)

    def set_door_open(self, is_open: bool) -> None:
        self.closed_plate.setVisible(not is_open)
        self.open_panel.setVisible(is_open)

    def update_status_text(self) -> None:
        self.closed_lbl.setText(
            f"uwu-AS1 Alt Kapı: {'AÇIK (KİLİT)' if self.instrument.sil_door_open else 'KAPALI'}\n"
            f"Vial #{self.instrument.active_vial} • İğne: {self.instrument.needle_pos}"
        )
        self._highlight_active_vial()

    def set_vials(self, vials: list[VialSample]) -> None:
        self.vials = list(vials)
        while self.grid_lay.count():
            item = self.grid_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._vial_buttons = []

        for idx, vial in enumerate(self.vials[:12]):
            btn = QtWidgets.QPushButton(f"#{vial.vial_num}")
            btn.setToolTip(f"#{vial.vial_num} {vial.name} ({vial.sample_type})")
            btn.setProperty("vial_num", vial.vial_num)
            btn.setProperty("sample_type", vial.sample_type)
            btn.clicked.connect(lambda _chk=False, vn=vial.vial_num: self.vialClicked.emit(vn))
            self._vial_buttons.append(btn)
            self.grid_lay.addWidget(btn, idx // 4, idx % 4)
        self._highlight_active_vial()

    def _highlight_active_vial(self) -> None:
        for btn in self._vial_buttons:
            vn = int(btn.property("vial_num"))
            st = str(btn.property("sample_type"))
            is_active = vn == self.instrument.active_vial
            if st == "Blank":
                bg = "#64748b"
            elif st == "Standard":
                bg = "#0284c7"
            else:
                bg = "#16a34a"
            border = "2px solid #facc15" if is_active else "1px solid #0f172a"
            btn.setStyleSheet(
                f"background: {bg}; color: #ffffff; font-weight: 700; font-size: 10px; "
                f"padding: 2px 4px; border: {border}; border-radius: 3px;"
            )


class _OvenInteriorWidget(QtWidgets.QWidget):
    """uwu-Ov1 dikey fırın kapağı ve açılır Ön Isıtma Bloğu + Kolon yuvası."""

    columnInstalledToggled = QtCore.Signal(bool)
    columnPresetSelected = QtCore.Signal(str)
    columnLibraryRequested = QtCore.Signal()

    def __init__(self, instrument: PampamInstrument, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.instrument = instrument

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        self.closed_plate = QtWidgets.QFrame()
        self.closed_plate.setStyleSheet(
            "QFrame { background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 3px; }"
        )
        cp = QtWidgets.QVBoxLayout(self.closed_plate)
        cp.setContentsMargins(8, 6, 8, 6)
        self.closed_lbl = QtWidgets.QLabel("uwu-Ov1 Kapak: KAPALI\nÖn Isıtma + Dikey Kolon ↑")
        self.closed_lbl.setStyleSheet("color: #334155; font-size: 10px; font-weight: 600; border: none;")
        self.closed_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.leak_lbl = QtWidgets.QLabel("● Sızıntı Sensörü: TEMİZ")
        self.leak_lbl.setStyleSheet("color: #15803d; font-size: 10px; font-weight: 700; border: none;")
        cp.addWidget(self.closed_lbl)
        cp.addWidget(self.leak_lbl)
        lay.addWidget(self.closed_plate)

        self.open_panel = QtWidgets.QFrame()
        self.open_panel.setStyleSheet(
            "QFrame { background: #1e293b; border: 1px solid #d97706; border-radius: 4px; }"
        )
        op = QtWidgets.QVBoxLayout(self.open_panel)
        op.setContentsMargins(6, 5, 6, 5)
        op.setSpacing(4)

        self.chk_col_installed = QtWidgets.QCheckBox("Kolon Takılı (↑ Aşağıdan Yukarı Akış)")
        self.chk_col_installed.setChecked(True)
        self.chk_col_installed.setStyleSheet("color: #fef3c7; font-size: 10px;")
        self.chk_col_installed.toggled.connect(self.columnInstalledToggled.emit)
        op.addWidget(self.chk_col_installed)

        self.col_combo = QtWidgets.QComboBox()
        self.col_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.col_combo.setMinimumContentsLength(10)
        self.col_combo.addItems(list(COLUMN_PRESETS.keys()))
        self.col_combo.currentTextChanged.connect(self.columnPresetSelected.emit)
        op.addWidget(self.col_combo)

        btn_col_lib = QtWidgets.QPushButton("Kolon Repertuvarı / Ekle...")
        btn_col_lib.clicked.connect(self.columnLibraryRequested.emit)
        op.addWidget(btn_col_lib)

        lbl_pre = QtWidgets.QLabel("Üst Ön-Isıtma Bloğu → Dikey Kartuş → Dedektör")
        lbl_pre.setStyleSheet("color: #fcd34d; font-size: 9px; border: none;")
        lbl_pre.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        op.addWidget(lbl_pre)

        self.open_panel.setVisible(False)
        lay.addWidget(self.open_panel)

    def set_door_open(self, is_open: bool) -> None:
        self.closed_plate.setVisible(not is_open)
        self.open_panel.setVisible(is_open)

    def refresh_column_choices(self, active_col: str) -> None:
        self.col_combo.blockSignals(True)
        self.col_combo.clear()
        self.col_combo.addItems(list(COLUMN_PRESETS.keys()))
        if active_col in COLUMN_PRESETS:
            self.col_combo.setCurrentText(active_col)
        self.col_combo.blockSignals(False)

    def refresh(self) -> None:
        eff_t = self.instrument.effective_oven_temp_c()
        col_txt = "Takılı" if self.instrument.column_installed else "YOK!"
        self.closed_lbl.setText(
            f"uwu-Ov1 Kapak: {'AÇIK' if self.instrument.oven_door_open else 'KAPALI'} | Etkin T: {eff_t:.1f} °C\n"
            f"Kolon: {col_txt} ({self.instrument.column_name[:20]})"
        )
        if self.instrument.leak_detected:
            self.leak_lbl.setText("● Sızıntı Sensörü: ALARM!")
            self.leak_lbl.setStyleSheet("color: #dc2626; font-size: 10px; font-weight: 700; border: none;")
        else:
            self.leak_lbl.setText("● Sızıntı Sensörü: TEMİZ")
            self.leak_lbl.setStyleSheet("color: #15803d; font-size: 10px; font-weight: 700; border: none;")


def _pampam_module(
    title: str, module_code: str, power_checked: bool = True
) -> tuple[QtWidgets.QFrame, QtWidgets.QVBoxLayout, QtWidgets.QPushButton]:
    """Tek Pompa Şeması tasarımına sadık koyu kontrol + açık gövde + yeşil şeritli pampam modül çerçevesi."""
    frame = QtWidgets.QFrame()
    frame.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
    frame.setStyleSheet(
        "QFrame#PromModule { background: #f1f5f9; border: 1px solid #94a3b8; border-radius: 4px; }"
    )
    frame.setObjectName("PromModule")

    outer = QtWidgets.QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 5)
    outer.setSpacing(4)

    header = QtWidgets.QFrame()
    header.setStyleSheet(
        "background: #181c24; border-bottom: 2px solid #84cc16; border-top-left-radius: 3px; border-top-right-radius: 3px;"
    )
    hl = QtWidgets.QHBoxLayout(header)
    hl.setContentsMargins(6, 3, 6, 3)
    hl.setSpacing(4)

    lbl_code = QtWidgets.QLabel(module_code)
    lbl_code.setStyleSheet("color: #f8fafc; font-weight: 700; font-size: 10px; border: none;")
    lbl_title = QtWidgets.QLabel(title)
    lbl_title.setStyleSheet("color: #94a3b8; font-size: 9px; border: none;")
    lbl_title.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)

    btn_pwr = QtWidgets.QPushButton("PWR")
    btn_pwr.setCheckable(True)
    btn_pwr.setChecked(power_checked)
    btn_pwr.setStyleSheet(
        "QPushButton { background: #334155; color: #94a3b8; font-size: 9px; font-weight: 700; padding: 1px 5px; border-radius: 3px; }"
        "QPushButton:checked { background: #16a34a; color: #ffffff; }"
    )

    hl.addWidget(lbl_code)
    hl.addWidget(lbl_title, 1)
    hl.addWidget(btn_pwr)
    outer.addWidget(header)

    body = QtWidgets.QVBoxLayout()
    body.setContentsMargins(6, 2, 6, 0)
    body.setSpacing(4)
    outer.addLayout(body)
    return frame, body, btn_pwr


def _vfd(text: str) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(text)
    lbl.setStyleSheet(_VFD_ON_STYLE)
    lbl.setWordWrap(True)
    lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
    return lbl


class VirtualInstrumentWidget(QtWidgets.QWidget):
    """Shindei pampam donanım mimarisi referanslı interaktif pampam uwu-S1 Sanal Cihazı."""

    parametersChanged = QtCore.Signal()
    vialSelected = QtCore.Signal(int)
    columnChanged = QtCore.Signal(str)
    columnLibraryRequested = QtCore.Signal()
    lampToggled = QtCore.Signal(bool)
    ovenToggled = QtCore.Signal(bool)
    autoZeroRequested = QtCore.Signal()
    pumpPurgeRequested = QtCore.Signal()
    injectRequested = QtCore.Signal()
    logMessage = QtCore.Signal(str)

    def __init__(
        self,
        instrument: PampamInstrument | None = None,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.instrument = instrument or PampamInstrument()
        self.current_state = self.instrument.active_state
        self._build_ui()

    # HardwareRackWidget uyumluluk özellikleri
    @property
    def pump_on(self) -> bool:
        return self.instrument.pump_on

    @pump_on.setter
    def pump_on(self, val: bool) -> None:
        self.instrument.pump_on = bool(val)

    @property
    def purging(self) -> bool:
        return self.instrument.pump_purging

    @purging.setter
    def purging(self, val: bool) -> None:
        self.instrument.pump_purging = bool(val)

    @property
    def purge_valve_open(self) -> bool:
        return self.instrument.purge_valve_open

    @purge_valve_open.setter
    def purge_valve_open(self, val: bool) -> None:
        self.instrument.purge_valve_open = bool(val)

    @property
    def system_protect(self) -> bool:
        return self.instrument.system_protect

    @system_protect.setter
    def system_protect(self, val: bool) -> None:
        self.instrument.system_protect = bool(val)

    @property
    def volatile_buffer(self) -> bool:
        return self.instrument.volatile_buffer

    @volatile_buffer.setter
    def volatile_buffer(self, val: bool) -> None:
        self.instrument.volatile_buffer = bool(val)

    @property
    def organic_solvent(self) -> str:
        return self.instrument.organic_solvent

    @organic_solvent.setter
    def organic_solvent(self, val: str) -> None:
        self.instrument.organic_solvent = str(val)

    @property
    def detector_type(self) -> str:
        return self.instrument.detector_type

    @detector_type.setter
    def detector_type(self, val: str) -> None:
        self.instrument.detector_type = str(val)

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(5)

        title_row = QtWidgets.QHBoxLayout()
        hdr = QtWidgets.QLabel("Shindei pampam uwu-S1 — Fiziksel Dijital İkiz")
        hdr.setStyleSheet("font-weight: 700; font-size: 12px; color: #0f172a;")
        hdr.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        title_row.addWidget(hdr, 1)

        self.btn_ref_photos = QtWidgets.QPushButton("Referans Şemalar")
        self.btn_ref_photos.setToolTip("Shindei pampam donanım akış şemalarını açar")
        self.btn_ref_photos.clicked.connect(self._show_reference_images)
        title_row.addWidget(self.btn_ref_photos)
        root.addLayout(title_row)

        # --- Çift Dikey Kule (Tek Pompa Şeması yerleşimi) ---
        towers = QtWidgets.QHBoxLayout()
        towers.setSpacing(6)
        left_col = QtWidgets.QVBoxLayout()
        left_col.setSpacing(5)
        right_col = QtWidgets.QVBoxLayout()
        right_col.setSpacing(5)

        # 1) SOLVENT TRAY
        f_tray, l_tray, _ = _pampam_module("Rezervuar & Şişeler", "Solvent Tray")
        self.bottles_widget = _SolventBottlesWidget(self.instrument)
        self.bottles_widget.bottleClicked.connect(self._on_bottle_clicked)
        l_tray.addWidget(self.bottles_widget)

        tray_ctrl = QtWidgets.QHBoxLayout()
        self.organic_combo = QtWidgets.QComboBox()
        self.organic_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.organic_combo.setMinimumContentsLength(5)
        self.organic_combo.addItems(["ACN", "MeOH"])
        self.organic_combo.currentTextChanged.connect(self._on_organic_changed)
        self.volatile_chk = QtWidgets.QCheckBox("Uçucu Tampon")
        self.volatile_chk.setChecked(True)
        self.volatile_chk.toggled.connect(self._on_volatile_toggled)
        self.btn_refill = QtWidgets.QPushButton("Doldur")
        self.btn_refill.clicked.connect(self._on_refill_clicked)
        tray_ctrl.addWidget(self.organic_combo)
        tray_ctrl.addWidget(self.volatile_chk)
        tray_ctrl.addWidget(self.btn_refill)
        l_tray.addLayout(tray_ctrl)
        left_col.addWidget(f_tray)

        # 2) uwu-Deg5 DEGASSER
        f_dgu, l_dgu, self.btn_dgu_pwr = _pampam_module("Degasser", "uwu-Deg5")
        self.btn_dgu_pwr.toggled.connect(lambda c: self._set_module_power("dgu_power", c))
        self.dgu_lcd = _vfd("POWER: ON | VAC: 3.8 kPa | 5-CH")
        l_dgu.addWidget(self.dgu_lcd)
        left_col.addWidget(f_dgu)

        # 3) uwu-P1 POMPA + DÖNER PURGE VANASI
        f_pump, l_pump, self.btn_pump_pwr = _pampam_module("Solvent Pompası", "uwu-P1")
        self.btn_pump_pwr.toggled.connect(lambda c: self._set_module_power("pump_power", c))

        pump_top = QtWidgets.QHBoxLayout()
        self.pump_lcd = _vfd("FLOW: 1.000 mL/min  B: 35.0%\nPRESS: 7.42 MPa (P.MAX 40.0)")
        pump_top.addWidget(self.pump_lcd, 1)

        valve_col = QtWidgets.QVBoxLayout()
        self.btn_valve = _PurgeValveKnob()
        self.btn_valve.toggled.connect(self._on_valve_toggled)
        v_lbl = QtWidgets.QLabel("Vana")
        v_lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        v_lbl.setStyleSheet("font-size: 9px; color: #334155;")
        valve_col.addWidget(self.btn_valve)
        valve_col.addWidget(v_lbl)
        pump_top.addLayout(valve_col)
        l_pump.addLayout(pump_top)

        p_btns = QtWidgets.QHBoxLayout()
        self.btn_pump = QtWidgets.QPushButton("PUMP: ON")
        self.btn_pump.setCheckable(True)
        self.btn_pump.setChecked(True)
        self.btn_pump.toggled.connect(self._on_pump_toggled)

        self.btn_purge = QtWidgets.QPushButton("PURGE: OFF")
        self.btn_purge.setCheckable(True)
        self.btn_purge.toggled.connect(self._on_purge_toggled)

        self.btn_protect = QtWidgets.QPushButton("PROT: OFF")
        self.btn_protect.setCheckable(True)
        self.btn_protect.toggled.connect(self._on_protect_toggled)

        p_btns.addWidget(self.btn_pump)
        p_btns.addWidget(self.btn_purge)
        p_btns.addWidget(self.btn_protect)
        l_pump.addLayout(p_btns)

        self.btn_quick_pump_purge = QtWidgets.QPushButton("Hızlı Pompa Purge (10 mL)")
        self.btn_quick_pump_purge.clicked.connect(self.pumpPurgeRequested.emit)
        l_pump.addWidget(self.btn_quick_pump_purge)
        left_col.addWidget(f_pump)

        # 4) uwu-AS1 OTO-ÖRNEKLEYİCİ
        f_sil, l_sil, self.btn_sil_pwr = _pampam_module("Oto-Örnekleyici", "uwu-AS1")
        self.btn_sil_pwr.toggled.connect(lambda c: self._set_module_power("sil_power", c))
        self.sil_lcd = _vfd("COOLER: 15.0 °C | Rack 70v\nVIAL: #1 | INJ: 10.0 µL")
        l_sil.addWidget(self.sil_lcd)

        sil_btns = QtWidgets.QHBoxLayout()
        self.btn_rinse = QtWidgets.QPushButton("Rinse")
        self.btn_rinse.clicked.connect(self._on_rinse_clicked)
        self.btn_sil_purge = QtWidgets.QPushButton("AS Purge")
        self.btn_sil_purge.clicked.connect(self._on_sil_purge_clicked)
        self.btn_inject = QtWidgets.QPushButton("Enjeksiyon")
        self.btn_inject.clicked.connect(self.injectRequested.emit)
        self.btn_sil_door = QtWidgets.QPushButton("Kapı Aç")
        self.btn_sil_door.setCheckable(True)
        self.btn_sil_door.toggled.connect(self._on_sil_door_toggled)
        sil_btns.addWidget(self.btn_rinse)
        sil_btns.addWidget(self.btn_sil_purge)
        sil_btns.addWidget(self.btn_inject)
        sil_btns.addWidget(self.btn_sil_door)
        l_sil.addLayout(sil_btns)

        self.sil_bay = _AutosamplerBayWidget(self.instrument)
        self.sil_bay.vialClicked.connect(self._on_bay_vial_clicked)
        self.sil_bay.rackSeatedToggled.connect(self._on_rack_seated_toggled)
        l_sil.addWidget(self.sil_bay)
        left_col.addWidget(f_sil)
        left_col.addStretch(1)

        # 5) uwu-Ctl SİSTEM KONTROLCÜ
        f_cbm, l_cbm, self.btn_cbm_pwr = _pampam_module("Sistem Kontrolcü", "uwu-Ctl")
        self.btn_cbm_pwr.toggled.connect(lambda c: self._set_module_power("cbm_power", c))

        cbm_top = QtWidgets.QHBoxLayout()
        self.led_badge = QtWidgets.QLabel("● READY")
        self.led_badge.setStyleSheet("color: #16a34a; font-weight: 700; font-size: 11px; border: none;")
        cbm_top.addWidget(self.led_badge)
        cbm_top.addStretch(1)
        self.btn_power_all = QtWidgets.QPushButton("Tüm Güç: ON")
        self.btn_power_all.setCheckable(True)
        self.btn_power_all.setChecked(True)
        self.btn_power_all.toggled.connect(self._on_power_all_toggled)
        self.btn_clear_err = QtWidgets.QPushButton("[CE]")
        self.btn_clear_err.setToolTip("Cihaz hatasını temizle")
        self.btn_clear_err.clicked.connect(self._on_clear_error)
        cbm_top.addWidget(self.btn_power_all)
        cbm_top.addWidget(self.btn_clear_err)
        l_cbm.addLayout(cbm_top)

        self.cbm_lcd = _vfd("LINK: Fiber + LAN (5001)\nMSG: Sistem analize hazır.")
        l_cbm.addWidget(self.cbm_lcd)
        right_col.addWidget(f_cbm)

        # 6) MODÜLER DEDEKTÖR YUVASI
        f_det, l_det, self.btn_det_pwr = _pampam_module("Dedektör Yuvası", "uwu-UV")
        self.btn_det_pwr.toggled.connect(lambda c: self._set_module_power("det_power", c))
        det_row = QtWidgets.QHBoxLayout()
        det_row.addWidget(QtWidgets.QLabel("Modül:"))
        self.detector_combo = QtWidgets.QComboBox()
        self.detector_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.detector_combo.setMinimumContentsLength(9)
        self.detector_combo.addItems(["uwu-UV", "uwu-PDA", "uwu-FL", "uwu-RI", "uwu-MS1", "uwu-MS3"])
        self.detector_combo.currentTextChanged.connect(self._on_detector_changed)
        det_row.addWidget(self.detector_combo, 1)
        l_det.addLayout(det_row)

        self.det_lcd = _vfd("uwu-UV | D2: ON | 254 nm\nSIG: 0.000 mAU | CELL: 40°C")
        l_det.addWidget(self.det_lcd)

        det_btns = QtWidgets.QHBoxLayout()
        self.btn_lamp = QtWidgets.QPushButton("Lamba: ON")
        self.btn_lamp.setCheckable(True)
        self.btn_lamp.setChecked(True)
        self.btn_lamp.toggled.connect(self._on_lamp_toggled)
        self.btn_auto_zero = QtWidgets.QPushButton("Auto Zero")
        self.btn_auto_zero.clicked.connect(self.autoZeroRequested.emit)
        det_btns.addWidget(self.btn_lamp)
        det_btns.addWidget(self.btn_auto_zero)
        l_det.addLayout(det_btns)
        right_col.addWidget(f_det)

        # 7) uwu-Ov1 KOLON FIRINI
        f_oven, l_oven, self.btn_oven_pwr = _pampam_module("Kolon Fırını", "uwu-Ov1")
        self.btn_oven_pwr.toggled.connect(lambda c: self._set_module_power("oven_power", c))
        self.oven_lcd = _vfd("SET: 40.0 °C | ACT: 40.0 °C\nT.MAX: 85 °C | LEAK: OK")
        l_oven.addWidget(self.oven_lcd)

        oven_btns = QtWidgets.QHBoxLayout()
        self.btn_oven_on = QtWidgets.QPushButton("Fırın: ON")
        self.btn_oven_on.setCheckable(True)
        self.btn_oven_on.setChecked(True)
        self.btn_oven_on.toggled.connect(self._on_oven_toggled)
        self.btn_oven_door = QtWidgets.QPushButton("Fırın Kapısı Aç")
        self.btn_oven_door.setCheckable(True)
        self.btn_oven_door.toggled.connect(self._on_oven_door_toggled)
        oven_btns.addWidget(self.btn_oven_on)
        oven_btns.addWidget(self.btn_oven_door)
        l_oven.addLayout(oven_btns)

        self.oven_bay = _OvenInteriorWidget(self.instrument)
        self.oven_bay.columnInstalledToggled.connect(self._on_col_installed_toggled)
        self.oven_bay.columnPresetSelected.connect(self._on_col_preset_selected)
        self.oven_bay.columnLibraryRequested.connect(self.columnLibraryRequested.emit)
        l_oven.addWidget(self.oven_bay)
        right_col.addWidget(f_oven)
        right_col.addStretch(1)

        towers.addLayout(left_col, 1)
        towers.addLayout(right_col, 1)
        root.addLayout(towers)

        # --- Alt Şema: Canlı Hidrolik Akış & Hazırlık Kontrol Listesi ---
        self.flow_canvas = _FlowPathCanvas(self.instrument)
        root.addWidget(self.flow_canvas)

        self.checklist_lbl = QtWidgets.QLabel("")
        self.checklist_lbl.setStyleSheet(
            "background: #e2e8f0; color: #0f172a; font-size: 10px; padding: 4px 6px; border-radius: 3px;"
        )
        self.checklist_lbl.setWordWrap(True)
        self.checklist_lbl.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        root.addWidget(self.checklist_lbl)
        self._refresh_checklist()

    # ------------------------------------------------------------------ Dahili Olaylar
    def _set_module_power(self, attr: str, on: bool) -> None:
        setattr(self.instrument, attr, on)
        if attr == "cbm_power":
            self.instrument.pc_connected = on
        self.btn_power_all.blockSignals(True)
        all_on = self.instrument.all_modules_powered()
        self.btn_power_all.setChecked(all_on)
        self.btn_power_all.setText("Tüm Güç: ON" if all_on else "Tüm Güç: OFF")
        self.btn_power_all.blockSignals(False)
        self.parametersChanged.emit()

    def _on_power_all_toggled(self, checked: bool) -> None:
        self.instrument.power_all(checked)
        self.btn_power_all.setText("Tüm Güç: ON" if checked else "Tüm Güç: OFF")
        for b in (
            self.btn_dgu_pwr,
            self.btn_pump_pwr,
            self.btn_sil_pwr,
            self.btn_cbm_pwr,
            self.btn_det_pwr,
            self.btn_oven_pwr,
        ):
            b.blockSignals(True)
            b.setChecked(checked)
            b.blockSignals(False)
        self.logMessage.emit(self.instrument.last_message)
        self.parametersChanged.emit()

    def _on_bottle_clicked(self, key: str) -> None:
        if key == "A":
            self.instrument.line_a_immersed = not self.instrument.line_a_immersed
            st = "daldırıldı" if self.instrument.line_a_immersed else "SU DIŞINA ÇIKARILDI"
            self.logMessage.emit(f"Solvent A emiş hattı {st}.")
        elif key == "B":
            self.instrument.line_b_immersed = not self.instrument.line_b_immersed
            st = "daldırıldı" if self.instrument.line_b_immersed else "SU DIŞINA ÇIKARILDI"
            self.logMessage.emit(f"Solvent B emiş hattı {st}.")
        elif key == "R":
            self.instrument.rinse_lines_immersed = not self.instrument.rinse_lines_immersed
            st = "daldırıldı" if self.instrument.rinse_lines_immersed else "SU DIŞINA ÇIKARILDI"
            self.logMessage.emit(f"Rinse şişesi boruları {st}.")
        elif key == "W":
            self.instrument.waste_ml = 0.0
            self.logMessage.emit("Atık kabı (Waste) boşaltıldı (0 mL).")
        self.bottles_widget.update()
        self.parametersChanged.emit()

    def _on_refill_clicked(self) -> None:
        self.instrument.refill_bottles()
        self.bottles_widget.update()
        self.logMessage.emit(self.instrument.last_message)
        self.parametersChanged.emit()

    def _on_organic_changed(self, text: str) -> None:
        self.instrument.organic_solvent = text
        self.bottles_widget.update()
        self.parametersChanged.emit()

    def _on_volatile_toggled(self, checked: bool) -> None:
        self.instrument.volatile_buffer = checked
        self.parametersChanged.emit()

    def _on_pump_toggled(self, checked: bool) -> None:
        self.instrument.pump_on = checked
        self.btn_pump.setText("PUMP: ON" if checked else "PUMP: OFF")
        self.parametersChanged.emit()

    def _on_purge_toggled(self, checked: bool) -> None:
        self.instrument.pump_purging = checked
        self.btn_purge.setText("PURGE: ON" if checked else "PURGE: OFF")
        self.parametersChanged.emit()

    def _on_protect_toggled(self, checked: bool) -> None:
        self.instrument.system_protect = checked
        self.btn_protect.setText("PROT: ON" if checked else "PROT: OFF")
        self.parametersChanged.emit()

    def _on_valve_toggled(self, checked: bool) -> None:
        self.instrument.purge_valve_open = checked
        self.logMessage.emit(
            "uwu-P1 Purge vanası AÇILDI (atığa baypas)." if checked else "uwu-P1 Purge vanası KAPATILDI (kolona akış)."
        )
        self.parametersChanged.emit()

    def _on_rinse_clicked(self) -> None:
        if not self.instrument.sil_power:
            self.logMessage.emit("uwu-AS1 kapalı — Rinse yapılamadı.")
            return
        self.instrument.rinse_ml = round(max(0.0, self.instrument.rinse_ml - 0.5), 2)
        self.instrument.waste_ml = round(self.instrument.waste_ml + 0.5, 2)
        self.instrument.needle_pos = "RINSE_PORT"
        self.sil_bay.update_status_text()
        self.bottles_widget.update()
        self.logMessage.emit("uwu-AS1: İğne yıkama (500 µL İPA:Su) tamam.")

    def _on_sil_purge_clicked(self) -> None:
        ok, msg = self.instrument.perform_autosampler_purge()
        self.sil_bay.update_status_text()
        self.bottles_widget.update()
        self.logMessage.emit(msg)
        if ok:
            self.parametersChanged.emit()

    def _on_sil_door_toggled(self, checked: bool) -> None:
        self.instrument.sil_door_open = checked
        self.btn_sil_door.setText("Kapıyı Kapat" if checked else "Kapı Aç")
        self.sil_bay.set_door_open(checked)
        self.sil_bay.update_status_text()
        self.logMessage.emit(
            "uwu-AS1 kapısı AÇILDI (Enjeksiyon kilidi devrede)." if checked else "uwu-AS1 kapısı kapatıldı."
        )
        self.parametersChanged.emit()

    def _on_bay_vial_clicked(self, vial_num: int) -> None:
        self.instrument.active_vial = vial_num
        self.sil_bay.update_status_text()
        self.vialSelected.emit(vial_num)

    def _on_rack_seated_toggled(self, seated: bool) -> None:
        self.instrument.rack_seated = seated
        self.logMessage.emit("uwu-AS1 Vial Tablası yerine oturtuldu." if seated else "UYARI: uwu-AS1 Vial Tablası çıkarıldı!")
        self.parametersChanged.emit()

    def _on_detector_changed(self, text: str) -> None:
        self.instrument.detector_type = text
        self.parametersChanged.emit()

    def _on_lamp_toggled(self, checked: bool) -> None:
        self.instrument.lamp_on = checked
        self.btn_lamp.setText("Lamba: ON" if checked else "Lamba: OFF")
        self.lampToggled.emit(checked)

    def _on_oven_toggled(self, checked: bool) -> None:
        self.instrument.oven_on = checked
        self.btn_oven_on.setText("Fırın: ON" if checked else "Fırın: OFF")
        self.ovenToggled.emit(checked)

    def _on_oven_door_toggled(self, checked: bool) -> None:
        self.instrument.oven_door_open = checked
        self.btn_oven_door.setText("Fırın Kapısını Kapat" if checked else "Fırın Kapısı Aç")
        self.oven_bay.set_door_open(checked)
        self.oven_bay.refresh()
        self.logMessage.emit(
            "uwu-Ov1 fırın kapısı AÇILDI (kolon sıcaklığı düştü)." if checked else "uwu-Ov1 fırın kapısı kapatıldı."
        )
        self.parametersChanged.emit()

    def _on_col_installed_toggled(self, installed: bool) -> None:
        self.instrument.column_installed = installed
        self.oven_bay.refresh()
        self.logMessage.emit("uwu-Ov1: Kolon takıldı (↑ akış)." if installed else "UYARI: uwu-Ov1 içinden kolon çıkarıldı!")
        self.parametersChanged.emit()

    def _on_col_preset_selected(self, col_name: str) -> None:
        self.instrument.column_name = col_name
        self.oven_bay.refresh()
        self.columnChanged.emit(col_name)

    def _on_clear_error(self) -> None:
        if self.instrument.pump_purging and not self.instrument.purge_valve_open:
            self.instrument.pump_purging = False
            self.btn_purge.blockSignals(True)
            self.btn_purge.setChecked(False)
            self.btn_purge.setText("PURGE: OFF")
            self.btn_purge.blockSignals(False)
        self.instrument.last_message = "Hata temizlendi [CE]."
        self.parametersChanged.emit()

    def _show_reference_images(self) -> None:
        """Özgün vektör çizimli Shindei pampam donanım akış şemalarını gösterir."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Shindei pampam — Donanım Akış Mimarisi")
        dlg.resize(780, 500)
        lay = QtWidgets.QVBoxLayout(dlg)
        tabs = QtWidgets.QTabWidget()
        for dual, title in ((False, "Tek Pompa + UV-Vis Akış Şeması"), (True, "Çift Pompa + PDA Akış Şeması")):
            lbl = QtWidgets.QLabel()
            lbl.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            lbl.setPixmap(_render_pampam_schematic(dual_pump=dual))
            tabs.addTab(lbl, title)
        lay.addWidget(tabs)
        dlg.exec()

    # ------------------------------------------------------------------ Dış Senkronizasyon API'si
    def sync_vials(self, vials: list[VialSample]) -> None:
        self.sil_bay.set_vials(vials)

    def sync_column(self, col_name: str) -> None:
        self.instrument.column_name = col_name
        self.oven_bay.refresh_column_choices(col_name)
        self.oven_bay.refresh()

    def refresh_column_choices(self, active_col: str) -> None:
        self.oven_bay.refresh_column_choices(active_col)
        self.oven_bay.refresh()

    def sync_lamp(self, lamp_str: str) -> None:
        is_on = lamp_str.upper() != "OFF"
        self.instrument.lamp_on = is_on
        self.btn_lamp.blockSignals(True)
        self.btn_lamp.setChecked(is_on)
        self.btn_lamp.setText("Lamba: ON" if is_on else "Lamba: OFF")
        self.btn_lamp.blockSignals(False)

    def sync_oven(self, enabled: bool) -> None:
        self.instrument.oven_on = enabled
        self.btn_oven_on.blockSignals(True)
        self.btn_oven_on.setChecked(enabled)
        self.btn_oven_on.setText("Fırın: ON" if enabled else "Fırın: OFF")
        self.btn_oven_on.blockSignals(False)
        self.oven_bay.refresh()

    def _refresh_checklist(self) -> None:
        items = self.instrument.startup_checklist()
        parts = [f"{'✓' if ok else '✗'} {name}" for name, ok, _det in items]
        done_cnt = sum(1 for _n, ok, _d in items if ok)
        self.checklist_lbl.setText(f"Hazırlık ({done_cnt}/{len(items)}): " + " | ".join(parts))

    def update_readouts(
        self,
        method: MethodFile,
        pressure_mpa: float,
        eff_flow: float,
        inj_vol_ul: float,
        status_code: str,
        message: str | None,
        active_vial: int | None = None,
        current_signal: float = 0.0,
        signal_unit: str = "mAU",
        faults: FaultConfig | None = None,
        is_running: bool = False,
    ) -> None:
        inst = self.instrument
        inst.flow_ml_min = eff_flow
        inst.b_conc = method.pump.b_conc
        inst.pressure_mpa = pressure_mpa
        inst.p_max_mpa = method.pump.p_max_mpa
        inst.inj_vol_ul = inj_vol_ul
        inst.set_temp_c = method.oven.temp_c
        inst.actual_temp_c = inst.effective_oven_temp_c()
        inst.max_temp_c = method.oven.max_temp_c
        inst.rack_type = method.autosampler.rack_type
        inst.cooler_temp_c = method.autosampler.cooler_temp_c
        if active_vial is not None:
            inst.active_vial = active_vial
        det = method.detectors[0]
        inst.wavelength_nm = det.wavelength_ch1_nm
        inst.current_signal = current_signal
        inst.signal_unit = signal_unit

        # VFD Açık/Kapalı görünümü
        self.dgu_lcd.setStyleSheet(_VFD_ON_STYLE if inst.dgu_power else _VFD_OFF_STYLE)
        self.pump_lcd.setStyleSheet(_VFD_ON_STYLE if inst.pump_power else _VFD_OFF_STYLE)
        self.sil_lcd.setStyleSheet(_VFD_ON_STYLE if inst.sil_power else _VFD_OFF_STYLE)
        self.cbm_lcd.setStyleSheet(_VFD_ON_STYLE if inst.cbm_power else _VFD_OFF_STYLE)
        self.det_lcd.setStyleSheet(_VFD_ON_STYLE if inst.det_power else _VFD_OFF_STYLE)
        self.oven_lcd.setStyleSheet(_VFD_ON_STYLE if inst.oven_power else _VFD_OFF_STYLE)

        self.dgu_lcd.setText(
            f"POWER: {'ON' if inst.dgu_power else 'OFF'} | VAC: {inst.vacuum_kpa:.1f} kPa | 5-CH"
        )
        bar = pressure_mpa * 10.0
        self.pump_lcd.setText(
            f"FLOW: {eff_flow:.3f} mL/min  B: {method.pump.b_conc:.1f}%\n"
            f"PRESS: {pressure_mpa:.2f} MPa ({bar:.0f} bar) | P.MAX: {method.pump.p_max_mpa:.1f}"
        )
        self.sil_lcd.setText(
            f"COOLER: {method.autosampler.cooler_temp_c:.1f} °C | {method.autosampler.rack_type[-8:]}\n"
            f"VIAL: #{inst.active_vial} | INJ: {inj_vol_ul:.1f} µL | {inst.needle_pos}"
        )
        self.oven_lcd.setText(
            f"SET: {method.oven.temp_c:.1f} °C | ACT: {inst.actual_temp_c:.1f} °C | MAX: {method.oven.max_temp_c:.0f} °C\n"
            f"COL: {'OK' if inst.column_installed else 'YOK!'} ({method.column.length_mm:.0f}x{method.column.id_mm:.1f}) | LEAK: {'ALARM' if inst.leak_detected else 'OK'}"
        )

        lamp_txt = "ON" if inst.lamp_on else "OFF"
        det_lines = {
            "uwu-UV": f"uwu-UV | D2: {lamp_txt} | {det.wavelength_ch1_nm:.0f} nm\nSIG: {current_signal:.3f} {signal_unit}",
            "uwu-PDA": f"uwu-PDA PDA | 190-400nm | {det.wavelength_ch1_nm:.0f} nm\nSIG: {current_signal:.3f} {signal_unit}",
            "uwu-FL": f"uwu-FL | Ex {det.ex_nm:.0f}/Em {det.em_nm:.0f} nm\nSIG: {current_signal:.3f} {signal_unit}",
            "uwu-RI": f"uwu-RI | CELL: {inst.cell_temp_c:.1f} °C\nSIG: {current_signal:.3f} {signal_unit}",
            "uwu-MS1": f"uwu-MS1 | {det.ms_ion_source} {det.ms_mode}\nTIC: {current_signal:.1f} {signal_unit}",
            "uwu-MS3": f"uwu-MS3 | {det.ms_ion_source} {det.ms_mode}\nTIC: {current_signal:.1f} {signal_unit}",
        }.get(inst.detector_type, inst.detector_type)
        self.det_lcd.setText(det_lines)

        if not inst.cbm_power:
            state = InstrumentState.POWER_OFF
        elif inst.sil_door_open or not inst.rack_seated:
            state = InstrumentState.SAFETY_LOCK
        elif status_code == "ERROR" or not inst.column_installed or inst.leak_detected:
            state = InstrumentState.ERROR
        elif inst.pump_purging:
            state = InstrumentState.PURGE_A
        elif is_running:
            state = InstrumentState.RUNNING
        elif not inst.pump_on or eff_flow <= 0.0:
            state = InstrumentState.SLEEP
        else:
            state = InstrumentState.READY

        inst.active_state = state
        self.current_state = state
        color, tag = _STATE_LED_COLORS.get(state, ("#22c55e", "READY"))
        self.led_badge.setText(f"● {tag}")
        self.led_badge.setStyleSheet(f"color: {color}; font-weight: 700; font-size: 11px; border: none;")

        msg_txt = message or ("Cihaz kapalı." if not inst.cbm_power else "Sistem normal fiziksel akışta.")
        inst.last_message = msg_txt
        link_txt = "Fiber + LAN (5001)" if (inst.cbm_power and inst.pc_connected) else "OFFLINE"
        self.cbm_lcd.setText(f"LINK: {link_txt}\nMSG: {msg_txt}")

        self.bottles_widget.update()
        self.sil_bay.update_status_text()
        self.oven_bay.refresh()
        self.flow_canvas.sync_animation(faults, is_running=is_running)
        self._refresh_checklist()
