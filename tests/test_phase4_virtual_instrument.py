"""Faz 4: pampam uwu-S1 Sanal Cihaz Durum Modeli ve Çift Yönlü labgotory Senkronizasyon Testleri."""

from __future__ import annotations

import os
import unittest

from hplc_sim.core import InstrumentState, PampamInstrument


class TestPhase4PampamInstrumentState(unittest.TestCase):
    def test_pampam_instrument_interlocks_purge_and_solvent_consumption(self) -> None:
        inst = PampamInstrument()
        self.assertTrue(inst.all_modules_powered())
        self.assertEqual(inst.can_download(), (True, None))
        self.assertEqual(inst.can_run_acquisition(), (True, None))

        # 1) SIL kapısı açık veya rack oturmamış -> SAFETY_LOCK
        inst.sil_door_open = True
        ok, msg = inst.can_run_acquisition()
        self.assertFalse(ok)
        self.assertIn("uwu-AS1", msg or "")
        inst.sil_door_open = False

        inst.rack_seated = False
        ok, msg = inst.can_run_acquisition()
        self.assertFalse(ok)
        self.assertIn("Rack", msg or "")
        inst.rack_seated = True

        # 2) Kolon sökülü -> Hata
        inst.column_installed = False
        ok, msg = inst.can_run_acquisition()
        self.assertFalse(ok)
        self.assertIn("uwu-Ov1", msg or "")
        inst.column_installed = True

        # 3) Fırın kapısı açıkken etkin sıcaklık düşer
        inst.set_temp_c = 40.0
        inst.oven_door_open = True
        self.assertLess(inst.effective_oven_temp_c(), 40.0)
        inst.oven_door_open = False
        self.assertEqual(inst.effective_oven_temp_c(), 40.0)

        # 4) Pompa kapalı -> Hata
        inst.pump_on = False
        ok, _ = inst.can_run_acquisition()
        self.assertFalse(ok)
        inst.pump_on = True

        # 5) Purge vanası kapalıyken pompa purge reddedilir; açılınca gerçekleşir
        ok_p, _ = inst.perform_pump_purge()
        self.assertFalse(ok_p)
        inst.purge_valve_open = True
        a_before = inst.bottle_a_ml
        w_before = inst.waste_ml
        ok_p, _ = inst.perform_pump_purge()
        self.assertTrue(ok_p)
        self.assertLess(inst.bottle_a_ml, a_before)
        self.assertEqual(inst.waste_ml, round(w_before + 10.0, 2))
        inst.purge_valve_open = False

        # 6) Analiz tüketimi ve şişe doldurma/boşaltma
        a0, b0, r0, w0 = inst.bottle_a_ml, inst.bottle_b_ml, inst.rinse_ml, inst.waste_ml
        inst.consume_for_run(flow_ml_min=1.0, duration_min=10.0, b_conc_pct=40.0, did_inject=True)
        self.assertAlmostEqual(inst.bottle_a_ml, a0 - 6.0, places=2)
        self.assertAlmostEqual(inst.bottle_b_ml, b0 - 4.0, places=2)
        self.assertAlmostEqual(inst.rinse_ml, r0 - 0.5, places=2)
        self.assertAlmostEqual(inst.waste_ml, w0 + 10.5, places=2)

        inst.waste_ml = inst.max_waste_ml
        ok, msg = inst.can_run_acquisition()
        self.assertFalse(ok)
        self.assertIn("Atık", msg or "")

        inst.refill_bottles()
        self.assertEqual(inst.bottle_a_ml, inst.max_bottle_ml)
        self.assertEqual(inst.waste_ml, 0.0)
        self.assertEqual(len(inst.startup_checklist()), 7)

        # 7) Tüm güç kapalı -> POWER_OFF & Download/Run engeli
        inst.power_all(False)
        self.assertFalse(inst.all_modules_powered())
        self.assertEqual(inst.active_state, InstrumentState.POWER_OFF)
        self.assertFalse(inst.can_download()[0])
        self.assertFalse(inst.can_run_acquisition()[0])
        inst.power_all(True)
        self.assertTrue(inst.all_modules_powered())


class TestPhase4VirtualInstrumentHeadlessUI(unittest.TestCase):
    def test_virtual_instrument_bidirectional_labgotory_sync_and_wayland_size(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6 import QtWidgets
        from hplc_sim.ui.labgotory_window import LabgotoryWindow

        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        win = LabgotoryWindow()
        win.show()
        app.processEvents()
        self.assertTrue(win.hw_dock.isVisible())
        self.assertLessEqual(win.minimumSizeHint().width(), 1050)
        self.assertLessEqual(win.minimumSizeHint().height(), 650)

        # QDockWidget::startDrag Wayland segfault koruması: log_dock sürüklenemez ve floating olamaz
        feats = win.log_dock.features()
        self.assertFalse(bool(feats & QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable))
        self.assertFalse(bool(feats & QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable))

        # Cihaz panelini bağımsız pencereye ayır ve tekrar splitter içine bağla
        win.btn_float_hw.click()
        app.processEvents()
        self.assertIsNotNone(win._hw_float_win)
        self.assertFalse(win.hw_dock.isVisible())
        win.btn_float_hw.click()
        app.processEvents()
        self.assertIsNone(win._hw_float_win)
        self.assertTrue(win.hw_dock.isVisible())

        # 1) uwu-AS1 kapısı açılınca Single Start engellenir; kapatılıp Vial #4 seçilince çalışır ve solvent harcar
        win.rack.btn_sil_door.click()
        app.processEvents()
        self.assertTrue(win.instrument.sil_door_open)
        prev_runs = len(win.acquired_runs)
        win.btn_single_start.click()
        app.processEvents()
        self.assertEqual(len(win.acquired_runs), prev_runs)

        # Vial #4 seçip kapıyı kapat
        v4_btn = next(b for b in win.rack.sil_bay._vial_buttons if int(b.property("vial_num")) == 4)
        v4_btn.click()
        app.processEvents()
        self.assertEqual(win.instrument.active_vial, 4)

        win.rack.btn_sil_door.click()
        app.processEvents()
        self.assertFalse(win.instrument.sil_door_open)

        a_before = win.instrument.bottle_a_ml
        w_before = win.instrument.waste_ml
        win.btn_single_start.click()
        app.processEvents()
        self.assertEqual(len(win.acquired_runs), prev_runs + 1)
        self.assertLess(win.instrument.bottle_a_ml, a_before)
        self.assertGreater(win.instrument.waste_ml, w_before)

        # 2) Purge vanası açılınca basınç ~0 MPa'ya düşer; hızlı pompa purge hava kabarcığını temizler
        win.chk_air.setChecked(True)
        win.rack.btn_valve.click()
        app.processEvents()
        self.assertTrue(win.instrument.purge_valve_open)
        self.assertLess(win.instrument.pressure_mpa, 0.5)

        win.rack.btn_quick_pump_purge.click()
        app.processEvents()
        self.assertFalse(win.chk_air.isChecked())
        win.rack.btn_valve.click()
        app.processEvents()
        self.assertGreater(win.instrument.pressure_mpa, 1.0)

        # 3) uwu-Ov1 kapısı açılınca etkin sıcaklık düşer
        win.rack.btn_oven_door.click()
        app.processEvents()
        self.assertTrue(win.instrument.oven_door_open)
        self.assertLess(win.instrument.effective_oven_temp_c(), win.instrument.set_temp_c)
        win.rack.btn_oven_door.click()
        app.processEvents()

        # 4) Dedektör ön panel lambası kapatılınca UI det_lamp_combo -> OFF olur
        win.rack.btn_lamp.click()
        app.processEvents()
        self.assertEqual(win.det_lamp_combo.currentText(), "OFF")
        win.rack.btn_lamp.click()
        app.processEvents()
        self.assertEqual(win.det_lamp_combo.currentText(), "D2")

        # 5) Tüm Güç OFF -> uwu-Ctl offline & Download reddedilir; tekrar ON -> READY
        win.rack.btn_power_all.click()
        app.processEvents()
        self.assertFalse(win.instrument.cbm_power)
        self.assertFalse(win._download_method(log_it=False))
        win.rack.btn_power_all.click()
        app.processEvents()
        self.assertTrue(win.instrument.cbm_power)
        self.assertTrue(win._download_method(log_it=False))

        # 6) Preset seçip Download edince VFD okumaları güncellenir
        win.preset_combo.setCurrentText("Koruyucu-Gradyan (LPGE 25→85% ACN)")
        win.btn_download.click()
        app.processEvents()
        self.assertIn("25.0%", win.rack.pump_lcd.text())

        win.close()
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
