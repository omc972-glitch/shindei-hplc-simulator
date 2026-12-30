"""LSS izokratik/gradyan alıkonma, Van 't Hoff, Van Deemter ve EMG pik motoru."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..core.chemistry_db import Analyte
from ..core.models import ColumnSpec, GradientStep, MethodFile, PumpMethod
from .faults import FaultConfig
from .hydraulics import compute_backpressure_mpa, mobile_phase_viscosity_mpa_s

try:
    from scipy.special import erfc as _scipy_erfc

    def erfc_vec(x: np.ndarray) -> np.ndarray:
        return _scipy_erfc(x)
except ImportError:
    _math_erfc_vec = np.vectorize(math.erfc, otypes=[float])

    def erfc_vec(x: np.ndarray) -> np.ndarray:
        return _math_erfc_vec(x)


@dataclass(frozen=True)
class ElutionPeakInfo:
    """Tek bir analit pikine ait fiziksel elüsyon özeti."""

    analyte: str
    t_r_min: float
    k_eff: float
    plates_n: float
    sigma_min: float
    tau_min: float
    peak_conc_mg_l: float
    eluted: bool


@dataclass
class ElutionResult:
    """Kolon çıkışı simülasyon sonucu (tüm dedektörlere beslenecek taban veri)."""

    time_min: np.ndarray
    phi_b_trace: np.ndarray
    pressure_mpa_trace: np.ndarray
    viscosity_mpa_s_trace: np.ndarray
    analyte_traces: dict[str, np.ndarray]
    total_trace: np.ndarray
    peaks: list[ElutionPeakInfo]
    dead_time_min: float
    avg_pressure_mpa: float
    max_pressure_mpa: float


def column_dead_time_min(column: ColumnSpec, flow_ml_min: float) -> float:
    """Kolon ölü zamanı t0 (dk)."""
    if flow_ml_min <= 0.0:
        return float("inf")
    return column.column_volume_ml / flow_ml_min


def evaluate_gradient_phi_b(
    t_min: float | np.ndarray,
    pump: PumpMethod,
    time_program: list[GradientStep],
) -> np.ndarray:
    """Verilen zaman noktaları için B çözücü yüzdesini (%B) hesaplar."""
    t_arr = np.asarray(t_min, dtype=float)
    scalar_input = t_arr.ndim == 0
    if scalar_input:
        t_arr = t_arr.reshape(1)

    if pump.mode == "isocratic" or not time_program:
        out = np.full_like(t_arr, pump.b_conc, dtype=float)
        return out[0] if scalar_input else out

    b_steps = sorted(
        (s for s in time_program if s.module.lower().startswith("pump") and s.action.upper() == "B.CONC"),
        key=lambda s: s.time_min,
    )
    if not b_steps:
        out = np.full_like(t_arr, pump.b_conc, dtype=float)
        return out[0] if scalar_input else out

    curv_steps = sorted(
        (s for s in time_program if s.module.lower().startswith("pump") and s.action.upper() == "B.CURV"),
        key=lambda s: s.time_min,
    )

    knots_t = [0.0] + [s.time_min for s in b_steps]
    knots_y = [pump.b_conc] + [s.value for s in b_steps]
    out = np.empty_like(t_arr, dtype=float)

    for idx, t_val in enumerate(t_arr):
        if t_val <= knots_t[0]:
            out[idx] = knots_y[0]
        elif t_val >= knots_t[-1]:
            out[idx] = knots_y[-1]
        else:
            val = knots_y[-1]
            for seg in range(len(knots_t) - 1):
                t0, t1 = knots_t[seg], knots_t[seg + 1]
                if t0 <= t_val <= t1:
                    y0, y1 = knots_y[seg], knots_y[seg + 1]
                    if t1 <= t0:
                        val = y1
                    else:
                        u = (t_val - t0) / (t1 - t0)
                        curve = 0.0
                        for cs in curv_steps:
                            if abs(cs.time_min - (t0 + 0.01)) <= 0.02 and t0 > 0.0:
                                curve = cs.value
                                break
                        if abs(curve) > 1e-6:
                            k_exp = curve * 0.4
                            u_eff = (math.exp(k_exp * u) - 1.0) / (math.exp(k_exp) - 1.0)
                        else:
                            u_eff = u
                        val = y0 + (y1 - y0) * u_eff
                    break
            out[idx] = val

    return out[0] if scalar_input else out


def retention_factor_k(
    analyte: Analyte,
    phi_b: float | np.ndarray,
    temp_c: float,
    column: ColumnSpec,
    mobile_phase_ph: float = 7.0,
) -> float | np.ndarray:
    """LSS + Van 't Hoff + sabit faz seçiciliği (C18/C8/Phenyl/PFP/HILIC) + pH + yaşlanma."""
    frac_b = np.asarray(phi_b, dtype=float) / 100.0
    t_k = max(273.15, temp_c + 273.15)
    r_kj = 8.314462618e-3  # kJ / (mol K)
    van_t_hoff = (analyte.delta_h_kj_mol / r_kj) * (1.0 / t_k - 1.0 / 298.15)

    # pH iyonlaşma faktörü: iyonize form RP-HPLC'de daha az tutulur
    ion_factor = 1.0
    if analyte.pka is not None:
        if analyte.charge_type == "acid":
            alpha_ion = 1.0 / (1.0 + 10.0 ** (analyte.pka - mobile_phase_ph))
            ion_factor = 1.0 - 0.65 * alpha_ion
        elif analyte.charge_type == "base":
            alpha_ion = 1.0 / (1.0 + 10.0 ** (mobile_phase_ph - analyte.pka))
            ion_factor = 1.0 - 0.60 * alpha_ion

    # Hidrolitik kolon yaşlanması (pH<3 ve yüksek CV ile k' düşüşü)
    aging_drop = max(0.55, 1.0 - 0.00018 * max(0.0, column.age_column_volumes))
    health_factor = max(0.45, column.health)

    phase = (getattr(column, "stationary_phase", "C18") or "C18").strip().upper()
    if phase in ("HILIC", "NH2"):
        # HILIC/NH2: sulu faz (%H2O = 1 - frac_b) arttıkça hidrofilik analitler daha hızlı elüe olur
        frac_water = 1.0 - frac_b
        log_kw_hilic = max(0.3, 2.35 - 0.75 * analyte.log_kw)
        ln_k = math.log(10.0) * (log_kw_hilic - 3.2 * frac_water) + van_t_hoff
        k_val = np.exp(np.clip(ln_k, -8.0, 12.0)) * aging_drop * health_factor
        return k_val

    log_kw_eff = analyte.log_kw
    s_eff = analyte.s_param
    if phase == "C8":
        log_kw_eff = analyte.log_kw * 0.74
        s_eff = analyte.s_param * 0.86
    elif "PHENYL" in phase:
        pi_bonus = 0.28 if analyte.uv_lambda_max_nm >= 245.0 else 0.05
        log_kw_eff = analyte.log_kw * 0.78 + pi_bonus
        s_eff = analyte.s_param * 0.88
    elif phase in ("PFP", "PFPP"):
        polar_bonus = 0.25 if analyte.charge_type == "base" else 0.10
        log_kw_eff = analyte.log_kw * 0.80 + polar_bonus
        s_eff = analyte.s_param * 0.90
    elif phase == "C18-AQ":
        aq_bonus = 0.30 if analyte.log_kw < 1.3 else 0.0
        log_kw_eff = analyte.log_kw * 0.93 + aq_bonus
        s_eff = analyte.s_param * 0.96

    ln_k = math.log(10.0) * (log_kw_eff - s_eff * frac_b) + van_t_hoff
    k_val = np.exp(np.clip(ln_k, -8.0, 12.0)) * ion_factor * aging_drop * health_factor
    return k_val


def predict_retention_time_min(
    analyte: Analyte,
    method: MethodFile,
    column_flow_ml_min: float,
    dwell_volume_ml: float | None = None,
    mobile_phase_ph: float = 7.0,
) -> tuple[float, float]:
    """İzokratik veya gradyan modda alıkonma süresini (t_R, k_eff) döner."""
    if column_flow_ml_min <= 0.0:
        return (float("inf"), float("inf"))

    t0 = column_dead_time_min(method.column, column_flow_ml_min)
    temp_c = method.oven.temp_c if method.oven.enabled else 25.0

    if method.pump.mode == "isocratic" or not method.time_program:
        k_val = float(retention_factor_k(analyte, method.pump.b_conc, temp_c, method.column, mobile_phase_ph))
        return (t0 * (1.0 + k_val), k_val)

    # Sayısal gradyan integrali: int_0^(tR - t0) dt / (t0 * k(phi_B(t - tD_eff))) = 1
    dv = dwell_volume_ml if dwell_volume_ml is not None else (method.autosampler.on_time_delay_ul / 1000.0)
    t_dwell = dv / column_flow_ml_min
    t_max = max(method.stop_time_min * 2.0, 60.0)
    dt = 0.01
    grid = np.arange(0.0, t_max + dt, dt)
    eff_t = np.maximum(0.0, grid - t_dwell)
    phi_grid = evaluate_gradient_phi_b(eff_t, method.pump, method.time_program)
    k_grid = retention_factor_k(analyte, phi_grid, temp_c, method.column, mobile_phase_ph)
    integrand = 1.0 / (t0 * np.maximum(1e-4, k_grid))
    cum = np.cumsum(integrand) * dt

    hit = np.searchsorted(cum, 1.0)
    if hit >= len(grid):
        t_r = float("inf")
        k_eff = float(k_grid[-1])
    else:
        t_elute = float(grid[hit])
        t_r = t0 + t_elute
        k_eff = max(0.0, (t_r - t0) / t0)
    return (t_r, k_eff)


def van_deemter_plates(
    column: ColumnSpec, flow_ml_min: float, temp_c: float = 40.0
) -> tuple[float, float, float]:
    """Van Deemter (H = A + B/u + C*u) ile teorik plaka sayısı N, HETP (µm) ve u (mm/s) döner."""
    if flow_ml_min <= 0.0:
        return (0.0, float("inf"), 0.0)
    area_mm2 = math.pi * ((column.id_mm / 2.0) ** 2) * column.porosity
    u_mm_s = (flow_ml_min * 1000.0 / 60.0) / max(1e-6, area_mm2)

    dp = column.particle_um
    t_factor = 298.15 / max(273.15, temp_c + 273.15)
    a_term = 1.1 * dp
    b_term = (1.6 * dp) * (1.0 / t_factor)
    c_term = (0.045 * (dp**2) / 5.0) * t_factor
    if getattr(column, "particle_type", "FPP").upper() == "SPP":
        # Core-Shell (superficially porous): dar eddy difüzyonu, azalmış eksenel difüzyon ve kısa kütle transfer yolu -> daha yüksek N
        a_term *= 0.70
        b_term *= 0.80
        c_term *= 0.72

    h_um = a_term + b_term / max(0.05, u_mm_s) + c_term * u_mm_s
    n_ideal = (column.length_mm * 1000.0) / max(0.5, h_um)
    n_eff = n_ideal * max(0.15, column.health)
    return (n_eff, h_um, u_mm_s)


def peak_width_and_asymmetry(
    analyte: Analyte,
    t_r_min: float,
    plates_n: float,
    column: ColumnSpec,
    inj_volume_ul: float,
    mobile_phase_ph: float = 7.0,
    extra_column_vol_ul: float = 5.0,
    response_sec: float = 1.0,
    flow_ml_min: float = 1.0,
) -> tuple[float, float]:
    """Pik standart sapması σ (dk) ve EMG asimetri zaman sabiti τ (dk) hesaplar."""
    if not math.isfinite(t_r_min) or plates_n <= 1.0 or flow_ml_min <= 0.0:
        return (0.05, 0.0)

    sigma_col = t_r_min / math.sqrt(plates_n)
    sigma_inj = (inj_volume_ul / 1000.0) / (flow_ml_min * math.sqrt(12.0))
    sigma_ext = (extra_column_vol_ul / 1000.0) / (flow_ml_min * 2.0)
    sigma_det = (response_sec / 60.0) * 0.42
    sigma_tot = math.sqrt(sigma_col**2 + sigma_inj**2 + sigma_ext**2 + sigma_det**2)

    # Kuyruklanma faktörü τ: Type A silanol + bazik analit + kötü pH + kolon boşluğu
    tau = 0.05 * sigma_tot
    if column.silica_type.upper() == "A" and analyte.charge_type == "base":
        tau += 0.95 * sigma_tot
    if analyte.pka is not None and abs(mobile_phase_ph - analyte.pka) < 2.0:
        tau += 0.45 * sigma_tot
    if mobile_phase_ph < getattr(column, "ph_min", 2.0) or mobile_phase_ph > getattr(column, "ph_max", 8.0):
        tau += 0.35 * sigma_tot
    if column.health < 0.85:
        tau += (1.0 - column.health) * 1.4 * sigma_tot
    # Aşırı yükleme hafif fronting (veya genişleme) eğilimi
    if inj_volume_ul > 50.0 and tau < 0.25 * sigma_tot:
        tau -= 0.35 * sigma_tot

    return (sigma_tot, tau)


def emg_profile(
    t_min: np.ndarray, t_r: float, sigma: float, tau: float, area: float
) -> np.ndarray:
    """Sayısal olarak kararlı Exponentially Modified Gaussian (EMG) pik profili üretir."""
    if area <= 0.0 or sigma <= 0.0 or not math.isfinite(t_r):
        return np.zeros_like(t_min, dtype=float)

    if abs(tau) < 1e-3 * sigma:
        u = (t_min - t_r) / sigma
        return (area / (sigma * math.sqrt(2.0 * math.pi))) * np.exp(-0.5 * u * u)

    sign = 1.0 if tau > 0.0 else -1.0
    tau_abs = abs(tau)
    dt_signed = sign * (t_min - t_r)
    u = dt_signed / sigma
    z = (sigma / tau_abs - u) / math.sqrt(2.0)

    out = np.zeros_like(t_min, dtype=float)
    mask_std = z <= 20.0
    if np.any(mask_std):
        z_s = z[mask_std]
        u_s = u[mask_std]
        exponent = z_s * z_s - 0.5 * u_s * u_s
        out[mask_std] = (area / (2.0 * tau_abs)) * np.exp(exponent) * erfc_vec(z_s)

    mask_asym = ~mask_std
    if np.any(mask_asym):
        z_a = z[mask_asym]
        u_a = u[mask_asym]
        asym_series = (1.0 - 0.5 / (z_a * z_a) + 0.75 / (z_a**4)) / (math.sqrt(math.pi) * z_a)
        out[mask_asym] = (area / (2.0 * tau_abs)) * np.exp(-0.5 * u_a * u_a) * asym_series

    return np.maximum(0.0, out)


def simulate_elution_profiles(
    method: MethodFile,
    analytes: list[Analyte],
    inj_volume_ul: float = 10.0,
    organic: str = "ACN",
    mobile_phase_ph: float = 7.0,
    purge_valve_open: bool = False,
    extra_resistance: float = 0.0,
    pre_column_leak_frac: float = 0.0,
    air_bubble_severity: float = 0.0,
    check_valve_fault: float = 0.0,
    extra_column_vol_ul: float = 5.0,
    faults: FaultConfig | None = None,
) -> ElutionResult:
    """Yöntem, kolon ve hidrolik koşullar için tam zaman serisi elüsyon profili üretir."""
    f = faults or FaultConfig()
    eff_purge_open = purge_valve_open or f.purge_valve_open
    eff_clog = max(0.0, f.frit_or_column_clog)
    eff_extra_res = extra_resistance + 45.0 * eff_clog
    eff_pre_leak = max(pre_column_leak_frac, f.pre_column_leak_frac)
    eff_post_leak = max(0.0, min(0.9, f.post_injector_leak_frac))
    eff_air = max(air_bubble_severity, f.pump_air_bubble)
    eff_check = max(check_valve_fault, f.check_valve_fouled)

    hz = min(100.0, max(1.0, method.detectors[0].sampling_hz if method.detectors else 2.0))
    stop_t = min(240.0, max(0.1, float(method.stop_time_min)))
    n_points = min(60000, max(100, int(round(stop_t * 60.0 * hz)) + 1))
    time_min = np.linspace(0.0, stop_t, n_points)

    temp_c = method.oven.temp_c if method.oven.enabled else 25.0
    phi_b_trace = evaluate_gradient_phi_b(time_min, method.pump, method.time_program)

    pressures = np.empty(n_points, dtype=float)
    viscosities = np.empty(n_points, dtype=float)
    col_flows = np.empty(n_points, dtype=float)

    for idx in range(n_points):
        hs = compute_backpressure_mpa(
            flow_ml_min=method.pump.flow_ml_min,
            column=method.column,
            temp_c=temp_c,
            phi_b=float(phi_b_trace[idx]),
            organic=organic,
            extra_resistance=eff_extra_res,
            purge_valve_open=eff_purge_open,
            pre_column_leak_frac=eff_pre_leak,
            air_bubble_severity=eff_air,
            check_valve_fault=eff_check,
            t_sec=float(time_min[idx] * 60.0),
        )
        pressures[idx] = hs.pressure_mpa
        viscosities[idx] = hs.viscosity_mpa_s
        col_flows[idx] = hs.column_flow_ml_min

    eff_col_flow = float(np.mean(col_flows)) if n_points > 0 else 0.0
    t0 = column_dead_time_min(method.column, eff_col_flow)
    plates_n, _, _ = van_deemter_plates(method.column, eff_col_flow, temp_c)
    if f.column_void_or_wrong_pH > 0.0:
        plates_n *= max(0.35, 1.0 - 0.55 * f.column_void_or_wrong_pH)
    resp_sec = method.detectors[0].response_sec if method.detectors else 1.0

    analyte_traces: dict[str, np.ndarray] = {}
    total_trace = np.zeros(n_points, dtype=float)
    peaks: list[ElutionPeakInfo] = []

    for an in analytes:
        if eff_col_flow <= 0.0:
            trace = np.zeros(n_points, dtype=float)
            peaks.append(
                ElutionPeakInfo(
                    analyte=an.name,
                    t_r_min=float("inf"),
                    k_eff=float("inf"),
                    plates_n=0.0,
                    sigma_min=0.0,
                    tau_min=0.0,
                    peak_conc_mg_l=0.0,
                    eluted=False,
                )
            )
            analyte_traces[an.name] = trace
            continue

        t_r, k_eff = predict_retention_time_min(
            an, method, eff_col_flow, mobile_phase_ph=mobile_phase_ph
        )
        if f.insufficient_equilibration > 0.0 and math.isfinite(t_r):
            # Yetersiz dengeleme erken piklerde alıkonma kaymasına yol açar
            drift_frac = 0.12 * f.insufficient_equilibration * math.exp(-t_r / 8.0)
            t_r = max(t0 * 1.01, t_r * (1.0 - drift_frac))
            k_eff = max(0.01, (t_r - t0) / t0)

        sigma, tau = peak_width_and_asymmetry(
            an,
            t_r,
            plates_n,
            method.column,
            inj_volume_ul,
            mobile_phase_ph=mobile_phase_ph,
            extra_column_vol_ul=extra_column_vol_ul,
            response_sec=resp_sec,
            flow_ml_min=eff_col_flow,
        )
        if f.column_void_or_wrong_pH > 0.0:
            tau += 1.2 * f.column_void_or_wrong_pH * sigma

        # Kütle korunumu: alan ~ (C_inj * V_inj_mL) / F_col
        conc_safe = float(an.conc_mg_l) if (math.isfinite(an.conc_mg_l) and an.conc_mg_l >= 0.0) else 0.0
        if f.needle_blocked or not math.isfinite(inj_volume_ul) or inj_volume_ul < 0.0:
            mass_area = 0.0
        else:
            mass_area = ((conc_safe * (inj_volume_ul / 1000.0)) / eff_col_flow) * (1.0 - eff_post_leak)

        if eff_clog >= 0.25 and mass_area > 0.0 and math.isfinite(t_r):
            # Kısmi frit tıkanması -> Split Peak (iki ayrı yerel maksimum)
            trace = emg_profile(time_min, t_r - 0.9 * sigma, sigma, tau, mass_area * 0.62) + emg_profile(
                time_min, t_r + 1.7 * sigma, sigma * 1.05, tau, mass_area * 0.38
            )
        else:
            trace = emg_profile(time_min, t_r, sigma, tau, mass_area)

        eluted = math.isfinite(t_r) and t_r <= method.stop_time_min + 2.0 * sigma
        analyte_traces[an.name] = trace
        total_trace += trace
        peaks.append(
            ElutionPeakInfo(
                analyte=an.name,
                t_r_min=round(t_r, 4) if math.isfinite(t_r) else float("inf"),
                k_eff=round(k_eff, 4) if math.isfinite(k_eff) else float("inf"),
                plates_n=round(plates_n, 1),
                sigma_min=round(sigma, 4),
                tau_min=round(tau, 4),
                peak_conc_mg_l=round(float(np.max(trace)), 4),
                eluted=eluted,
            )
        )

    if f.late_eluting_carryover and eff_col_flow > 0.0:
        ghost_tr = round(0.62 * method.stop_time_min, 4)
        ghost_sigma = max(0.12, 0.018 * method.stop_time_min)
        ghost_area = (9.0 * (inj_volume_ul / 1000.0)) / eff_col_flow
        ghost_trace = emg_profile(time_min, ghost_tr, ghost_sigma, ghost_sigma * 0.3, ghost_area)
        analyte_traces["Ghost (Late-Eluting)"] = ghost_trace
        total_trace += ghost_trace
        peaks.append(
            ElutionPeakInfo(
                analyte="Ghost (Late-Eluting)",
                t_r_min=ghost_tr,
                k_eff=round(max(0.1, (ghost_tr - t0) / t0), 4),
                plates_n=round(plates_n * 0.6, 1),
                sigma_min=round(ghost_sigma, 4),
                tau_min=round(ghost_sigma * 0.3, 4),
                peak_conc_mg_l=round(float(np.max(ghost_trace)), 4),
                eluted=True,
            )
        )

    return ElutionResult(
        time_min=time_min,
        phi_b_trace=phi_b_trace,
        pressure_mpa_trace=pressures,
        viscosity_mpa_s_trace=viscosities,
        analyte_traces=analyte_traces,
        total_trace=total_trace,
        peaks=peaks,
        dead_time_min=round(t0, 4) if math.isfinite(t0) else float("inf"),
        avg_pressure_mpa=round(float(np.mean(pressures)), 3),
        max_pressure_mpa=round(float(np.max(pressures)), 3),
    )
