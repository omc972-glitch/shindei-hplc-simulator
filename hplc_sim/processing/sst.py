"""Ph. Eur. 11.0 (Genel Bölüm 2.2.46) Sistem Uygunluk Testi (SST) hesaplamaları."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SSTMetrics:
    """Ph. Eur. 11.0 (2.2.46) uyumlu kromatografik pik uygunluk metrikleri."""

    w_half_min: float
    w_05_min: float
    plates_n: float
    resolution_rs: float | None
    symmetry_as: float
    signal_to_noise: float
    peak_to_valley: float | None
    as_pass: bool  # Ph. Eur. 11.0 varsayılan kabul: 0.8 <= As <= 1.8
    rs_pass: bool | None  # >= 1.5
    sn_pass: bool  # >= 10.0


def _interp_crossing(t: np.ndarray, y: np.ndarray, i0: int, i1: int, target: float) -> float:
    y0, y1 = float(y[i0]), float(y[i1])
    if abs(y1 - y0) < 1e-12:
        return float(t[i0])
    frac = max(0.0, min(1.0, (target - y0) / (y1 - y0)))
    return float(t[i0] + frac * (t[i1] - t[i0]))


def _measure_width_at_frac(
    time_min: np.ndarray,
    y_rel: np.ndarray,
    i_start: int,
    i_apex: int,
    i_end: int,
    frac: float,
) -> tuple[float, float, float]:
    """Tepe yüksekliğinin `frac` seviyesindeki (t_left, t_right, width) değerlerini döner."""
    peak_h = float(y_rel[i_apex])
    target = peak_h * frac
    dt_min = float(np.mean(np.diff(time_min))) if len(time_min) > 1 else 0.01

    t_left = float(time_min[i_start])
    for i in range(i_apex, i_start, -1):
        if y_rel[i - 1] <= target <= y_rel[i]:
            t_left = _interp_crossing(time_min, y_rel, i - 1, i, target)
            break

    t_right = float(time_min[i_end])
    for i in range(i_apex, i_end):
        if y_rel[i] >= target >= y_rel[i + 1]:
            t_right = _interp_crossing(time_min, y_rel, i, i + 1, target)
            break

    width = max(dt_min, t_right - t_left)
    return t_left, t_right, width


def compute_sst_for_peak_bounds(
    time_min: np.ndarray,
    signal: np.ndarray,
    baseline: np.ndarray,
    bounds: list[tuple[int, int, int, bool]],
    noise_trace: np.ndarray,
) -> list[SSTMetrics]:
    """Her `(i_start, i_apex, i_end, is_negative)` pik için Ph. Eur. 11.0 2.2.46 SST hesaplar."""
    results: list[SSTMetrics] = []
    prev_t_r: float | None = None
    prev_w_half: float | None = None

    for idx, (i_start, i_apex, i_end, is_neg) in enumerate(bounds):
        sign = -1.0 if is_neg else 1.0
        y_corr = sign * (signal - baseline)
        # Sınır noktaları arası yerel taban düzeltmesi
        t_s, t_e = float(time_min[i_start]), float(time_min[i_end])
        b_s, b_e = float(y_corr[i_start]), float(y_corr[i_end])
        y_rel = y_corr.copy()
        if t_e > t_s:
            local_chord = b_s + (b_e - b_s) * ((time_min - t_s) / (t_e - t_s))
            y_rel = y_corr - local_chord
        H = max(1e-9, float(y_rel[i_apex]))
        t_r = float(time_min[i_apex])

        _, _, w_half = _measure_width_at_frac(time_min, y_rel, i_start, i_apex, i_end, 0.50)
        t_l05, _, w_05 = _measure_width_at_frac(time_min, y_rel, i_start, i_apex, i_end, 0.05)

        f_dist = max(w_05 * 0.1, t_r - t_l05)
        plates_n = 5.54 * ((t_r / max(1e-6, w_half)) ** 2)
        sym_as = w_05 / (2.0 * f_dist)

        rs: float | None = None
        rs_pass: bool | None = None
        if prev_t_r is not None and prev_w_half is not None:
            rs = 1.18 * (t_r - prev_t_r) / max(1e-6, w_half + prev_w_half)
            rs_pass = rs >= 1.5

        sigma_n = float(noise_trace[i_apex]) if len(noise_trace) > i_apex else 0.02
        h_p2p = max(1e-6, 6.0 * sigma_n)
        sn = (2.0 * H) / h_p2p

        p_to_v: float | None = None
        if idx > 0 and bounds[idx - 1][2] == i_start:
            # Fused / split pik çifti: ortak vadi yüksekliği baseline üzerindeyse p/v hesapla
            valley_h = float(y_corr[i_start])
            if valley_h > 2.0 * sigma_n:
                p_to_v = round(float(y_corr[i_apex]) / max(1e-6, valley_h), 2)

        results.append(
            SSTMetrics(
                w_half_min=round(w_half, 4),
                w_05_min=round(w_05, 4),
                plates_n=round(plates_n, 1),
                resolution_rs=round(rs, 3) if rs is not None else None,
                symmetry_as=round(sym_as, 3),
                signal_to_noise=round(sn, 1),
                peak_to_valley=p_to_v,
                as_pass=(0.8 <= sym_as <= 1.8),
                rs_pass=rs_pass,
                sn_pass=(sn >= 10.0),
            )
        )
        prev_t_r = t_r
        prev_w_half = w_half

    return results
