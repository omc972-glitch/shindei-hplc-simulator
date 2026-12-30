"""Faz 5: Genişletilmiş Analit/Örnek Oluşturucu, Kolon Repertuvarı, Faz Seçiciliği ve LOD/LOQ Miktar Tayini Testleri."""

from __future__ import annotations

import os
import unittest

from hplc_sim.core import (
    ANALYTE_LIBRARY,
    COLUMN_PRESETS,
    METHOD_PRESETS,
    SAMPLE_MIXES,
    Analyte,
    ColumnSpec,
    DetectorMethod,
    MethodFile,
    OvenMethod,
    PumpMethod,
    build_calibration_rack,
    compute_gravimetric_conc_mg_l,
    register_custom_analyte,
    register_custom_column,
    register_custom_mix,
)
from hplc_sim.physics.chromatography import predict_retention_time_min, van_deemter_plates


class TestPhase5LibraryAndPhysics(unittest.TestCase):
    def test_expanded_library_columns_custom_registration_and_gravimetric_prep(self) -> None:
        self.assertGreaterEqual(len(ANALYTE_LIBRARY), 24)
        self.assertGreaterEqual(len(SAMPLE_MIXES), 7)
        self.assertGreaterEqual(len(COLUMN_PRESETS), 12)
        self.assertGreaterEqual(len(METHOD_PRESETS), 10)
        for m in METHOD_PRESETS.values():
            m.validate()

        stock, df = compute_gravimetric_conc_mg_l(mass_mg=25.0, flask_ml=100.0, aliquot_ml=1.0, final_ml=10.0)
        self.assertAlmostEqual(stock, 250.0, places=3)
        self.assertAlmostEqual(df, 10.0, places=3)
        with self.assertRaises(ValueError):
            compute_gravimetric_conc_mg_l(-5.0, 100.0)

        custom_an = Analyte(
            name="TestCustom-Acid",
            formula="C9H8O3",
            monoisotopic_mass=164.0473,
            log_kw=1.65,
            s_param=3.3,
            delta_h_kj_mol=-11.5,
            pka=4.1,
            charge_type="acid",
            uv_lambda_max_nm=260.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.2,
            conc_mg_l=20.0,
        )
        register_custom_analyte(custom_an)
        mix = register_custom_mix("Test-Özel-Mix", [ANALYTE_LIBRARY["Caffeine"], custom_an])
        self.assertEqual(len(mix), 2)
        self.assertIn("Test-Özel-Mix", SAMPLE_MIXES)

        col = ColumnSpec(
            name="Test-Lab-C8-Custom 100x4.6",
            length_mm=100.0,
            id_mm=4.6,
            particle_um=2.7,
            stationary_phase="C8",
            particle_type="SPP",
            ph_min=2.0,
            ph_max=9.0,
        )
        register_custom_column(col)
        self.assertIn("Test-Lab-C8-Custom 100x4.6", COLUMN_PRESETS)

        rack = build_calibration_rack("Test-Özel-Mix", levels_pct=[25.0, 50.0, 100.0, 150.0], include_blind=True)
        self.assertEqual(len(rack), 7)
        self.assertEqual(rack[0].sample_type, "Blank")
        self.assertTrue(rack[-1].is_blind_unknown)

    def test_stationary_phase_selectivity_coreshell_and_hilic_physics(self) -> None:
        but = ANALYTE_LIBRARY["Butylparaben"]
        m_c18 = MethodFile(
            name="T_C18",
            stop_time_min=18.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=45.0),
            oven=OvenMethod(temp_c=40.0),
            detectors=[DetectorMethod()],
            column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
        )
        m_c8 = MethodFile(
            name="T_C8",
            stop_time_min=18.0,
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=45.0),
            oven=OvenMethod(temp_c=40.0),
            detectors=[DetectorMethod()],
            column=COLUMN_PRESETS["kalinka kek C8 150x4.6 (5um, Type B)"],
        )
        tr_c18, _ = predict_retention_time_min(but, m_c18, 1.0)
        tr_c8, _ = predict_retention_time_min(but, m_c8, 1.0)
        self.assertLess(tr_c8, tr_c18)

        # Core-Shell (SPP) vs eşdeğer FPP daha yüksek teorik plaka N vermeli
        c_fpp = ColumnSpec(name="FPP", length_mm=100.0, id_mm=4.6, particle_um=2.7, particle_type="FPP")
        c_spp = ColumnSpec(name="SPP", length_mm=100.0, id_mm=4.6, particle_um=2.7, particle_type="SPP")
        n_fpp, _, _ = van_deemter_plates(c_fpp, 1.0, 40.0)
        n_spp, _, _ = van_deemter_plates(c_spp, 1.0, 40.0)
        self.assertGreater(n_spp, n_fpp * 1.2)

        # HILIC modu: yüksek organikte (%80 ACN) şeker alıkonması düşük organik (%40 ACN)'den uzun olmalı
        suc = ANALYTE_LIBRARY["Sucrose"]
        col_hilic = COLUMN_PRESETS["kalinka kek NH2 / HILIC 150x4.6 (5um)"]
        m_h80 = MethodFile(
            name="HILIC_80",
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=80.0),
            oven=OvenMethod(temp_c=35.0),
            detectors=[DetectorMethod(detector_type="uwu-RI")],
            column=col_hilic,
        )
        m_h40 = MethodFile(
            name="HILIC_40",
            pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=40.0),
            oven=OvenMethod(temp_c=35.0),
            detectors=[DetectorMethod(detector_type="uwu-RI")],
            column=col_hilic,
        )
        tr_80, _ = predict_retention_time_min(suc, m_h80, 1.0)
        tr_40, _ = predict_retention_time_min(suc, m_h40, 1.0)
        self.assertGreater(tr_80, tr_40)


class TestPhase5HeadlessQuantUI(unittest.TestCase):
    def test_calibration_lod_loq_and_custom_mix_quantitation_ui(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.labgotory_window import LabgotoryWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = LabgotoryWindow()
        win.show()
        app.processEvents()
        self.assertLessEqual(win.minimumSizeHint().width(), 1050)
        self.assertLessEqual(win.minimumSizeHint().height(), 650)

        # Özel karışım & özel kolon ekle ve UI kombolarını güncelle
        mix_name = "Özel-Kafein-Naproksen"
        register_custom_mix(mix_name, [ANALYTE_LIBRARY["Caffeine"], ANALYTE_LIBRARY["Naproxen"]])
        custom_col = ColumnSpec(
            name="Lab-C8-Custom 100x4.6",
            length_mm=100.0,
            id_mm=4.6,
            particle_um=2.7,
            stationary_phase="C8",
            particle_type="SPP",
            max_pressure_mpa=45.0,
        )
        register_custom_column(custom_col)
        win.col_preset_combo.addItem(custom_col.name)
        win.rack.refresh_column_choices(custom_col.name)
        win.col_preset_combo.setCurrentText(custom_col.name)
        win.det_wl1_spin.setValue(245.0)
        win.pump_b_spin.setValue(35.0)
        win.stop_time_spin.setValue(12.0)

        win.vial_panel.refresh_mix_choices(mix_name)
        win.vial_panel.mixLibraryChanged.emit(mix_name)
        win.vial_panel.vials = build_calibration_rack(mix_name, include_blind=True, blind_true_pct=96.0)
        win.vial_panel._refresh_vial_table(select_row=0)
        win.vial_panel.vialsChanged.emit()
        app.processEvents()

        win.btn_download.click()
        app.processEvents()

        win.vial_panel.btn_qc_batch.click()
        app.processEvents()
        win.btn_batch_start.click()
        app.processEvents()

        win.set_workspace_mode("postrun")
        blind_idx = next(
            i for i, r in enumerate(win.acquired_runs) if r.vial is not None and r.vial.is_blind_unknown
        )
        win.data_list.setCurrentRow(blind_idx)
        app.processEvents()

        self.assertGreater(len(win.last_curves), 0)
        for curve in win.last_curves.values():
            self.assertGreater(curve.r_squared, 0.99)
            self.assertGreaterEqual(curve.lod_mg_l, 0.0)
            self.assertGreaterEqual(curve.loq_mg_l, curve.lod_mg_l)
        self.assertGreater(win.cal_panel.quant_table.rowCount(), 0)
        self.assertIn("LOD", win.cal_panel.lbl_curve_eq.text())

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
