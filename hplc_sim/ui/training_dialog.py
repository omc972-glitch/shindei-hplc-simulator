"""Shindei LC Troubleshooting Eğitim Laboratuvarı penceresi (QDialog)."""

from __future__ import annotations

from PySide6 import QtCore, QtWidgets

from hplc_sim.physics.faults import FaultConfig
from hplc_sim.training.troubleshooting import (
    TROUBLESHOOTING_SCENARIOS,
    TroubleshootingScenario,
    evaluate_troubleshooting,
)


class TroubleshootingDialog(QtWidgets.QDialog):
    """Kör arıza senaryosu enjekte eden ve kök-neden + fiziksel aksiyon puanlayan eğitim penceresi."""

    faultInjectRequested = QtCore.Signal(object, str)  # FaultConfig, brief
    clearFaultsRequested = QtCore.Signal()

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Troubleshooting Eğitim Laboratuvarı (8 Senaryo)")
        self.resize(680, 500)
        self._build_ui()
        self._on_scenario_changed(0)

    def _build_ui(self) -> None:
        root = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Senaryo:"))
        self.cb_scenario = QtWidgets.QComboBox()
        for sc in TROUBLESHOOTING_SCENARIOS:
            self.cb_scenario.addItem(f"[{sc.difficulty}] {sc.title}", sc.scenario_id)
        self.cb_scenario.currentIndexChanged.connect(self._on_scenario_changed)
        top.addWidget(self.cb_scenario, 1)

        self.btn_inject = QtWidgets.QPushButton("Kör Arızayı Cihaza Enjekte Et")
        self.btn_inject.clicked.connect(self._inject_selected)
        self.btn_clear = QtWidgets.QPushButton("Arızaları Sıfırla")
        self.btn_clear.clicked.connect(self.clearFaultsRequested.emit)
        top.addWidget(self.btn_inject)
        top.addWidget(self.btn_clear)
        root.addLayout(top)

        self.lbl_symptom = QtWidgets.QLabel()
        self.lbl_symptom.setWordWrap(True)
        self.lbl_symptom.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred
        )
        self.lbl_symptom.setStyleSheet(
            "background: #f1f5f9; border: 1px solid #cbd5e1; padding: 8px; border-radius: 4px;"
        )
        root.addWidget(self.lbl_symptom)

        self.btn_hint = QtWidgets.QPushButton("İpucu Göster")
        self.btn_hint.setCheckable(True)
        self.btn_hint.toggled.connect(self._toggle_hint)
        self.lbl_hint = QtWidgets.QLabel()
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred
        )
        self.lbl_hint.setVisible(False)
        hint_row = QtWidgets.QHBoxLayout()
        hint_row.addWidget(self.btn_hint)
        hint_row.addWidget(self.lbl_hint, 1)
        root.addLayout(hint_row)

        form = QtWidgets.QFormLayout()
        self.cb_diagnosis = QtWidgets.QComboBox()
        self.cb_fix = QtWidgets.QComboBox()
        form.addRow("1) Kök Neden Tanısı:", self.cb_diagnosis)
        form.addRow("2) Fiziksel Müdahale:", self.cb_fix)
        root.addLayout(form)

        act_row = QtWidgets.QHBoxLayout()
        self.btn_evaluate = QtWidgets.QPushButton("Teşhisi Değerlendir & Puanla")
        self.btn_evaluate.clicked.connect(self._evaluate)
        self.lbl_score = QtWidgets.QLabel("Puan: -")
        self.lbl_score.setStyleSheet("font-weight: bold; color: #1c4e80;")
        act_row.addWidget(self.btn_evaluate)
        act_row.addWidget(self.lbl_score)
        act_row.addStretch(1)
        root.addLayout(act_row)

        self.txt_feedback = QtWidgets.QPlainTextEdit()
        self.txt_feedback.setReadOnly(True)
        self.txt_feedback.setPlaceholderText("Değerlendirme geri bildirimi burada görünecek...")
        root.addWidget(self.txt_feedback, 1)

        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def current_scenario(self) -> TroubleshootingScenario:
        idx = max(0, min(len(TROUBLESHOOTING_SCENARIOS) - 1, self.cb_scenario.currentIndex()))
        return TROUBLESHOOTING_SCENARIOS[idx]

    def _on_scenario_changed(self, _idx: int) -> None:
        sc = self.current_scenario()
        self.lbl_symptom.setText(f"<b>Gözlenen Semptom:</b> {sc.symptom_brief}")
        self.lbl_hint.setText(f"<i>İpucu: {sc.hint}</i>")
        self.btn_hint.setChecked(False)
        self.lbl_hint.setVisible(False)

        self.cb_diagnosis.clear()
        for opt in sc.diagnosis_options:
            self.cb_diagnosis.addItem(opt)

        self.cb_fix.clear()
        for key, label in sc.fix_options:
            self.cb_fix.addItem(label, key)

        self.lbl_score.setText("Puan: -")
        self.txt_feedback.clear()

    def _toggle_hint(self, checked: bool) -> None:
        self.lbl_hint.setVisible(bool(checked))

    def _inject_selected(self) -> None:
        sc = self.current_scenario()
        faults: FaultConfig = sc.fault_factory()
        self.faultInjectRequested.emit(faults, sc.title)

    def _evaluate(self) -> None:
        sc = self.current_scenario()
        chosen_diag = self.cb_diagnosis.currentText()
        chosen_fix = str(self.cb_fix.currentData() or "")
        ev = evaluate_troubleshooting(sc, chosen_diag, chosen_fix)
        self.lbl_score.setText(f"Puan: {ev.score_pct}/100")
        self.txt_feedback.setPlainText(ev.feedback)
        if ev.score_pct == 100:
            self.clearFaultsRequested.emit()
