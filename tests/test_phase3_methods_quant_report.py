"""Faz 3: Metot şablonları, Vial/Numune tepsisi, Kalibrasyon, Assay, %RSD ve PDF/CSV Rapor testleri."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from hplc_sim.core import (
    METHOD_PRESETS,
    SAMPLE_MIXES,
    IntegrationParams,
    VialSample,
    default_qc_vial_rack,
    make_low_flow_da_method,
    resolve_vial_analytes,
)
from hplc_sim.physics import DetectorBus, simulate_elution_profiles
from hplc_sim.processing import (
    IntegrationEngine,
    build_analysis_report_html,
    compute_repeatability_rsd,
    export_peak_table_csv,
    export_report_pdf,
    fit_calibration_curves,
    quantify_run,
)


class TestPhase3PresetsVialsAndQuantitation(unittest.TestCase):
    def test_all_method_presets_and_da_conversion(self) -> None:
        self.assertGreaterEqual(len(METHOD_PRESETS), 6)
        for name, method in METHOD_PRESETS.items():
            method.validate()
            da = make_low_flow_da_method(method)
            self.assertTrue(da.name.endswith("-da"), name)
            self.assertIn(da.pump.flow_ml_min, (0.1, 0.2))

    def test_vial_sample_resolution(self) -> None:
        rack = default_qc_vial_rack()
        self.assertEqual(len(rack), 8)
        self.assertEqual(resolve_vial_analytes(rack[0]), [])  # Blank

        # Vial #7: 250mg-Numune-2 (scale=2.0, DF=2.0 -> enjekte edilen stok/DF = 1.0x)
        v7 = rack[6]
        base = SAMPLE_MIXES[v7.mix_name]
        resolved_v7 = resolve_vial_analytes(v7)
        self.assertAlmostEqual(resolved_v7[0].conc_mg_l, base[0].conc_mg_l, places=4)

        # Custom concentration override
        custom = VialSample(10, "Custom", "Unknown", 0, dilution_factor=2.0, custom_concentrations={"Caffeine": 40.0})
        res_c = resolve_vial_analytes(custom)
        self.assertAlmostEqual(res_c[0].conc_mg_l, 20.0, places=4)

    def test_end_to_end_calibration_assay_rsd_and_reporting(self) -> None:
        method = METHOD_PRESETS["Koruyucu-MT (İzokratik UV 254nm)"]
        rack = default_qc_vial_rack()
        ipf_params = IntegrationParams(algorithm="anane")

        # 1) Standart L1..L4
        std_records = []
        for vial in rack[1:5]:
            analytes = resolve_vial_analytes(vial)
            el = simulate_elution_profiles(method, analytes)
            det = DetectorBus.run_detectors(method, analytes, el, seed=10 + vial.vial_num)[0]
            ires = IntegrationEngine.integrate(
                det.time_min, det.signals[det.channel_labels[0]], ipf_params, el.dead_time_min, reference_peaks=el.peaks
            )
            concs = {a.name: a.conc_mg_l for a in analytes}
            std_records.append((f"{vial.name}.lcd", vial.level_num, concs, ires))

        curves = fit_calibration_curves(std_records)
        self.assertIn("Caffeine", curves)
        for curve in curves.values():
            self.assertGreater(curve.r_squared, 0.999)

        # 2) Blind Unknown (true_assay_pct = 94.0%)
        v_blind = rack[7]
        an_blind = resolve_vial_analytes(v_blind)
        el_b = simulate_elution_profiles(method, an_blind)
        det_b = DetectorBus.run_detectors(method, an_blind, el_b, seed=99)[0]
        ires_b = IntegrationEngine.integrate(
            det_b.time_min, det_b.signals[det_b.channel_labels[0]], ipf_params, el_b.dead_time_min, reference_peaks=el_b.peaks
        )
        nom = {a.name: a.conc_mg_l * v_blind.dilution_factor for a in SAMPLE_MIXES[v_blind.mix_name]}
        quant = quantify_run(ires_b, curves, dilution_factor=v_blind.dilution_factor, nominal_concs=nom)
        self.assertGreaterEqual(len(quant), 4)
        for q in quant:
            self.assertIsNotNone(q.assay_pct)
            self.assertAlmostEqual(q.assay_pct, 94.0, delta=3.0)

        # 3) Repeatability %RSD across 4 replicate standard runs
        rep_runs = []
        v_rep = rack[3]
        an_rep = resolve_vial_analytes(v_rep)
        for i in range(4):
            el_r = simulate_elution_profiles(method, an_rep, inj_volume_ul=10.0 * (1.0 + 0.002 * (i - 1.5)))
            det_r = DetectorBus.run_detectors(method, an_rep, el_r, seed=200 + i)[0]
            rep_runs.append(
                IntegrationEngine.integrate(
                    det_r.time_min, det_r.signals[det_r.channel_labels[0]], ipf_params, reference_peaks=el_r.peaks
                )
            )
        rsd_stats = compute_repeatability_rsd(rep_runs)
        self.assertTrue(rsd_stats)
        for st in rsd_stats:
            self.assertLess(st.rsd_rt_pct, 1.0)
            self.assertLess(st.rsd_area_pct, 2.0)
            self.assertTrue(st.rsd_pass)

        # 4) HTML, PDF & CSV exports
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets

        _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        html = build_analysis_report_html(
            {"data_file": "Blind.lcd", "sample_name": "Blind QC", "sample_type": "Unknown", "vial_num": 8, "inj_vol_ul": 10.0, "method_name": method.name, "detector": "uwu-UV"},
            ires_b,
            curves,
            quant,
            rsd_stats,
        )
        self.assertIn("Shindei labgotory", html)
        with tempfile.TemporaryDirectory() as tmp:
            pdf_p = export_report_pdf(html, Path(tmp) / "report.pdf")
            csv_p = export_peak_table_csv(ires_b, Path(tmp) / "peaks.csv")
            self.assertTrue(pdf_p.exists() and pdf_p.stat().st_size > 1000)
            self.assertTrue(csv_p.exists() and "Analyte" in csv_p.read_text(encoding="utf-8"))


class TestPhase3HeadlessLabgotorySequence(unittest.TestCase):
    def test_preset_qc_batch_calibration_and_assay_ui(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.labgotory_window import LabgotoryWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = LabgotoryWindow()
        self.assertLessEqual(win.minimumSizeHint().width(), 1050)
        self.assertLessEqual(win.minimumSizeHint().height(), 650)

        # Preset seçimi tüm sekmeleri senkronlamalı
        win.preset_combo.setCurrentText("Koruyucu-Gradyan (LPGE 25→85% ACN)")
        app.processEvents()
        self.assertEqual(win.pump_mode_combo.currentText(), "Low pressure gradient")
        self.assertGreaterEqual(win.time_prog_table.rowCount(), 4)
        win.btn_download.click()
        app.processEvents()
        self.assertFalse(win.download_pending)

        # QC Sequence oluştur ve Batch Start çalıştır
        win.vial_panel.btn_qc_batch.click()
        app.processEvents()
        expected_rows = win.batch_table.rowCount()
        self.assertGreaterEqual(expected_rows, 10)

        prev_runs = len(win.acquired_runs)
        win.btn_batch_start.click()
        app.processEvents()
        self.assertEqual(len(win.acquired_runs), prev_runs + expected_rows)

        # Postrun'da Bilinmeyen QC Numunesi'ni seç -> Kalibrasyon, Assay ve %RSD dolu olmalı
        win.set_workspace_mode("postrun")
        blind_idx = next(
            i for i, r in enumerate(win.acquired_runs) if r.vial is not None and r.vial.is_blind_unknown
        )
        win.data_list.setCurrentRow(blind_idx)
        app.processEvents()

        self.assertGreater(len(win.last_curves), 0)
        for curve in win.last_curves.values():
            self.assertGreater(curve.r_squared, 0.99)
        self.assertGreater(win.cal_panel.quant_table.rowCount(), 0)
        self.assertGreater(win.cal_panel.rsd_table.rowCount(), 0)
        self.assertTrue(win.cal_panel.btn_reveal_blind.isEnabled())
        win.cal_panel.btn_reveal_blind.click()
        self.assertIn("94.0%", win.cal_panel.lbl_blind_result.text())

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
