"""Faz 6: Güvenlik, Fuzzing, DoS/OOM Sınırları, Sayısal Zehirleme ve Kilit Sağlamlaştırma Testleri."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from hplc_sim.core import (
    ANALYTE_LIBRARY,
    COLUMN_PRESETS,
    SAMPLE_MIXES,
    Analyte,
    BatchFile,
    BatchRow,
    ColumnSpec,
    DetectorMethod,
    MethodFile,
    OvenMethod,
    PumpMethod,
    VialSample,
    register_custom_analyte,
    register_custom_column,
    register_custom_mix,
)
from hplc_sim.physics import DetectorBus, simulate_elution_profiles
from hplc_sim.physics.detectors_sim import compute_isotope_cluster
from hplc_sim.processing import IntegrationEngine, export_peak_table_csv
from hplc_sim.core.models import IntegrationParams


class TestPhase6HardeningAndSecurity(unittest.TestCase):
    def test_models_reject_nan_inf_unknown_keys_and_zero_column_dims(self) -> None:
        with self.assertRaises(ValueError):
            ColumnSpec(name="Bad", length_mm=0.0, id_mm=4.6, particle_um=5.0).validate()
        with self.assertRaises(ValueError):
            ColumnSpec(name="NaN", length_mm=float("nan")).validate()
        with self.assertRaises(ValueError):
            MethodFile(stop_time_min=float("inf")).validate()
        with self.assertRaises(ValueError):
            VialSample(vial_num=1, name="Bad", custom_concentrations={"Caffeine": float("inf")}).validate()
        with self.assertRaises(ValueError):
            BatchRow(vial_num=1, inj_volume_ul=float("nan")).validate()

        # Bilinmeyen JSON anahtarları reddetmeden temizlenmeli; geçersiz değerler load() içinde yakalanmalı
        m = MethodFile()
        raw = m.to_dict()
        raw["unexpected_key"] = "inject"
        raw["pump"]["unknown_pump_field"] = 999
        loaded = MethodFile.from_dict(raw)
        loaded.validate()

        with tempfile.TemporaryDirectory() as tmp:
            bad_p = Path(tmp) / "bad.lcm.json"
            bad_dict = m.to_dict()
            bad_dict["column"]["particle_um"] = 0.0
            bad_p.write_text(MethodFile.from_dict(bad_dict).to_json(), encoding="utf-8")
            with self.assertRaises(ValueError):
                MethodFile.load(bad_p)

            bad_batch = Path(tmp) / "bad.lcb.json"
            bad_batch.write_text('{"name": "B", "rows": [{"vial_num": 0}]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                BatchFile.load(bad_batch)

    def test_builtin_library_immutability_and_formula_bomb_guard(self) -> None:
        orig_caf = ANALYTE_LIBRARY["Caffeine"]
        with self.assertRaises(ValueError):
            register_custom_analyte(Analyte(**{**orig_caf.__dict__, "conc_mg_l": 9999.0}))
        with self.assertRaises(ValueError):
            register_custom_mix("QC Paraben (Koruyucu-MT)", [orig_caf])
        with self.assertRaises(ValueError):
            register_custom_column(ColumnSpec(name="kalinka C18 150x4.6 (5um, Type B)"))

        # Formula bomb / aşırı atom sayısı hızlı yedeğe düşmeli ve kilitlenmemeli
        cluster = compute_isotope_cluster("C50000H100000N5000O5000Cl999", 500000.0)
        self.assertGreater(len(cluster), 0)

    def test_lcms_blank_sim_mrm_and_2d_spectrum_memory_cap(self) -> None:
        # Blank + LCMS SIM/MRM asla boş channel_labels yüzünden IndexError vermemeli
        for mode in ("SIM", "MRM"):
            m = MethodFile(
                name=f"Blank_{mode}",
                stop_time_min=4.0,
                pump=PumpMethod(mode="isocratic", flow_ml_min=0.5, b_conc=45.0),
                oven=OvenMethod(temp_c=40.0),
                detectors=[DetectorMethod(detector_type="uwu-MS3", ms_mode=mode, sampling_hz=2.0)],
            )
            el = simulate_elution_profiles(m, [])
            det = DetectorBus.run_detectors(m, [], el)[0]
            self.assertGreaterEqual(len(det.channel_labels), 1)
            self.assertIn(det.channel_labels[0], det.signals)

        # Tüm dedektörler devre dışıysa açık ValueError
        m_no_det = MethodFile(detectors=[DetectorMethod(enabled=False)])
        with self.assertRaises(ValueError):
            m_no_det.validate()
        with self.assertRaises(ValueError):
            DetectorBus.run_detectors(m_no_det, [], simulate_elution_profiles(m_no_det, []))

        # Aşırı (60 dk x 50 Hz) LCMS SCAN bellek taşması olmamalı (<= ~32 MB matris)
        m_heavy = MethodFile(
            name="Heavy_SCAN",
            stop_time_min=60.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=50.0),
            oven=OvenMethod(temp_c=40.0),
            detectors=[DetectorMethod(detector_type="uwu-MS1", ms_mode="SCAN", sampling_hz=50.0)],
        )
        el_h = simulate_elution_profiles(m_heavy, [ANALYTE_LIBRARY["Caffeine"]])
        det_h = DetectorBus.run_detectors(m_heavy, [ANALYTE_LIBRARY["Caffeine"]], el_h)[0]
        self.assertIsNotNone(det_h.spectrum_matrix)
        self.assertLessEqual(det_h.spectrum_matrix.nbytes, 40 * 1024 * 1024)

    def test_csv_formula_injection_and_filename_sanitization(self) -> None:
        from hplc_sim.ui.labgotory_window import _sanitize_filename

        self.assertNotIn("/", _sanitize_filename("../../evil:name?.lcm"))
        self.assertNotIn("..", _sanitize_filename("../../evil"))

        m = MethodFile(stop_time_min=8.0, pump=PumpMethod(b_conc=45.0))
        bad_an = Analyte(**{**ANALYTE_LIBRARY["Caffeine"].__dict__, "name": "=CMD|'/C calc'!A0"})
        el = simulate_elution_profiles(m, [bad_an])
        det = DetectorBus.run_detectors(m, [bad_an], el)[0]
        ires = IntegrationEngine.integrate(
            det.time_min, det.signals[det.channel_labels[0]], IntegrationParams(), reference_peaks=el.peaks
        )
        with tempfile.TemporaryDirectory() as tmp:
            csv_p = export_peak_table_csv(ires, Path(tmp) / "inj.csv")
            txt = csv_p.read_text(encoding="utf-8")
            self.assertIn("'=CMD", txt)

    def test_ui_batch_invalid_cells_large_batch_no_recursion_and_midrun_interlocks(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.labgotory_window import LabgotoryWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = LabgotoryWindow()
        win.show()
        app.processEvents()
        self.assertLessEqual(win.minimumSizeHint().width(), 1050)
        self.assertLessEqual(win.minimumSizeHint().height(), 650)

        # 1) Konsantrasyon hücresine "inf" yazıldığında reddedilmeli ve geri alınmalı
        conc_item = win.vial_panel.conc_table.item(0, 1)
        if conc_item is not None:
            conc_item.setText("inf")
            app.processEvents()
            self.assertNotEqual(win.vial_panel.conc_table.item(0, 1).text().lower(), "inf")

        # 2) Bozuk Batch Table hücresi (metin) uygulamayı çökertmemeli
        win.batch_table.setRowCount(1)
        for c, val in enumerate(("ABC", "1", "QC Paraben (Koruyucu-MT)", "S1", "Unknown", "M", "D.lcd", "notnum")):
            win.batch_table.setItem(0, c, QtWidgets.QTableWidgetItem(val))
        win._batch_fill_series()
        win.btn_batch_start.click()
        app.processEvents()

        # 3) 220 satırlık büyük Anlık batch RecursionError vermemeli + bellek tavanı <= 200 koşu
        win.stop_time_spin.setValue(2.0)
        win.pump_flow_spin.setValue(0.2)
        win.btn_download.click()
        app.processEvents()
        win.batch_table.setRowCount(220)
        for r in range(220):
            for c, val in enumerate(("1", "1", "Çözücü Blank", f"B-{r}", "Blank", "M", f"B_{r}.lcd", "10.0")):
                win.batch_table.setItem(r, c, QtWidgets.QTableWidgetItem(val))
        win.btn_batch_start.click()
        app.processEvents()
        self.assertEqual(len(win.acquired_runs), 200)

        # 4) PURGE: ON iken Download basmak metot akışını 4.0 mL/dk'ya bozmamalı
        win.pump_flow_spin.setValue(1.0)
        win.rack.btn_purge.setChecked(True)
        win.btn_download.click()
        app.processEvents()
        self.assertAlmostEqual(win.downloaded_method.pump.flow_ml_min, 1.0, places=3)
        win.rack.btn_purge.setChecked(False)

        # 5) Aktif canlı akış varken çift başlatma engellenmeli ve SIL kapısı açılınca acil durdurma çalışmalı
        win.speed_combo.setCurrentText("60×")
        win.btn_single_start.click()
        app.processEvents()
        self.assertTrue(win.is_acquiring)
        win.btn_single_start.click()  # İkinci başlatma engellenmeli
        self.assertTrue(win.is_acquiring)

        win.rack.btn_sil_door.click()  # Koşu ortasında kapı aç!
        win._on_stream_tick()
        app.processEvents()
        self.assertFalse(win.is_acquiring)
        win.rack.btn_sil_door.click()

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
