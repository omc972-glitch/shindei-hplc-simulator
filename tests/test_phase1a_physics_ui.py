"""Faz 1A hidrolik, kromatografi fiziği ve interaktif pampam uwu-S1 UI testleri."""

from __future__ import annotations

import os
import unittest
from dataclasses import replace

import numpy as np

from hplc_sim.core.chemistry_db import COLUMN_PRESETS, SAMPLE_MIXES
from hplc_sim.core.models import GradientStep, MethodFile, OvenMethod, PumpMethod
from hplc_sim.physics import (
    compute_backpressure_mpa,
    emg_profile,
    evaluate_pressure_protection,
    mobile_phase_viscosity_mpa_s,
    peak_width_and_asymmetry,
    predict_retention_time_min,
)


class TestPhase1AHydraulics(unittest.TestCase):
    def test_viscosity_meoh_peak_and_temperature_effect(self) -> None:
        v_water = mobile_phase_viscosity_mpa_s(25.0, 0.0, "MeOH")
        v_meoh45 = mobile_phase_viscosity_mpa_s(25.0, 45.0, "MeOH")
        v_acn50 = mobile_phase_viscosity_mpa_s(25.0, 50.0, "ACN")
        self.assertGreater(v_meoh45, v_water * 1.5)
        self.assertLess(v_acn50, v_water)

        v_hot = mobile_phase_viscosity_mpa_s(60.0, 45.0, "MeOH")
        self.assertLess(v_hot, v_meoh45)

    def test_darcy_particle_scaling_and_purge_valve(self) -> None:
        c5 = COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"]
        c2 = COLUMN_PRESETS["kalinka kek 100x3.0 (2.2um, 60 MPa)"]
        p5 = compute_backpressure_mpa(1.0, c5, 40.0, 35.0, "ACN")
        p2 = compute_backpressure_mpa(1.0, c2, 40.0, 35.0, "ACN")
        self.assertGreater(p2.pressure_mpa, p5.pressure_mpa * 2.5)

        bypass = compute_backpressure_mpa(4.0, c5, 40.0, 35.0, purge_valve_open=True)
        self.assertTrue(bypass.purge_bypass)
        self.assertEqual(bypass.column_flow_ml_min, 0.0)
        self.assertLess(bypass.pressure_mpa, 0.3)

    def test_protection_rules(self) -> None:
        # Manual purge while drain valve closed > 2 MPa
        status, flow, msg = evaluate_pressure_protection(
            pressure_mpa=5.0,
            flow_ml_min=4.0,
            p_max_mpa=40.0,
            p_min_mpa=0.0,
            purging=True,
            purge_valve_open=False,
        )
        self.assertEqual(status, "ERROR")
        self.assertEqual(flow, 0.0)
        self.assertIn("OPEN DRAIN VALVE", msg or "")

        # uwu-S2 > 5 mL/min hard 22 MPa limit
        status2, _, _ = evaluate_pressure_protection(
            pressure_mpa=25.0,
            flow_ml_min=6.0,
            p_max_mpa=44.0,
            p_min_mpa=0.0,
            system_protect=False,
            profile="uwu-S2",
        )
        self.assertEqual(status2, "ERROR")

        # SYSTEM PROTECT halves flow instead of immediate stop
        status3, adj_flow, _ = evaluate_pressure_protection(
            pressure_mpa=45.0,
            flow_ml_min=2.0,
            p_max_mpa=40.0,
            p_min_mpa=0.0,
            system_protect=True,
        )
        self.assertEqual(status3, "PROTECT_HALVED")
        self.assertAlmostEqual(adj_flow, 1.0)


class TestPhase1AChromatography(unittest.TestCase):
    def test_rp_retention_gradient_aging_and_emg_area(self) -> None:
        parabens = SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"]
        butyl = parabens[-1]
        col = COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"]

        m_low_b = MethodFile(
            stop_time_min=20.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=35.0),
            oven=OvenMethod(temp_c=40.0),
            column=col,
        )
        m_high_b = MethodFile(
            stop_time_min=20.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=60.0),
            oven=OvenMethod(temp_c=40.0),
            column=col,
        )
        tr_low, k_low = predict_retention_time_min(butyl, m_low_b, 1.0)
        tr_high, _ = predict_retention_time_min(butyl, m_high_b, 1.0)
        self.assertLess(tr_high, tr_low)

        # Gradient speeds up butylparaben vs isocratic 35% B
        m_grad = MethodFile(
            stop_time_min=15.0,
            pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.0, b_conc=35.0),
            oven=OvenMethod(temp_c=40.0),
            time_program=[
                GradientStep(0.10, "Pumps", "B.CONC", 35.0),
                GradientStep(8.0, "Pumps", "B.CONC", 85.0),
            ],
            column=col,
        )
        tr_grad, _ = predict_retention_time_min(butyl, m_grad, 1.0)
        self.assertLess(tr_grad, tr_low)

        # Column aging drops k'
        aged_col = replace(col, age_column_volumes=1500.0, health=0.72)
        m_aged = replace(m_low_b, column=aged_col)
        _, k_aged = predict_retention_time_min(butyl, m_aged, 1.0)
        self.assertLess(k_aged, k_low)

        # Type A silica causes higher tailing tau for basic Lidocaine than Type B
        lido = SAMPLE_MIXES["Basic Pharma (Silanol Test)"][1]
        col_a = COLUMN_PRESETS["kalinka C18 250x4.6 (5um, Type A)"]
        _, tau_a = peak_width_and_asymmetry(lido, 5.0, 10000.0, col_a, 10.0, mobile_phase_ph=7.0)
        _, tau_b = peak_width_and_asymmetry(lido, 5.0, 10000.0, col, 10.0, mobile_phase_ph=7.0)
        self.assertGreater(tau_a, tau_b * 2.0)

        # EMG preserves area accurately (overflow-free even for large sigma/tau)
        t = np.linspace(0.0, 20.0, 4001)
        prof = emg_profile(t, t_r=6.0, sigma=0.08, tau=0.04, area=2.5)
        self.assertFalse(np.any(np.isnan(prof)))
        integral = float(np.trapezoid(prof, t))
        self.assertAlmostEqual(integral, 2.5, places=3)


class TestPhase1AHeadlessUI(unittest.TestCase):
    def test_hardware_physics_window_interactions(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.hardware_rack import HardwarePhysicsWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = HardwarePhysicsWindow()
        self.assertLessEqual(win.minimumSizeHint().width(), 1100)
        self.assertLessEqual(win.minimumSizeHint().height(), 680)
        self.assertIsNotNone(win.last_result)
        self.assertEqual(win.peak_table.rowCount(), 5)
        p_acn = win.last_result.avg_pressure_mpa
        self.assertGreater(p_acn, 1.0)

        # Switch organic solvent to MeOH -> higher viscosity -> higher backpressure
        win.rack.organic_combo.setCurrentText("MeOH")
        app.processEvents()
        p_meoh = win.last_result.avg_pressure_mpa
        self.assertGreater(p_meoh, p_acn)

        # Open purge valve -> bypasses column, pressure drops near 0
        win.rack.btn_valve.click()
        app.processEvents()
        self.assertLess(win.last_result.avg_pressure_mpa, 0.3)
        self.assertEqual(win.last_result.peaks[0].peak_conc_mg_l, 0.0)

        # Close purge valve and click PURGE -> triggers ERROR OPEN DRAIN VALVE
        win.rack.btn_valve.click()
        win.rack.btn_purge.click()
        app.processEvents()
        status_code, _, msg = win.last_status
        self.assertEqual(status_code, "ERROR")
        self.assertIn("OPEN DRAIN VALVE", msg or "")

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
