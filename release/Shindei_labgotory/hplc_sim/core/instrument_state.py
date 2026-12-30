"""Shindei pampam uwu-S1 sanal cihaz durum modeli ve fiziksel kilit (interlock) mantığı.

Standart HPLC donanım mimarisi ve akademik simülasyon kilit kuralları.

"""

from __future__ import annotations

from dataclasses import dataclass

from .models import InstrumentState


@dataclass
class PampamInstrument:
    """pampam uwu-S1 çift kule donanımının canlı fiziksel ikizi (7 modül)."""

    # 1) Solvent Tray (Mobil Faz A/B, Yıkama Şişesi ve Atık Kabı)
    bottle_a_ml: float = 920.0
    bottle_b_ml: float = 850.0
    rinse_ml: float = 480.0
    waste_ml: float = 120.0
    max_bottle_ml: float = 1000.0
    max_rinse_ml: float = 500.0
    max_waste_ml: float = 2000.0
    organic_solvent: str = "ACN"
    volatile_buffer: bool = True
    line_a_immersed: bool = True
    line_b_immersed: bool = True
    rinse_lines_immersed: bool = True

    # 2) uwu-Deg5 (5 Kanallı Online Degasser)
    dgu_power: bool = True
    vacuum_kpa: float = 3.8
    dgu_error: bool = False

    # 3) uwu-P1 (Solvent İletim Pompası)
    pump_power: bool = True
    pump_on: bool = True
    pump_purging: bool = False
    purge_valve_open: bool = False
    system_protect: bool = False
    flow_ml_min: float = 1.0
    b_conc: float = 35.0
    pressure_mpa: float = 7.4
    p_max_mpa: float = 40.0
    pump_purge_done: bool = True

    # 4) uwu-AS1 (Soğutmalı Oto-Örnekleyici)
    sil_power: bool = True
    sil_door_open: bool = False
    rack_seated: bool = True
    rack_type: str = "Rack 1.5mL 70 vials"
    cooler_temp_c: float = 15.0
    active_vial: int = 1
    inj_vol_ul: float = 10.0
    sil_purging: bool = False
    sil_rinsing: bool = False
    needle_pos: str = "HOME"  # "HOME" | "RINSE_PORT" | "VIAL" | "INJECT_PORT"
    sil_purge_done: bool = True

    # 5) uwu-Ctl / uwu-CtlL (Sistem Kontrolcü — Fiber Optik + LAN)
    cbm_power: bool = True
    pc_connected: bool = True
    remote_mode: bool = True
    active_state: InstrumentState = InstrumentState.READY
    last_message: str = "uwu-Ctl LINK OK — Sistem analize hazır."

    # 6) Modüler Dedektör Yuvası (uwu-UV / uwu-PDA / uwu-FL / uwu-RI / LCMS)
    det_power: bool = True
    detector_type: str = "uwu-UV"
    lamp_on: bool = True
    wavelength_nm: float = 254.0
    auto_zero_offset: float = 0.0
    current_signal: float = 0.0
    signal_unit: str = "mAU"
    cell_temp_c: float = 40.0

    # 7) uwu-Ov1 / uwu-Ov2 (Kolon Fırını — Ön Isıtma + Dikey Kolon + Sızıntı Sensörü)
    oven_power: bool = True
    oven_on: bool = True
    oven_door_open: bool = False
    column_installed: bool = True
    column_name: str = "kalinka C18 150x4.6 (5um, Type B)"
    set_temp_c: float = 40.0
    actual_temp_c: float = 40.0
    max_temp_c: float = 85.0
    leak_detected: bool = False

    def all_modules_powered(self) -> bool:
        """Ana güç düğmelerinin tamamının açık olup olmadığını döner."""
        return (
            self.dgu_power
            and self.pump_power
            and self.sil_power
            and self.cbm_power
            and self.det_power
            and self.oven_power
        )

    def power_all(self, on: bool) -> None:
        """Standart açılış güç sırasına uygun olarak tüm modülleri açar/kapatır."""
        self.dgu_power = on
        self.pump_power = on
        self.sil_power = on
        self.cbm_power = on
        self.det_power = on
        self.oven_power = on
        self.pc_connected = on
        if on:
            self.active_state = InstrumentState.READY if self.pump_on else InstrumentState.SLEEP
            self.last_message = "Güç açıldı (1-2 bip) → uwu-Ctl LINK OK, Sistem READY."
        else:
            self.pump_purging = False
            self.sil_purging = False
            self.active_state = InstrumentState.POWER_OFF
            self.last_message = "Tüm modüller kapatıldı (POWER OFF)."

    def effective_oven_temp_c(self) -> float:
        """Fırın kapalı veya kapısı açıksa kolonun maruz kaldığı etkin sıcaklığı döner."""
        if not self.oven_power or not self.oven_on:
            return 25.0
        if self.oven_door_open:
            return round(0.5 * self.set_temp_c + 12.5, 1)
        return round(self.set_temp_c, 1)

    def can_download(self) -> tuple[bool, str | None]:
        """labgotory → uwu-Ctl metot indirme önkoşulunu doğrular."""
        if not self.cbm_power or not self.pc_connected:
            return False, "uwu-Ctl kontrolcü kapalı veya PC bağlantısı yok! Önce güç düğmesini açın."
        return True, None

    def can_run_acquisition(
        self, b_conc_override: float | None = None, vial_num: int = 1
    ) -> tuple[bool, str | None]:
        """Enjeksiyon/analiz öncesi gerçek pampam fiziksel kilitlerini (interlock) denetler."""
        if not self.cbm_power or not self.pc_connected:
            return False, "uwu-Ctl sistem kontrolcü kapalı veya PC bağlantısı kesik!"
        if not (self.pump_power and self.sil_power and self.det_power):
            return False, "Gerekli donanım modüllerinden (uwu-P1 / uwu-AS1 / Dedektör) biri kapalı!"
        if self.sil_door_open:
            return False, "SAFETY_LOCK: uwu-AS1 kapısı açık! Enjeksiyon öncesi kapıyı kapatın."
        if not self.rack_seated:
            return False, "SAFETY_LOCK: uwu-AS1 vial tablası (Rack) yerine tam oturmamış!"
        if not self.column_installed:
            return False, "uwu-Ov1 içinde kolon takılı değil! Fırın kapısını açıp kolon takın."
        if not self.pump_on:
            return False, "uwu-P1 pompası kapalı (PUMP OFF)! Önce pompayı açın."
        if not self.line_a_immersed or self.bottle_a_ml <= 5.0:
            return False, "Mobil Faz A şişesi boş veya emiş hattı sıvı dışında!"

        eff_b = self.b_conc if b_conc_override is None else float(b_conc_override)
        if eff_b > 0.0 and (not self.line_b_immersed or self.bottle_b_ml <= 5.0):
            return False, "Mobil Faz B şişesi boş veya emiş hattı sıvı dışında!"
        if self.waste_ml >= self.max_waste_ml:
            return False, "Atık kabı (Waste) dolu! Analiz öncesi atığı boşaltın."
        return True, None

    def consume_for_run(
        self,
        flow_ml_min: float,
        duration_min: float,
        b_conc_pct: float,
        did_inject: bool,
        rinse_ul: float = 500.0,
    ) -> None:
        """Bir analiz boyunca tüketilen mobil fazı, yıkama sıvısını ve biriken atığı günceller."""
        total_ml = max(0.0, float(flow_ml_min) * float(duration_min))
        frac_b = max(0.0, min(1.0, float(b_conc_pct) / 100.0))
        used_a = total_ml * (1.0 - frac_b)
        used_b = total_ml * frac_b
        used_rinse = (max(0.0, float(rinse_ul)) / 1000.0) if did_inject else 0.0

        self.bottle_a_ml = round(max(0.0, self.bottle_a_ml - used_a), 2)
        self.bottle_b_ml = round(max(0.0, self.bottle_b_ml - used_b), 2)
        self.rinse_ml = round(max(0.0, self.rinse_ml - used_rinse), 2)
        self.waste_ml = round(min(self.max_waste_ml * 1.15, self.waste_ml + total_ml + used_rinse), 2)

    def refill_bottles(self) -> None:
        """Tüm solvent/yıkama şişelerini doldurur, hatları daldırır ve atık kabını boşaltır."""
        self.bottle_a_ml = self.max_bottle_ml
        self.bottle_b_ml = self.max_bottle_ml
        self.rinse_ml = self.max_rinse_ml
        self.waste_ml = 0.0
        self.line_a_immersed = True
        self.line_b_immersed = True
        self.rinse_lines_immersed = True
        self.last_message = "Mobil faz şişeleri (A/B) ve Rinse dolduruldu; Atık boşaltıldı."

    def perform_pump_purge(self) -> tuple[bool, str]:
        """Purge vanası 1 tur açıkken pompa hatlarından havayı tahliye eder."""
        if not self.pump_power:
            return False, "uwu-P1 güç düğmesi kapalı!"
        if not self.purge_valve_open:
            return False, "Önce uwu-P1 Drain/Purge vanasını 1 tur gevşeterek AÇIN!"
        if not self.line_a_immersed or self.bottle_a_ml < 10.0:
            return False, "Purge için A şişesinde en az 10 mL solvent ve daldırılmış hat gereklidir!"

        frac_b = max(0.0, min(1.0, self.b_conc / 100.0))
        if frac_b > 0.0 and (not self.line_b_immersed or self.bottle_b_ml < 10.0 * frac_b):
            return False, "Purge için B şişesinde yeterli solvent yok!"

        self.bottle_a_ml = round(max(0.0, self.bottle_a_ml - 10.0 * (1.0 - frac_b)), 2)
        self.bottle_b_ml = round(max(0.0, self.bottle_b_ml - 10.0 * frac_b), 2)
        self.waste_ml = round(min(self.max_waste_ml * 1.15, self.waste_ml + 10.0), 2)
        self.pump_purge_done = True
        self.last_message = "uwu-P1 Pompa Purge tamam (10 mL atığa tahliye edildi). Vanayı kapatın."
        return True, self.last_message

    def perform_autosampler_purge(self) -> tuple[bool, str]:
        """uwu-AS1 yıkama şişesinden 25 dk eşdeğeri hızlı purge yapar."""
        if not self.sil_power:
            return False, "uwu-AS1 güç düğmesi kapalı!"
        if not self.rinse_lines_immersed or self.rinse_ml < 15.0:
            return False, "Rinse şişesinde en az 15 mL İPA:Su (1:1) ve daldırılmış boru gereklidir!"
        self.rinse_ml = round(max(0.0, self.rinse_ml - 15.0), 2)
        self.waste_ml = round(min(self.max_waste_ml * 1.15, self.waste_ml + 15.0), 2)
        self.sil_purge_done = True
        self.needle_pos = "RINSE_PORT"
        self.last_message = "uwu-AS1 Autosampler Purge tamam (15 mL İPA:Su yıkaması yapıldı)."
        return True, self.last_message

    def startup_checklist(self) -> list[tuple[str, bool, str]]:
        """Başlangıç hazırlık kontrol listesi (Etiket, Tamam?, Detay)."""
        return [
            ("Modül Gücü & uwu-Ctl", self.all_modules_powered() and self.pc_connected, "PC son sırada bağlı"),
            (
                "Solvent & Rinse Seviyesi",
                self.bottle_a_ml > 50.0 and self.bottle_b_ml > 50.0 and self.rinse_ml > 20.0 and self.waste_ml < self.max_waste_ml,
                f"A:{self.bottle_a_ml:.0f} B:{self.bottle_b_ml:.0f} R:{self.rinse_ml:.0f} mL",
            ),
            ("Pompa Purge & Vana", self.pump_purge_done and not self.purge_valve_open, "Purge tamam, vana kapalı"),
            ("Kolon Montajı (↑ Akış)", self.column_installed and not self.oven_door_open, self.column_name[:22]),
            ("uwu-AS1 Kapı & Tabla", not self.sil_door_open and self.rack_seated, self.rack_type),
            ("Dedektör & Lamba", self.det_power and (self.lamp_on or self.detector_type in ("uwu-RI", "uwu-MS1", "uwu-MS3")), self.detector_type),
            ("uwu-Ov1 Fırın & Sızıntı", self.oven_power and not self.leak_detected, f"{self.effective_oven_temp_c():.1f} °C"),
        ]
