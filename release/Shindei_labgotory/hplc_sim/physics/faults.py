"""9 fiziksel kök nedenli HPLC arıza yapılandırması ve özet yardımcıları."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class FaultConfig:
    """Shindei LC Troubleshooting rehberindeki 15 semptomu üreten fiziksel kök nedenler."""

    purge_valve_open: bool = False
    pump_air_bubble: float = 0.0  # 0.0 - 1.0 (ripple + RT kayması + gürültü)
    check_valve_fouled: float = 0.0  # 0.0 - 1.0 (strok basınç dalgalanması + RT kayması)
    pre_column_leak_frac: float = 0.0  # 0.0 - 0.8 (düşük basınç + RT uzaması)
    post_injector_leak_frac: float = 0.0  # 0.0 - 0.8 (duyarlılık/alan kaybı)
    frit_or_column_clog: float = 0.0  # 0.0 - 1.0 (yüksek basınç + >=0.25 ise split peak)
    insufficient_equilibration: float = 0.0  # 0.0 - 1.0 (baseline drift + erken RT kayması)
    column_void_or_wrong_pH: float = 0.0  # 0.0 - 1.0 (N düşüşü + şiddetli tailing)
    immiscible_or_aged_lamp: float = 0.0  # 0.0 - 1.0 (yüksek gürültü, spike, düşük UV kazancı)
    late_eluting_carryover: bool = False  # önceki enjeksiyondan ghost/ekstra pik
    needle_blocked: bool = False  # tıkalı iğne -> numune yok, basınç normal

    def any_active(self) -> bool:
        return any(
            [
                self.purge_valve_open,
                self.pump_air_bubble > 0.0,
                self.check_valve_fouled > 0.0,
                self.pre_column_leak_frac > 0.0,
                self.post_injector_leak_frac > 0.0,
                self.frit_or_column_clog > 0.0,
                self.insufficient_equilibration > 0.0,
                self.column_void_or_wrong_pH > 0.0,
                self.immiscible_or_aged_lamp > 0.0,
                self.late_eluting_carryover,
                self.needle_blocked,
            ]
        )


def active_fault_summary(faults: FaultConfig) -> list[str]:
    """Aktif fiziksel arızaların okunabilir Türkçe etiketlerini döner."""
    tags: list[str] = []
    if faults.purge_valve_open:
        tags.append("Purge Vanası Açık")
    if faults.pump_air_bubble > 0:
        tags.append(f"Hava Kabarcığı ({faults.pump_air_bubble:.0%})")
    if faults.check_valve_fouled > 0:
        tags.append(f"Kirli Çekvalf ({faults.check_valve_fouled:.0%})")
    if faults.pre_column_leak_frac > 0:
        tags.append(f"Ön-Kolon Sızıntısı ({faults.pre_column_leak_frac:.0%})")
    if faults.post_injector_leak_frac > 0:
        tags.append(f"Enj. Sonrası Sızıntı ({faults.post_injector_leak_frac:.0%})")
    if faults.frit_or_column_clog > 0:
        tags.append(f"Frit/Kolon Tıkanması ({faults.frit_or_column_clog:.0%})")
    if faults.insufficient_equilibration > 0:
        tags.append(f"Yetersiz Dengeleme ({faults.insufficient_equilibration:.0%})")
    if faults.column_void_or_wrong_pH > 0:
        tags.append(f"Kolon Boşluğu / Yanlış pH ({faults.column_void_or_wrong_pH:.0%})")
    if faults.immiscible_or_aged_lamp > 0:
        tags.append(f"Yaşlı Lamba / Karışmayan Faz ({faults.immiscible_or_aged_lamp:.0%})")
    if faults.late_eluting_carryover:
        tags.append("Geç Elüe Carryover (Ghost Pik)")
    if faults.needle_blocked:
        tags.append("Tıkalı İğne")
    return tags
