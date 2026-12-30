"""Faz 7 testleri: Troubleshooting Lab, AQbD, Overlay/Blank, ISTD/WLS, PDA anane45, Proje & E-İmza."""

from __future__ import annotations

import base64
import os
import tempfile
import unittest
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6 import QtWidgets

from hplc_sim.core.chemistry_db import (
    ANALYTE_LIBRARY,
    COLUMN_PRESETS,
    SAMPLE_MIXES,
    Analyte,
    register_custom_analyte,
)
from hplc_sim.core.models import BatchFile, BatchRow, ColumnSpec, IntegrationParams, MethodFile
from hplc_sim.core.project_store import (
    load_lab_project,
    save_lab_project,
    sign_content,
    verify_signature,
)
from hplc_sim.processing.calibration import (
    compute_spike_recovery,
    fit_calibration_curves,
    quantify_run,
)
from hplc_sim.processing.importers import import_chromatogram_csv, import_mzml_tic
from hplc_sim.processing.integrator import IntegratedPeak, IntegrationResult
from hplc_sim.processing.pda_analysis import compute_peak_purity, deconvolve_pda_region
from hplc_sim.processing.reporting import build_analysis_report_html
from hplc_sim.training import (
    TROUBLESHOOTING_SCENARIOS,
    build_optimum_gradient_method,
    compute_resolution_map,
    evaluate_troubleshooting,
)
from hplc_sim.ui.labgotory_window import LabgotoryWindow
from hplc_sim.ui.method_dev_dialog import MethodDevDialog
from hplc_sim.ui.training_dialog import TroubleshootingDialog


def _fake_integration(rt_area_pairs: list[tuple[str, float, float]]) -> IntegrationResult:
    pks = []
    tot = 0.0
    for idx, (name, rt, area) in enumerate(rt_area_pairs, start=1):
        tot += area
        pks.append(
            IntegratedPeak(
                peak_id=idx,
                t_start_min=rt - 0.1,
                t_apex_min=rt,
                t_end_min=rt + 0.1,
                y_base_start=0.0,
                y_base_end=0.0,
                area=area,
                area_pct=0.0,
                height=area * 5.0,
                height_pct=0.0,
                split_type="base_to_base",
                matched_analyte=name,
            )
        )
    return IntegrationResult(
        algorithm="anane",
        peaks=pks,
        baseline_trace=np.zeros(10),
        threshold_trace=np.zeros(10),
        noise_trace=np.zeros(10),
        total_area=tot,
        audit_flags=[],
    )


class Phase7AdvancedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_calibration_weighted_quadratic_istd_and_spike_recovery(self) -> None:
        # Kuadratik + 1/x^2 ağırlıklı eğri ve ISTD oranı testi
        # Gerçek ilişki (ISTD=200 ile oran): ratio = 0.002 * c^2 + 0.5 * c + 0.05
        concs = [1.0, 5.0, 20.0, 50.0, 100.0]
        records = []
        for idx, c in enumerate(concs, start=1):
            istd_a = 200.0 * (1.0 + 0.04 * (idx - 2))  # enjeksiyon hacmi dalgalansa bile
            ratio = 0.002 * c * c + 0.5 * c + 0.05
            target_a = ratio * istd_a
            res = _fake_integration([("Caffeine", 2.1, target_a), ("IS_Peak", 4.5, istd_a)])
            records.append((f"Std-{idx}.lcd", idx, {"Caffeine": c, "IS_Peak": 10.0}, res))

        curves = fit_calibration_curves(
            records,
            force_zero=False,
            weighting="1/x^2",
            order=2,
            istd_analyte="IS_Peak",
        )
        self.assertIn("Caffeine", curves)
        self.assertNotIn("IS_Peak", curves)
        c_curve = curves["Caffeine"]
        self.assertEqual(c_curve.weighting, "1/x^2")
        self.assertEqual(c_curve.order, 2)
        self.assertGreater(c_curve.r_squared, 0.9999)

        # Bilinmeyen örnek %18 daha az enjekte edilse bile ISTD oranı sayesinde C=25.0 doğrulanmalı
        c_true = 25.0
        istd_unk = 164.0
        target_unk = (0.002 * c_true * c_true + 0.5 * c_true + 0.05) * istd_unk
        unk_res = _fake_integration([("Caffeine", 2.1, target_unk), ("IS_Peak", 4.5, istd_unk)])
        q = quantify_run(unk_res, curves, dilution_factor=2.0, nominal_concs={"Caffeine": 50.0})
        self.assertEqual(len(q), 1)
        self.assertAlmostEqual(q[0].injected_conc_mg_l, 25.0, places=2)
        self.assertAlmostEqual(q[0].final_conc_mg_l, 50.0, places=1)
        self.assertAlmostEqual(q[0].assay_pct or 0.0, 100.0, places=1)

        rec_ok = compute_spike_recovery(74.8, 25.0, 50.0)
        self.assertTrue(rec_ok["pass_90_110"])
        self.assertAlmostEqual(float(rec_ok["recovery_pct"]), 99.6, places=1)
        rec_fail = compute_spike_recovery(90.0, 25.0, 50.0)
        self.assertFalse(rec_fail["pass_90_110"])

    def test_pda_peak_purity_and_ipdea_deconvolution(self) -> None:
        t = np.linspace(1.0, 5.0, 160)
        wl = np.linspace(200.0, 360.0, 81)

        # Saf pik: tek UV spektrumu (254 nm)
        c_pure = np.exp(-0.5 * ((t - 2.5) / 0.16) ** 2)[:, None]
        s_pure = np.exp(-0.5 * ((wl - 254.0) / 16.0) ** 2)[None, :]
        mat_pure = c_pure @ s_pure
        pur_ok = compute_peak_purity(t, wl, mat_pure, 2.0, 3.0)
        self.assertFalse(pur_ok.impurity_flag)
        self.assertGreater(pur_ok.min_similarity, 0.995)

        # Co-eluting iki pik (2.40 dk @ 230 nm + 2.62 dk @ 305 nm)
        c1 = 1.2 * np.exp(-0.5 * ((t - 2.40) / 0.14) ** 2)[:, None]
        c2 = 1.0 * np.exp(-0.5 * ((t - 2.62) / 0.15) ** 2)[:, None]
        s1 = np.exp(-0.5 * ((wl - 230.0) / 14.0) ** 2)[None, :]
        s2 = np.exp(-0.5 * ((wl - 305.0) / 15.0) ** 2)[None, :]
        mat_mix = c1 @ s1 + c2 @ s2

        pur_bad = compute_peak_purity(t, wl, mat_mix, 2.0, 3.1)
        self.assertTrue(pur_bad.impurity_flag)
        self.assertGreater(pur_bad.svd_ratio_s2_s1, 0.20)

        dec = deconvolve_pda_region(t, wl, mat_mix, 2.0, 3.1, n_components=2)
        self.assertEqual(dec.elution_profiles.shape[1], 2)
        self.assertGreater(dec.explained_variance, 0.95)
        self.assertLess(abs(dec.component_apex_times[0] - 2.40), 0.15)
        self.assertLess(abs(dec.component_apex_times[1] - 2.62), 0.15)
        lmax_sorted = sorted(dec.component_lambda_max)
        self.assertLess(abs(lmax_sorted[0] - 230.0), 16.0)
        self.assertLess(abs(lmax_sorted[1] - 305.0), 16.0)

    def test_troubleshooting_scenarios_and_aqbd_resolution_map(self) -> None:
        self.assertEqual(len(TROUBLESHOOTING_SCENARIOS), 8)
        for sc in TROUBLESHOOTING_SCENARIOS:
            fault = sc.fault_factory()
            self.assertTrue(fault.any_active(), msg=f"{sc.scenario_id} did not activate any fault")
            ev_100 = evaluate_troubleshooting(sc, sc.expected_root_cause, sc.expected_fix_key)
            self.assertEqual(ev_100.score_pct, 100)
            ev_50 = evaluate_troubleshooting(sc, sc.expected_root_cause, "wrong_fix")
            self.assertEqual(ev_50.score_pct, 50)
            ev_0 = evaluate_troubleshooting(sc, "wrong_diag", "wrong_fix")
            self.assertEqual(ev_0.score_pct, 0)

        analytes = list(SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"])
        col = next(iter(COLUMN_PRESETS.values()))
        rmap = compute_resolution_map(analytes, col, b_steps=7, t_steps=5)
        self.assertEqual(rmap.min_rs_matrix.shape, (5, 7))
        self.assertGreater(rmap.best_min_rs, 0.5)
        opt_m = build_optimum_gradient_method(MethodFile(), rmap)
        self.assertEqual(opt_m.pump.mode, "low_pressure_gradient")
        self.assertAlmostEqual(opt_m.oven.temp_c, rmap.best_temp_c, places=1)
        opt_m.validate()

    def test_project_store_importers_and_esignature_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)

            # 1) CSV import
            csv_path = td / "real_run.csv"
            csv_path.write_text(
                "# sample: GercekNumune\n# type: Unknown\ntime,UV_254\n0.0,0.5\n1.0,1.0\n2.0,45.2\n3.0,1.2\n",
                encoding="utf-8",
            )
            csv_run = import_chromatogram_csv(csv_path)
            self.assertEqual(csv_run["sample_name"], "GercekNumune")
            self.assertAlmostEqual(float(np.max(csv_run["channels"]["UV_254"])), 45.2, places=2)

            # 2) mzML TIC import (zlib compressed 64-bit float arrays)
            t_b64 = base64.b64encode(zlib.compress(np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float64).tobytes())).decode("ascii")
            i_b64 = base64.b64encode(zlib.compress(np.array([100.0, 5000.0, 200.0, 90.0], dtype=np.float64).tobytes())).decode("ascii")
            mzml_path = td / "tic_sample.mzML"
            mzml_path.write_text(
                '<?xml version="1.0" encoding="utf-8"?>'
                '<mzML xmlns="http://psi.hupo.org/ms/mzml" version="1.1.0">'
                '<run id="r1"><chromatogramList count="1">'
                '<chromatogram id="TIC" index="0" defaultArrayLength="4">'
                '<binaryDataArrayList count="2">'
                '<binaryDataArray><cvParam name="64-bit float"/><cvParam name="zlib compression"/>'
                f'<cvParam name="time array"/><binary>{t_b64}</binary></binaryDataArray>'
                '<binaryDataArray><cvParam name="64-bit float"/><cvParam name="zlib compression"/>'
                f'<cvParam name="intensity array"/><binary>{i_b64}</binary></binaryDataArray>'
                '</binaryDataArrayList></chromatogram></chromatogramList></run></mzML>',
                encoding="utf-8",
            )
            mzml_run = import_mzml_tic(mzml_path)
            self.assertAlmostEqual(float(np.max(mzml_run["channels"]["MS TIC"])), 5000.0, places=1)

            # 3) ElectronicSignature + HTML report + tamper detection
            payload = {"data_file": "Run01.lcd", "total_area": 1234.5, "peak_count": 3}
            sig = sign_content(payload, operator="Dr. Ayse", role="Admin", reason="GMP Onay", record_id="Run01.lcd")
            self.assertTrue(verify_signature(sig, payload))
            self.assertFalse(verify_signature(sig, {"data_file": "Run01.lcd", "total_area": 9999.0, "peak_count": 3}))

            html = build_analysis_report_html(
                {"data_file": "Run01.lcd", "sample_name": "QC"},
                _fake_integration([("Caffeine", 2.0, 500.0)]),
                signatures=[sig],
            )
            self.assertIn("Elektronik İmzalar (21 CFR Part 11)", html)
            self.assertIn("Dr. Ayse", html)

            # 4) .labproj.json save & load roundtrip (özel analit + koşu + imza)
            custom_name = "TestPhase7CustomAnalit"
            if custom_name not in ANALYTE_LIBRARY:
                register_custom_analyte(
                    Analyte(
                        name=custom_name,
                        formula="C10H12O2",
                        monoisotopic_mass=164.0837,
                        log_kw=2.1,
                        s_param=3.3,
                        delta_h_kj_mol=-11.0,
                        pka=None,
                        charge_type="neutral",
                        uv_lambda_max_nm=260.0,
                        uv_sigma_nm=15.0,
                        epsilon_max=2.0,
                    )
                )
            proj_path = td / "lab_work.labproj.json"
            m = MethodFile(name="Phase7Method")
            b = BatchFile(name="B1", rows=[BatchRow(1, "1", "S1", "ID1", "Standard", "m.lcm", "r1.lcd", 1, 10.0)])
            save_lab_project(
                proj_path,
                method=m,
                batch=b,
                runs=[csv_run],
                signatures=[sig],
                operator="Dr. Ayse",
                role="Admin",
            )
            loaded = load_lab_project(proj_path)
            self.assertEqual(loaded["method"].name, "Phase7Method")
            self.assertEqual(len(loaded["runs"]), 1)
            self.assertEqual(len(loaded["signatures"]), 1)
            self.assertTrue(verify_signature(loaded["signatures"][0], payload))

    def test_phase7_ui_overlay_blank_pda_role_and_dialogs(self) -> None:
        win = LabgotoryWindow()
        try:
            win.show()
            self.app.processEvents()
            msize = win.minimumSizeHint()
            self.assertLessEqual(msize.width(), 1050)
            self.assertLessEqual(msize.height(), 650)
            self.assertTrue(win.hw_dock.isVisible())

            # uwu-PDA (PDA) ile Blank + ekstra Standard çalıştırıp Overlay, Blank Çıkarımı & PDA doğrula
            win.det_type_combo.setCurrentText("uwu-PDA")
            win.btn_download.click()
            win._execute_instant_acquisition("Blank-Test.lcd", "QC Paraben (Koruyucu-MT)", "Blank", 1, 10.0)
            win._execute_instant_acquisition("Std-Overlay.lcd", "QC Paraben (Koruyucu-MT)", "Std-L2", 3, 10.0)
            self.assertGreaterEqual(win.data_list.count(), 3)

            win.btn_blank_sub.setChecked(True)
            self.assertTrue(win.blank_subtraction_enabled)
            win.data_list.item(0).setSelected(True)
            win.data_list.item(win.data_list.count() - 1).setSelected(True)
            win._on_data_list_selection_changed()

            # PDA 2D & anane45 çalıştır
            win.pda_panel.run_peak_purity()
            self.assertIn("Pik Saflığı", win.pda_panel.lbl_result.text())
            win.pda_panel.run_deconvolution()
            self.assertIn("anane45", win.pda_panel.lbl_result.text())

            # Operatör rolü salt-okunur (İzleyici) -> geri (Admin)
            win._apply_operator_role("Misafir", "İzleyici")
            self.assertFalse(win.btn_single_start.isEnabled())
            self.assertFalse(win.cal_panel.btn_esign.isEnabled())
            win._apply_operator_role("Dr. Test", "Admin")
            self.assertTrue(win.btn_single_start.isEnabled())
            self.assertTrue(win.cal_panel.btn_esign.isEnabled())

            # CSV içe aktarma + kalibrasyon ağırlık seçimi
            with tempfile.TemporaryDirectory() as tmp:
                csv_p = Path(tmp) / "ui_imp.csv"
                t_imp = np.linspace(0.0, 4.0, 81)
                y_imp = 50.0 * np.exp(-0.5 * ((t_imp - 1.5) / 0.12) ** 2)
                rows_csv = ["time,Signal"] + [f"{tv:.3f},{yv:.4f}" for tv, yv in zip(t_imp, y_imp)]
                csv_p.write_text("\n".join(rows_csv) + "\n", encoding="utf-8")
                imp_run = win.import_chromatogram_file(str(csv_p))
                self.assertIsNotNone(imp_run)

                win.cal_panel.cb_weighting.setCurrentText("1/x")
                win.run_postrun_analysis()

                # Proje dosyası kaydetme ve geri yükleme testi
                proj_ui = Path(tmp) / "ui_proj.labproj.json"
                save_lab_project(
                    proj_ui,
                    method=win._build_method_from_ui(),
                    batch=BatchFile(name="B_UI", rows=[]),
                    runs=[win._serialize_acquired_run(r) for r in win.acquired_runs[-2:]],
                    signatures=win.project_signatures,
                    operator="Dr. Test",
                    role="Admin",
                )
                win.load_project_file(str(proj_ui))
                self.assertEqual(win.data_list.count(), 2)

            # Dialogları _open_* bağlantılarıyla örnekleyip mantığını doğrula
            ts_dlg = TroubleshootingDialog(win)
            ts_dlg.faultInjectRequested.connect(win._apply_troubleshooting_faults)
            ts_dlg.clearFaultsRequested.connect(win._clear_all_faults)
            ts_dlg.btn_inject.click()
            self.assertIsNotNone(win._override_faults)
            ts_dlg.cb_diagnosis.setCurrentText(ts_dlg.current_scenario().expected_root_cause)
            idx_fix = ts_dlg.cb_fix.findData(ts_dlg.current_scenario().expected_fix_key)
            ts_dlg.cb_fix.setCurrentIndex(idx_fix)
            ts_dlg.btn_evaluate.click()
            self.assertIn("100/100", ts_dlg.lbl_score.text())
            self.assertIsNone(win._override_faults)
            ts_dlg.close()

            md_dlg = MethodDevDialog(
                win._build_method_from_ui(),
                inj_vol_ul=win.inj_vol_spin.value(),
                parent=win,
            )
            md_dlg.applyOptimumMethodRequested.connect(win._on_apply_optimum_method)
            md_dlg.btn_apply.click()
            self.assertEqual(win.pump_mode_combo.currentText(), "Low pressure gradient")
            md_dlg.close()
        finally:
            win.close()


if __name__ == "__main__":
    unittest.main()
