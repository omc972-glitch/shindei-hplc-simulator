"""AQbD 2B (%B × °C) Çözünürlük Haritası ve Optimum Metot Üretici."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

import numpy as np

from hplc_sim.core.chemistry_db import Analyte
from hplc_sim.core.models import ColumnSpec, GradientStep, MethodFile
from hplc_sim.physics.chromatography import (
    column_dead_time_min,
    peak_width_and_asymmetry,
    retention_factor_k,
    van_deemter_plates,
)


@dataclass(frozen=True)
class ResolutionMapResult:
    """%B ve fırın sıcaklığı (T) eksenlerinde kritik çift minimum R_s haritası."""

    b_grid: np.ndarray
    temp_grid: np.ndarray
    min_rs_matrix: np.ndarray  # (n_temp, n_b)
    max_rt_matrix: np.ndarray  # (n_temp, n_b)
    sweet_spot_mask: np.ndarray  # (n_temp, n_b)
    best_b_pct: float
    best_temp_c: float
    best_min_rs: float
    best_max_rt_min: float
    best_pair_names: tuple[str, str]


def compute_resolution_map(
    analytes: list[Analyte],
    column: ColumnSpec,
    flow_ml_min: float = 1.0,
    inj_vol_ul: float = 10.0,
    mobile_phase_ph: float = 7.0,
    b_min: float = 10.0,
    b_max: float = 80.0,
    b_steps: int = 15,
    t_min: float = 25.0,
    t_max: float = 65.0,
    t_steps: int = 9,
    target_rs: float = 1.5,
    max_run_min: float = 20.0,
) -> ResolutionMapResult:
    """Seçilen karışım ve kolon için %B × °C uzayında Ph. Eur. kritik çift çözünürlük haritası hesaplar."""
    if len(analytes) < 2:
        raise ValueError("Çözünürlük haritası için en az 2 analit gerekir.")
    if flow_ml_min <= 0.0:
        raise ValueError("Akış hızı 0'dan büyük olmalıdır.")

    b_grid = np.linspace(float(b_min), float(b_max), max(3, int(b_steps)))
    temp_grid = np.linspace(float(t_min), float(t_max), max(3, int(t_steps)))
    n_t = len(temp_grid)
    n_b = len(b_grid)

    min_rs_mat = np.zeros((n_t, n_b), dtype=float)
    max_rt_mat = np.zeros((n_t, n_b), dtype=float)
    pair_names_mat: list[list[tuple[str, str]]] = [[("", "") for _ in range(n_b)] for _ in range(n_t)]

    t0 = column_dead_time_min(column, flow_ml_min)

    for ti, temp_c in enumerate(temp_grid):
        plates_n, _, _ = van_deemter_plates(column, flow_ml_min, temp_c=float(temp_c))
        for bi, phi_b in enumerate(b_grid):
            peaks_data: list[tuple[float, float, str]] = []
            for an in analytes:
                k_val = float(
                    retention_factor_k(
                        an,
                        float(phi_b),
                        float(temp_c),
                        column,
                        mobile_phase_ph=float(mobile_phase_ph),
                    )
                )
                tr = t0 * (1.0 + max(0.05, k_val))
                sigma, tau = peak_width_and_asymmetry(
                    an,
                    tr,
                    plates_n,
                    column,
                    inj_vol_ul,
                    mobile_phase_ph=float(mobile_phase_ph),
                    flow_ml_min=float(flow_ml_min),
                )
                w4 = max(1e-4, 4.0 * math.sqrt(sigma * sigma + tau * tau))
                peaks_data.append((tr, w4, an.name))

            peaks_data.sort(key=lambda item: item[0])
            crit_rs = float("inf")
            crit_pair = (peaks_data[0][2], peaks_data[1][2])
            for idx in range(len(peaks_data) - 1):
                tr1, w1, n1 = peaks_data[idx]
                tr2, w2, n2 = peaks_data[idx + 1]
                rs = 2.0 * abs(tr2 - tr1) / max(1e-6, w1 + w2)
                if rs < crit_rs:
                    crit_rs = rs
                    crit_pair = (n1, n2)

            min_rs_mat[ti, bi] = crit_rs if math.isfinite(crit_rs) else 0.0
            max_rt_mat[ti, bi] = peaks_data[-1][0]
            pair_names_mat[ti][bi] = crit_pair

    sweet_spot = (min_rs_mat >= float(target_rs)) & (max_rt_mat <= float(max_run_min))
    if np.any(sweet_spot):
        # MODR içinde R_s yüksek ve koşu süresi kısa olanı ödüllendir
        score_mat = np.where(sweet_spot, min_rs_mat - 0.03 * max_rt_mat, -1e9)
        best_flat = int(np.argmax(score_mat))
    else:
        best_flat = int(np.argmax(min_rs_mat))

    best_ti, best_bi = divmod(best_flat, n_b)
    return ResolutionMapResult(
        b_grid=b_grid,
        temp_grid=temp_grid,
        min_rs_matrix=min_rs_mat,
        max_rt_matrix=max_rt_mat,
        sweet_spot_mask=sweet_spot,
        best_b_pct=round(float(b_grid[best_bi]), 2),
        best_temp_c=round(float(temp_grid[best_ti]), 2),
        best_min_rs=round(float(min_rs_mat[best_ti, best_bi]), 3),
        best_max_rt_min=round(float(max_rt_mat[best_ti, best_bi]), 3),
        best_pair_names=pair_names_mat[best_ti][best_bi],
    )


def build_optimum_gradient_method(
    base_method: MethodFile,
    res_map: ResolutionMapResult,
) -> MethodFile:
    """AQbD haritasının optimum (%B, °C) noktasından uygulanabilir gradyan MethodFile üretir."""
    m = copy.deepcopy(base_method)
    m.name = f"{base_method.name} (AQbD Opt)"
    m.oven.enabled = True
    m.oven.temp_c = float(res_map.best_temp_c)

    b_opt = float(res_map.best_b_pct)
    b_start = max(5.0, round(b_opt - 10.0, 1))
    b_end = min(95.0, round(b_opt + 15.0, 1))
    t_stop = round(max(6.0, min(45.0, res_map.best_max_rt_min + 2.5)), 1)
    t_grad = round(max(2.0, t_stop * 0.72), 1)

    m.pump.mode = "low_pressure_gradient"
    m.pump.b_conc = b_start
    m.stop_time_min = t_stop
    m.time_program = [
        GradientStep(t_grad, "Pump", "B.Conc", b_end),
        GradientStep(round(min(t_stop, t_grad + 1.0), 1), "Pump", "B.Conc", b_end),
        GradientStep(round(min(t_stop + 0.1, t_grad + 1.2), 1), "Pump", "B.Conc", b_start),
    ]
    return m
