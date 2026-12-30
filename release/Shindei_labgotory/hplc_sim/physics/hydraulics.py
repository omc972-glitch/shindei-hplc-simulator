"""HPLC hidrolik akış, viskozite, Darcy/Kozeny-Carman geri basınç ve koruma mantığı."""

from __future__ import annotations

import math
from dataclasses import dataclass

from ..core.models import ColumnSpec


@dataclass(frozen=True)
class HydraulicState:
    """Anlık hidrolik ve basınç koruma durumu."""

    pressure_mpa: float
    column_flow_ml_min: float
    viscosity_mpa_s: float
    purge_bypass: bool
    warning: str | None = None
    error_code: str | None = None
    adjusted_flow_ml_min: float = 0.0


def mobile_phase_viscosity_mpa_s(
    temp_c: float, phi_b: float, organic: str = "ACN"
) -> float:
    """Su/ACN veya Su/MeOH karışımı için sıcaklık ve %B bağımlı viskozite (mPa·s) hesaplar.

    - Su (25 °C): ~0.89 mPa·s
    - Su/ACN (25 °C): %15 civarında hafif artış (~0.97), sonra %100 ACN'de ~0.34 mPa·s'e düşüş
    - Su/MeOH (25 °C): %40–45 MeOH civarında karakteristik ~1.62 mPa·s tepe noktası, %100 MeOH'da ~0.55
    """
    frac = max(0.0, min(1.0, phi_b / 100.0))
    org = organic.upper()

    if org == "MEOH":
        # Su (0.89) -> tepe ~1.62 @ 0.43 -> MeOH (0.55)
        base_lin = 0.89 * (1.0 - frac) + 0.55 * frac
        excess = 0.88 * math.exp(-((frac - 0.43) / 0.27) ** 2)
        visc_25 = base_lin + excess
    else:
        # ACN: Su (0.89) -> hafif omuz @ 0.16 (~0.97) -> ACN (0.34)
        base_lin = 0.89 * (1.0 - frac) + 0.34 * frac
        excess = 0.17 * math.exp(-((frac - 0.16) / 0.20) ** 2)
        visc_25 = base_lin + excess

    t_k = max(273.15, temp_c + 273.15)
    temp_factor = math.exp(1800.0 * (1.0 / t_k - 1.0 / 298.15))
    return max(0.15, visc_25 * temp_factor)


def compute_backpressure_mpa(
    flow_ml_min: float,
    column: ColumnSpec,
    temp_c: float,
    phi_b: float,
    organic: str = "ACN",
    extra_resistance: float = 0.0,
    purge_valve_open: bool = False,
    pre_column_leak_frac: float = 0.0,
    air_bubble_severity: float = 0.0,
    check_valve_fault: float = 0.0,
    t_sec: float = 0.0,
) -> HydraulicState:
    """Kozeny-Carman/Darcy ölçeklemesi ile sistem geri basıncını (MPa) hesaplar."""
    visc = mobile_phase_viscosity_mpa_s(temp_c, phi_b, organic)
    leak = max(0.0, min(0.95, pre_column_leak_frac))
    flow = max(0.0, flow_ml_min)

    if flow <= 0.0:
        return HydraulicState(
            pressure_mpa=0.0,
            column_flow_ml_min=0.0,
            viscosity_mpa_s=visc,
            purge_bypass=purge_valve_open,
            adjusted_flow_ml_min=0.0,
        )

    if purge_valve_open:
        # Drain/Purge vanası açıkken akış kolonu baypas eder ve doğrudan atığa gider.
        p_bypass = min(0.25, 0.015 * flow)
        return HydraulicState(
            pressure_mpa=round(p_bypass, 4),
            column_flow_ml_min=0.0,
            viscosity_mpa_s=visc,
            purge_bypass=True,
            warning="Purge vanası açık: akış kolonu baypas ediyor (atığa yönlendirildi).",
            adjusted_flow_ml_min=flow,
        )

    col_flow = flow * (1.0 - leak)
    # Kalibre Kozeny-Carman katsayısı: 150x4.6 mm, 5um, 1 mL/dk, su (0.89 mPa·s) -> ~8.08 MPa
    phi_kc = 32.0
    col_resistance = (phi_kc * visc * column.length_mm) / (
        (column.particle_um**2) * (column.id_mm**2)
    )
    sys_tubing_res = 0.35 * visc  # enjektör/borulama baz direnci
    total_res = col_resistance + sys_tubing_res + max(0.0, extra_resistance)
    base_pressure = total_res * col_flow

    # Pompa strok dalgalanması (hava kabarcığı / kirli çekvalf)
    ripple = 0.0
    if air_bubble_severity > 0.0 or check_valve_fault > 0.0:
        amp = min(0.45, 0.18 * air_bubble_severity + 0.22 * check_valve_fault)
        ripple = -amp * base_pressure * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.4 * t_sec))

    pressure = max(0.0, base_pressure + ripple)
    return HydraulicState(
        pressure_mpa=round(pressure, 4),
        column_flow_ml_min=round(col_flow, 5),
        viscosity_mpa_s=round(visc, 4),
        purge_bypass=False,
        adjusted_flow_ml_min=flow,
    )


def evaluate_pressure_protection(
    pressure_mpa: float,
    flow_ml_min: float,
    p_max_mpa: float,
    p_min_mpa: float,
    system_protect: bool = False,
    purging: bool = False,
    purge_valve_open: bool = False,
    profile: str = "uwu-S2",
) -> tuple[str, float, str | None]:
    """Shindei uwu-S2 / uwu-P2 basınç ve purge koruma kurallarını uygular.

    Dönen değer: `(status, target_flow_ml_min, message)`
      status in {"OK", "PROTECT_HALVED", "LOW_PRESSURE", "ERROR"}
    """
    if purging and not purge_valve_open and pressure_mpa > 2.0:
        return ("ERROR", 0.0, "ERROR OPEN DRAIN VALVE")

    effective_p_max = p_max_mpa
    if profile.upper() == "UWU-S2" and flow_ml_min > 5.0:
        effective_p_max = min(p_max_mpa, 22.0)

    if pressure_mpa > effective_p_max and flow_ml_min > 0.0:
        if system_protect:
            return (
                "PROTECT_HALVED",
                round(flow_ml_min / 2.0, 4),
                f"SYSTEM PROTECT: Basınç ({pressure_mpa:.1f} MPa > {effective_p_max:.1f} MPa) — akış yarıya düşürüldü.",
            )
        return (
            "ERROR",
            0.0,
            f"ERROR PRESSURE MAX ({pressure_mpa:.1f} > {effective_p_max:.1f} MPa)",
        )

    if p_min_mpa > 0.0 and flow_ml_min > 0.0 and not purge_valve_open and pressure_mpa < p_min_mpa:
        return (
            "LOW_PRESSURE",
            flow_ml_min,
            f"WARNING PRESSURE MIN ({pressure_mpa:.2f} < {p_min_mpa:.2f} MPa)",
        )

    return ("OK", flow_ml_min, None)
