"""Faz 1B: 6 dedektörlü sinyal/spektrum/izotop motoru ve 9 kök nedenli arıza testleri."""

from __future__ import annotations

import os
import unittest

import numpy as np

from hplc_sim.core.chemistry_db import COLUMN_PRESETS, SAMPLE_MIXES
from hplc_sim.core.models import DetectorMethod, MethodFile, MRMTransition, OvenMethod, PumpMethod
from hplc_sim.physics import (
    DetectorBus,
    FaultConfig,
    compute_isotope_cluster,
    extract_spectrum_at_time,
    simulate_elution_profiles,
)


def _base_method(detector: DetectorMethod, volatile: bool = True) -> MethodFile:
    return MethodFile(
        name="Phase1B_Test",
        stop_time_min=15.0,
        pump=PumpMethod(
            mode="isocratic",
            flow_ml_min=1.0,
            b_conc=45.0,
            p_max_mpa=45.0,
            volatile_buffer=volatile,
        ),
        oven=OvenMethod(temp_c=40.0),
        detectors=[detector],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
    )


class TestPhase1BDetectors(unittest.TestCase):
    def test_uwu_uv_single_dual_and_lamp_off(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"]
        det = DetectorMethod(
            detector_type="uwu-UV", wavelength_ch1_nm=254.0, wavelength_ch2_nm=272.0
        )
        m = _base_method(det)
        el = simulate_elution_profiles(m, analytes)
        out = DetectorBus.run_detectors(m, analytes, el)[0]
        self.assertEqual(out.y_unit, "mAU")
        self.assertEqual(len(out.channel_labels), 2)
        self.assertGreater(float(np.max(out.signals[out.channel_labels[0]])), 5.0)

        # Lamp OFF -> flat baseline + warning
        det_off = DetectorMethod(detector_type="uwu-UV", lamp="OFF")
        m_off = _base_method(det_off)
        out_off = DetectorBus.run_detectors(m_off, analytes, el)[0]
        self.assertTrue(out_off.warnings)
        self.assertLess(float(np.max(out_off.signals[out_off.channel_labels[0]])), 0.5)

    def test_uwu_pda_3d_spectrum_and_uwu_fl_selectivity(self) -> None:
        analytes = SAMPLE_MIXES["Basic Pharma (Silanol Test)"]
        det_pda = DetectorMethod(
            detector_type="uwu-PDA", wavelength_ch1_nm=290.0, pda_start_nm=200.0, pda_end_nm=360.0
        )
        m_pda = _base_method(det_pda)
        el = simulate_elution_profiles(m_pda, analytes)
        out_pda = DetectorBus.run_detectors(m_pda, analytes, el)[0]
        self.assertIsNotNone(out_pda.spectrum_matrix)

        # Propranolol UV max ~ 290 nm
        prop_pk = [p for p in el.peaks if p.analyte == "Propranolol"][0]
        spec = extract_spectrum_at_time(out_pda, prop_pk.t_r_min)
        self.assertIsNotNone(spec)
        wl_axis, spec_vals = spec
        peak_wl = float(wl_axis[int(np.argmax(spec_vals))])
        self.assertAlmostEqual(peak_wl, 290.0, delta=6.0)

        # uwu-FL selectivity: Propranolol (QY=0.72, Ex290/Em340) >> Caffeine (QY=0.02)
        det_rf = DetectorMethod(detector_type="uwu-FL", ex_nm=290.0, em_nm=340.0)
        m_rf = _base_method(det_rf)
        out_rf = DetectorBus.run_detectors(m_rf, analytes, el)[0]
        self.assertEqual(out_rf.y_unit, "RFU")
        rf_sig = out_rf.signals[out_rf.channel_labels[0]]
        caf_pk = [p for p in el.peaks if p.analyte == "Caffeine"][0]
        caf_idx = int(np.argmin(np.abs(out_rf.time_min - caf_pk.t_r_min)))
        prop_idx = int(np.argmin(np.abs(out_rf.time_min - prop_pk.t_r_min)))
        self.assertGreater(float(rf_sig[prop_idx]), float(rf_sig[caf_idx]) * 10.0)

    def test_uwu_ri_void_negative_peak_and_ms_scan_sim_mrm(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"]
        det_ri = DetectorMethod(detector_type="uwu-RI")
        m_ri = _base_method(det_ri)
        el = simulate_elution_profiles(m_ri, analytes)
        out_ri = DetectorBus.run_detectors(m_ri, analytes, el)[0]
        self.assertEqual(out_ri.y_unit, "µRIU")
        ri_sig = out_ri.signals["RID Ch1"]
        # Negatif çözücü boşluk piki t0 civarında görülür
        t0_mask = np.abs(out_ri.time_min - el.dead_time_min) < 0.25
        self.assertLess(float(np.min(ri_sig[t0_mask])), -5.0)

        # Isotope cluster check
        cluster = compute_isotope_cluster("C8H10N4O2", 194.0804, charge=1)
        self.assertGreaterEqual(len(cluster), 2)
        self.assertAlmostEqual(cluster[0][0], 195.0877, delta=0.01)

        # uwu-MS1 SCAN
        det_scan = DetectorMethod(
            detector_type="uwu-MS1", ms_mode="SCAN", ms_mz_start=100.0, ms_mz_end=250.0
        )
        out_scan = DetectorBus.run_detectors(_base_method(det_scan), analytes, el)[0]
        self.assertEqual(out_scan.y_unit, "cps")
        self.assertIsNotNone(out_scan.spectrum_matrix)

        # uwu-MS1 SIM for Caffeine m/z 195.09
        det_sim = DetectorMethod(
            detector_type="uwu-MS1", ms_mode="SIM", ms_sim_mz=[195.0877]
        )
        out_sim = DetectorBus.run_detectors(_base_method(det_sim), analytes, el)[0]
        self.assertIn("SIM m/z 195.09", out_sim.signals)

        # uwu-MS3 MRM + non-volatile buffer suppression
        tr = MRMTransition(195.0877, 138.0662, 22.0, name="Caffeine")
        det_mrm = DetectorMethod(
            detector_type="uwu-MS3", ms_mode="MRM", ms_mrm_transitions=[tr]
        )
        out_mrm_ok = DetectorBus.run_detectors(_base_method(det_mrm, volatile=True), analytes, el)[0]
        out_mrm_sup = DetectorBus.run_detectors(_base_method(det_mrm, volatile=False), analytes, el)[0]
        self.assertTrue(out_mrm_sup.warnings)
        max_ok = float(np.max(out_mrm_ok.signals[out_mrm_ok.channel_labels[0]]))
        max_sup = float(np.max(out_mrm_sup.signals[out_mrm_sup.channel_labels[0]]))
        self.assertGreater(max_ok, max_sup * 4.0)


class TestPhase1BFaultEngine(unittest.TestCase):
    def test_fault_signatures_across_root_causes(self) -> None:
        analytes = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"][:2]
        m = _base_method(DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=254.0))

        el_clean = simulate_elution_profiles(m, analytes)
        out_clean = DetectorBus.run_detectors(m, analytes, el_clean)[0].signals["Ch1 (254 nm)"]

        # 1) Post-injector leak -> sensitivity drop
        f_post = FaultConfig(post_injector_leak_frac=0.5)
        el_post = simulate_elution_profiles(m, analytes, faults=f_post)
        out_post = DetectorBus.run_detectors(m, analytes, el_post, faults=f_post)[0].signals["Ch1 (254 nm)"]
        self.assertLess(float(np.max(out_post)), float(np.max(out_clean)) * 0.65)

        # 2) Frit clog -> high pressure + split peak (2 local maxima near Caffeine peak)
        f_clog = FaultConfig(frit_or_column_clog=0.5)
        el_clog = simulate_elution_profiles(m, analytes, faults=f_clog)
        self.assertGreater(el_clog.avg_pressure_mpa, el_clean.avg_pressure_mpa * 3.0)
        caf_trace = el_clog.analyte_traces["Caffeine"]
        local_max_count = int(
            np.sum((caf_trace[1:-1] > caf_trace[:-2]) & (caf_trace[1:-1] > caf_trace[2:]) & (caf_trace[1:-1] > 0.05))
        )
        self.assertGreaterEqual(local_max_count, 2)

        # 3) Insufficient equilibration -> baseline drift
        f_eq = FaultConfig(insufficient_equilibration=0.9)
        el_eq = simulate_elution_profiles(m, analytes, faults=f_eq)
        out_eq = DetectorBus.run_detectors(m, analytes, el_eq, faults=f_eq)[0].signals["Ch1 (254 nm)"]
        self.assertGreater(float(out_eq[0]), 2.5)

        # 4) Aged lamp -> higher baseline noise & lower UV signal
        f_lamp = FaultConfig(immiscible_or_aged_lamp=0.9)
        out_lamp = DetectorBus.run_detectors(m, analytes, el_clean, faults=f_lamp)[0].signals["Ch1 (254 nm)"]
        self.assertGreater(float(np.std(out_lamp[-60:])), float(np.std(out_clean[-60:])) * 2.5)

        # 5) Late-eluting carryover -> extra ghost peak
        f_ghost = FaultConfig(late_eluting_carryover=True)
        el_ghost = simulate_elution_profiles(m, analytes, faults=f_ghost)
        self.assertIn("Ghost (Late-Eluting)", el_ghost.analyte_traces)
        self.assertGreater(float(np.max(el_ghost.analyte_traces["Ghost (Late-Eluting)"])), 0.1)

        # 6) Needle blocked -> zero analyte peaks, normal pressure
        f_needle = FaultConfig(needle_blocked=True)
        el_needle = simulate_elution_profiles(m, analytes, faults=f_needle)
        self.assertAlmostEqual(el_needle.avg_pressure_mpa, el_clean.avg_pressure_mpa, places=2)
        self.assertEqual(float(np.max(el_needle.total_trace)), 0.0)


class TestPhase1BHeadlessUI(unittest.TestCase):
    def test_detector_switching_and_fault_toggles(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.hardware_rack import HardwarePhysicsWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = HardwarePhysicsWindow()

        expected_units = {
            "uwu-UV": "mAU",
            "uwu-PDA": "mAU",
            "uwu-FL": "RFU",
            "uwu-RI": "µRIU",
            "uwu-MS1": "cps",
            "uwu-MS3": "cps",
        }
        for det_name, unit in expected_units.items():
            win.rack.detector_combo.setCurrentText(det_name)
            app.processEvents()
            self.assertIsNotNone(win.last_detector_output)
            self.assertEqual(win.last_detector_output.detector_type, det_name)
            self.assertEqual(win.last_detector_output.y_unit, unit)

        # Ghost peak + needle blocked toggles
        win.chk_ghost.setChecked(True)
        app.processEvents()
        self.assertTrue(any(p.analyte == "Ghost (Late-Eluting)" for p in win.last_result.peaks))

        win.chk_ghost.setChecked(False)
        win.chk_needle.setChecked(True)
        app.processEvents()
        self.assertEqual(float(np.max(win.last_result.total_trace)), 0.0)

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
