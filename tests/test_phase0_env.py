"""Faz 0 ortam doğrulama, veri modelleri ve headless Qt smoke testleri."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from hplc_sim.core import (
    BatchFile,
    BatchRow,
    ColumnSpec,
    DetectorMethod,
    GradientStep,
    InstrumentState,
    MRMTransition,
    MethodFile,
    PumpMethod,
    SimulationClock,
)


class TestPhase0ModelsAndClock(unittest.TestCase):
    def test_simulation_clock(self) -> None:
        clk = SimulationClock(speed_multiplier=10.0)
        dt = clk.advance(1.5)
        self.assertAlmostEqual(dt, 15.0)
        self.assertAlmostEqual(clk.elapsed_sec, 15.0)
        self.assertAlmostEqual(clk.elapsed_min, 0.25)

        clk.pause()
        self.assertEqual(clk.advance(5.0), 0.0)
        self.assertEqual(clk.step_virtual(5.0), 0.0)

        clk.resume()
        self.assertEqual(clk.step_virtual(45.0), 45.0)
        self.assertAlmostEqual(clk.elapsed_min, 1.0)
        clk.reset()
        self.assertEqual(clk.elapsed_sec, 0.0)

    def test_pump_and_gradient_rules(self) -> None:
        pump = PumpMethod(mode="low_pressure_gradient", b_conc=20.0, c_conc=10.0, d_conc=5.0)
        self.assertAlmostEqual(pump.a_conc, 65.0)
        pump.validate()

        bad_pump = PumpMethod(b_conc=70.0, c_conc=40.0)
        with self.assertRaises(ValueError):
            bad_pump.validate()

        with self.assertRaises(ValueError):
            GradientStep(time_min=0.0, module="Pumps", action="B.CONC", value=20.0).validate()

        GradientStep(time_min=0.01, module="Pumps", action="B.CONC", value=20.0).validate()

    def test_detector_validation_rules(self) -> None:
        # uwu-UV dual mode: same band passes, cross-band fails
        DetectorMethod(
            detector_type="uwu-UV", wavelength_ch1_nm=220.0, wavelength_ch2_nm=254.0
        ).validate("isocratic")

        with self.assertRaises(ValueError):
            DetectorMethod(
                detector_type="uwu-UV", wavelength_ch1_nm=254.0, wavelength_ch2_nm=450.0
            ).validate("isocratic")

        # uwu-RI only allowed in isocratic mode
        DetectorMethod(detector_type="uwu-RI").validate("isocratic")
        with self.assertRaises(ValueError):
            DetectorMethod(detector_type="uwu-RI").validate("low_pressure_gradient")

    def test_ms_detector_rules_and_roundtrip(self) -> None:
        # uwu-MS1 supports SCAN/SIM, rejects MRM
        DetectorMethod(detector_type="uwu-MS1", ms_mode="SCAN").validate("isocratic", True)
        DetectorMethod(detector_type="uwu-MS1", ms_mode="SIM", ms_sim_mz=[195.0877]).validate(
            "low_pressure_gradient", True
        )
        with self.assertRaises(ValueError):
            DetectorMethod(
                detector_type="uwu-MS1",
                ms_mode="MRM",
                ms_mrm_transitions=[MRMTransition(195.1, 138.1, 20.0)],
            ).validate("isocratic", True)

        # uwu-MS3 rejects non-volatile buffer
        ms8060 = DetectorMethod(
            detector_type="uwu-MS3",
            ms_mode="MRM",
            ms_mrm_transitions=[MRMTransition(195.1, 138.1, 22.0, name="Caffeine")],
        )
        ms8060.validate("low_pressure_gradient", True)
        with self.assertRaises(ValueError):
            ms8060.validate("isocratic", False)

        # Fluidic series order: UV -> MS OK; MS (no split) -> UV fails; MS (split < 1.0) -> UV OK
        MethodFile(detectors=[DetectorMethod("uwu-UV"), ms8060]).validate()
        with self.assertRaises(ValueError):
            MethodFile(detectors=[ms8060, DetectorMethod("uwu-UV")]).validate()

        ms_split = DetectorMethod(
            detector_type="uwu-MS3",
            ms_mode="MRM",
            ms_flow_split_ratio=0.2,
            ms_mrm_transitions=[MRMTransition(195.1, 138.1, 22.0, name="Caffeine")],
        )
        method = MethodFile(name="LCMS_Method", detectors=[ms_split, DetectorMethod("uwu-UV")])
        method.validate()
        loaded = MethodFile.from_json(method.to_json())
        self.assertIsInstance(loaded.detectors[0].ms_mrm_transitions[0], MRMTransition)
        self.assertEqual(loaded.detectors[0].ms_mrm_transitions[0].name, "Caffeine")

    def test_column_spec_and_json_roundtrip(self) -> None:
        col = ColumnSpec(length_mm=150.0, id_mm=4.6, particle_um=5.0, porosity=0.68)
        self.assertAlmostEqual(col.l_over_dp, 30000.0)
        self.assertAlmostEqual(col.column_volume_ml, 1.69514, places=4)

        method = MethodFile(
            name="Koruyucu-MT",
            stop_time_min=40.0,
            pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.0, b_conc=20.0),
            time_program=[
                GradientStep(0.10, "Pumps", "B.CONC", 20.0),
                GradientStep(20.0, "Pumps", "B.CONC", 50.0),
                GradientStep(40.01, "Controller", "Stop", 0.0),
            ],
        )
        method.validate()
        batch = BatchFile(
            name="QC_Batch",
            rows=[
                BatchRow(vial_num=1, sample_name="Standart-1", inj_volume_ul=30.0),
                BatchRow(vial_num=-1, sample_name="LowFlow", method_file="koruyucu-da.lcm.json"),
            ],
        )
        batch.validate()

        with tempfile.TemporaryDirectory() as tmp:
            mpath = method.save(Path(tmp) / "test.lcm.json")
            bpath = batch.save(Path(tmp) / "test.lcb.json")
            m_loaded = MethodFile.load(mpath)
            b_loaded = BatchFile.load(bpath)
            self.assertEqual(m_loaded.name, "Koruyucu-MT")
            self.assertEqual(len(m_loaded.time_program), 3)
            self.assertEqual(b_loaded.rows[1].vial_num, -1)
            self.assertIn(InstrumentState.READY, list(InstrumentState))


class TestPhase0HeadlessQtSmoke(unittest.TestCase):
    def test_smoke_window_and_pdf_writer(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtCore, QtGui, QtWidgets
        from hplc_sim.ui.smoke_window import LabgotorySmokeWindow, get_environment_report

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        report = get_environment_report()
        self.assertTrue(report["QPdfWriter_available"])

        win = LabgotorySmokeWindow()
        self.assertIn("Shindei labgotory", win.windowTitle())
        self.assertIsNotNone(win.plot_widget)

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "smoke.pdf"
            writer = QtGui.QPdfWriter(str(pdf_path))
            writer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.PageSizeId.A4))
            painter = QtGui.QPainter(writer)
            painter.drawText(QtCore.QRect(100, 100, 1000, 200), "Shindei labgotory Phase 0 PDF Check")
            painter.end()
            self.assertTrue(pdf_path.exists())
            self.assertGreater(pdf_path.stat().st_size, 0)

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
