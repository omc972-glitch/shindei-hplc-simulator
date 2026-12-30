"""Faz 2: Shindei anane, uwu-Classic, Ph. Eur. 11.0 SST ve labgotory UI testleri."""

from __future__ import annotations

import os
import unittest

import numpy as np

from hplc_sim.core.chemistry_db import COLUMN_PRESETS, SAMPLE_MIXES
from hplc_sim.core.models import (
    DetectorMethod,
    IntegrationParams,
    ManualIntegrationEvent,
    MethodFile,
    OvenMethod,
    PumpMethod,
)
from hplc_sim.physics import DetectorBus, FaultConfig, simulate_elution_profiles
from hplc_sim.processing import IntegrationEngine


def _make_uv_method(b_conc: float = 45.0, stop_min: float = 15.0) -> MethodFile:
    return MethodFile(
        name="IPF_Test",
        stop_time_min=stop_min,
        pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=b_conc, p_max_mpa=45.0),
        oven=OvenMethod(temp_c=40.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=254.0, sampling_hz=2.0)],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
    )


class TestPhase2IntegrationModelsAndEngine(unittest.TestCase):
    def test_integration_params_validation_and_backward_compat(self) -> None:
        IntegrationParams().validate()
        with self.assertRaises(ValueError):
            IntegrationParams(algorithm="unknown").validate()
        with self.assertRaises(ValueError):
            IntegrationParams(min_half_width_sec=20.0, max_half_width_sec=10.0).validate()

        # Eski JSON içinde 'integration' alanı yokken de yüklenebilmeli
        m = _make_uv_method()
        d = m.to_dict()
        d.pop("integration", None)
        loaded = MethodFile.from_dict(d)
        self.assertEqual(loaded.integration.algorithm, "anane")

    def test_clean_chromatogram_and_ph_eur_sst(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"]
        m = _make_uv_method(b_conc=45.0, stop_min=18.0)
        el = simulate_elution_profiles(m, analytes)
        det = DetectorBus.run_detectors(m, analytes, el)[0]
        sig = det.signals[det.channel_labels[0]]

        res = IntegrationEngine.integrate(
            det.time_min,
            sig,
            IntegrationParams(algorithm="anane"),
            dead_time_min=el.dead_time_min,
            reference_peaks=el.peaks,
        )
        self.assertGreaterEqual(len(res.peaks), 5)
        for pk in res.peaks:
            self.assertIsNotNone(pk.sst)
            self.assertGreater(pk.sst.plates_n, 1000.0)
            self.assertTrue(pk.sst.as_pass, f"As out of 0.8-1.8 range: {pk.sst.symmetry_as}")
            self.assertGreater(pk.sst.signal_to_noise, 10.0)

    def test_fault_scenarios_anane_vs_uwu_classic(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"][:3]
        m = _make_uv_method(b_conc=42.0, stop_min=14.0)
        el_clean = simulate_elution_profiles(m, analytes)
        det_clean = DetectorBus.run_detectors(m, analytes, el_clean)[0]
        res_truth = IntegrationEngine.integrate(
            det_clean.time_min,
            det_clean.signals[det_clean.channel_labels[0]],
            IntegrationParams(algorithm="anane"),
            reference_peaks=el_clean.peaks,
        )

        # 1) Insufficient equilibration (exponential baseline drift) -> anane tracks curved baseline
        f_eq = FaultConfig(insufficient_equilibration=0.9)
        el_eq = simulate_elution_profiles(m, analytes, faults=f_eq)
        det_eq = DetectorBus.run_detectors(m, analytes, el_eq, faults=f_eq)[0]
        sig_eq = det_eq.signals[det_eq.channel_labels[0]]
        res_ipf_eq = IntegrationEngine.integrate(det_eq.time_min, sig_eq, IntegrationParams(algorithm="anane"))
        res_chr_eq = IntegrationEngine.integrate(det_eq.time_min, sig_eq, IntegrationParams(algorithm="uwu_classic"))
        err_ipf = abs(res_ipf_eq.total_area - res_truth.total_area)
        err_chr = abs(res_chr_eq.total_area - res_truth.total_area)
        self.assertLess(err_ipf, err_chr)

        # 2) Immiscible / aged lamp spikes -> anane rejects 1-point spikes while uwu-Classic picks more noise
        f_lamp = FaultConfig(immiscible_or_aged_lamp=0.9)
        det_lamp = DetectorBus.run_detectors(m, analytes, el_clean, faults=f_lamp)[0]
        sig_lamp = det_lamp.signals[det_lamp.channel_labels[0]]
        res_ipf_lamp = IntegrationEngine.integrate(det_lamp.time_min, sig_lamp, IntegrationParams(algorithm="anane"))
        res_chr_lamp = IntegrationEngine.integrate(
            det_lamp.time_min, sig_lamp, IntegrationParams(algorithm="uwu_classic", slope_threshold=20.0)
        )
        self.assertEqual(len(res_ipf_lamp.peaks), len(analytes))
        self.assertGreater(len(res_chr_lamp.peaks), len(res_ipf_lamp.peaks))

        # 3) Frit clog split peak -> vertical division + peak_to_valley computed
        f_clog = FaultConfig(frit_or_column_clog=0.5)
        el_clog = simulate_elution_profiles(m, analytes[:1], faults=f_clog)
        det_clog = DetectorBus.run_detectors(m, analytes[:1], el_clog, faults=f_clog)[0]
        res_clog = IntegrationEngine.integrate(
            det_clog.time_min,
            det_clog.signals[det_clog.channel_labels[0]],
            IntegrationParams(algorithm="anane", baseline_type="vertical_division", min_half_width_sec=1.0),
        )
        self.assertGreaterEqual(len(res_clog.peaks), 2)
        self.assertTrue(any(p.split_type == "vertical_division" for p in res_clog.peaks))
        self.assertTrue(any(p.sst and p.sst.peak_to_valley is not None for p in res_clog.peaks))

    def test_rid_negative_void_and_manual_audit_flags(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"][:2]
        m = MethodFile(
            name="RID_Test",
            stop_time_min=10.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=45.0),
            oven=OvenMethod(temp_c=40.0),
            detectors=[DetectorMethod(detector_type="uwu-RI", sampling_hz=2.0)],
            column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
        )
        el = simulate_elution_profiles(m, analytes)
        det = DetectorBus.run_detectors(m, analytes, el)[0]
        sig = det.signals["RID Ch1"]

        res_neg = IntegrationEngine.integrate(
            det.time_min,
            sig,
            IntegrationParams(algorithm="anane", detect_negative_peaks=True, baseline_method="snip"),
            dead_time_min=el.dead_time_min,
        )
        self.assertTrue(any(pk.is_negative for pk in res_neg.peaks))

        # Manual override -> 21 CFR Part 11 audit flags
        events = [ManualIntegrationEvent("integration_on_time", target_time_min=2.0, reason_code="Erken çözücü dışlandı")]
        res_man = IntegrationEngine.integrate(
            det.time_min,
            sig,
            IntegrationParams(algorithm="anane", detect_negative_peaks=True),
            manual_events=events,
        )
        self.assertTrue(res_man.audit_flags)
        self.assertTrue(all(pk.t_apex_min >= 2.0 for pk in res_man.peaks))


class TestPhase2LabgotoryHeadlessUI(unittest.TestCase):
    def test_labgotory_workflow_and_wayland_safe_size(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.labgotory_window import LabgotoryWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = LabgotoryWindow()
        self.assertLessEqual(win.minimumSizeHint().width(), 1050)
        self.assertLessEqual(win.minimumSizeHint().height(), 650)
        self.assertGreaterEqual(len(win.acquired_runs), 1)

        # Edit method -> download pending -> Download -> Single Start (Anlık)
        win.pump_b_spin.setValue(45.0)
        app.processEvents()
        self.assertTrue(win.download_pending)
        win.btn_download.click()
        app.processEvents()
        self.assertFalse(win.download_pending)

        prev_count = len(win.acquired_runs)
        win.btn_single_start.click()
        app.processEvents()
        self.assertEqual(len(win.acquired_runs), prev_count + 1)

        # Switch to Postrun -> anane, Karşılaştır, Manual Integration
        win.set_workspace_mode("postrun")
        app.processEvents()
        self.assertIsNotNone(win.last_integration)
        self.assertGreater(win.pr_peak_table.rowCount(), 0)

        win.pr_algo_combo.setCurrentText("Karşılaştır")
        app.processEvents()
        self.assertIsNotNone(win.last_compare_integration)

        win.man_cutoff_spin.setValue(2.5)
        win.btn_man_on_time.click()
        app.processEvents()
        self.assertIn("MANUEL", win.lbl_audit_badge.text())

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
