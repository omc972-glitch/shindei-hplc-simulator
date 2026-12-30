"""Çok seviyeli kalibrasyon eğrisi, kantitatif Assay hesabı ve tekrarlanabilirlik (%RSD)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .integrator import IntegrationResult


@dataclass(frozen=True)
class CalibrationPoint:
    """Kalibrasyon eğrisindeki tek bir standart nokta."""

    level_num: int
    conc_mg_l: float
    area: float
    data_file: str


@dataclass(frozen=True)
class CalibrationCurve:
    """Tek bir analit için doğrusal veya ikinci derece kalibrasyon modeli (y = quad*x² + slope*x + intercept)."""

    analyte: str
    slope: float
    intercept: float
    r_squared: float
    points: list[CalibrationPoint]
    force_zero: bool = False
    lod_mg_l: float = 0.0
    loq_mg_l: float = 0.0
    quad_coeff: float = 0.0
    weighting: str = "none"
    istd_analyte: str | None = None
    order: int = 1

    def predict_conc(
        self,
        area: float,
        dilution_factor: float = 1.0,
        istd_area: float | None = None,
    ) -> float:
        y_val = float(area)
        if self.istd_analyte:
            if istd_area is None or float(istd_area) <= 1e-12:
                return 0.0
            y_val = y_val / float(istd_area)

        if self.order == 2 and abs(self.quad_coeff) > 1e-12:
            # Solve quad_coeff * x^2 + slope * x + (intercept - y_val) = 0
            a = float(self.quad_coeff)
            b = float(self.slope)
            c = float(self.intercept) - y_val
            disc = b * b - 4.0 * a * c
            if disc < 0.0:
                inj_c = max(0.0, -b / (2.0 * a))
            else:
                sq = math.sqrt(disc)
                roots = [(-b + sq) / (2.0 * a), (-b - sq) / (2.0 * a)]
                pos_roots = [r for r in roots if r >= 0.0]
                inj_c = min(pos_roots) if pos_roots else max(0.0, max(roots))
        else:
            if abs(self.slope) < 1e-12:
                return 0.0
            inj_c = max(0.0, (y_val - self.intercept) / self.slope)
        return inj_c * max(1e-6, dilution_factor)


@dataclass(frozen=True)
class QuantifiedPeak:
    """Kalibrasyon eğrisiyle miktarı hesaplanmış pik."""

    analyte: str
    t_r_min: float
    area: float
    injected_conc_mg_l: float
    dilution_factor: float
    final_conc_mg_l: float
    nominal_conc_mg_l: float | None
    assay_pct: float | None


@dataclass(frozen=True)
class ReplicateStats:
    """Tekrarlı enjeksiyonlar için Ph. Eur. 2.2.46 tekrarlanabilirlik (%RSD) özeti."""

    analyte: str
    n_runs: int
    mean_rt_min: float
    rsd_rt_pct: float
    mean_area: float
    rsd_area_pct: float
    rsd_pass: bool


def _solve_weighted_poly(
    x: np.ndarray,
    y: np.ndarray,
    weights: np.ndarray,
    order: int,
    force_zero: bool,
) -> tuple[float, float, float]:
    """Ağırlıklı (none, 1/x, 1/x²) doğrusal veya kuadratik kalibrasyon katsayıları (quad, slope, intercept) döner."""
    cols: list[np.ndarray] = []
    if order == 2:
        cols.append(x * x)
    cols.append(x)
    if not force_zero:
        cols.append(np.ones_like(x))
    A = np.column_stack(cols)
    sw = np.sqrt(np.maximum(weights, 1e-12))
    Aw = A * sw[:, None]
    yw = y * sw
    beta, *_ = np.linalg.lstsq(Aw, yw, rcond=None)
    idx = 0
    quad = 0.0
    if order == 2:
        quad = float(beta[idx])
        idx += 1
    slope = float(beta[idx])
    idx += 1
    intercept = 0.0 if force_zero else float(beta[idx])
    return quad, slope, intercept


def fit_calibration_curves(
    standard_records: list[tuple[str, int, dict[str, float], IntegrationResult]],
    force_zero: bool = False,
    weighting: str = "none",
    order: int = 1,
    istd_analyte: str | None = None,
) -> dict[str, CalibrationCurve]:
    """Standart enjeksiyon listesinden analit bazlı (WLS / ISTD / kuadratik destekli) kalibrasyon eğrileri üretir.

    `standard_records`: `[(data_file, level_num, {analyte_name: conc_mg_l}, IntegrationResult), ...]`
    `weighting`: `"none"`, `"1/x"`, `"1/x^2"`
    `order`: `1` (doğrusal) veya `2` (kuadratik)
    `istd_analyte`: İç standart adı verilirse y = Area / Area_ISTD oranı kullanılır.
    """
    w_mode = weighting if weighting in ("none", "1/x", "1/x^2") else "none"
    poly_order = 2 if int(order) == 2 else 1

    grouped: dict[str, list[CalibrationPoint]] = {}
    for data_file, level_num, conc_map, res in standard_records:
        best_per_analyte: dict[str, float] = {}
        for pk in res.peaks:
            if pk.matched_analyte:
                if pk.area > best_per_analyte.get(pk.matched_analyte, -1.0):
                    best_per_analyte[pk.matched_analyte] = pk.area

        istd_area = best_per_analyte.get(istd_analyte) if istd_analyte else None
        for analyte, best_area in best_per_analyte.items():
            if analyte not in conc_map:
                continue
            if istd_analyte and analyte == istd_analyte:
                continue
            y_val = best_area
            if istd_analyte:
                if istd_area is None or istd_area <= 1e-12:
                    continue
                y_val = best_area / istd_area
            c_val = float(conc_map[analyte])
            grouped.setdefault(analyte, []).append(
                CalibrationPoint(level_num=level_num, conc_mg_l=c_val, area=y_val, data_file=data_file)
            )

    curves: dict[str, CalibrationCurve] = {}
    for analyte, pts in grouped.items():
        pts_sorted = sorted(pts, key=lambda p: (p.conc_mg_l, p.level_num))
        x = np.array([p.conc_mg_l for p in pts_sorted], dtype=float)
        y = np.array([p.area for p in pts_sorted], dtype=float)
        if len(x) == 0 or float(np.sum(x * x)) <= 1e-12:
            continue

        x_safe = np.maximum(np.abs(x), 1e-6)
        if w_mode == "1/x":
            weights = 1.0 / x_safe
        elif w_mode == "1/x^2":
            weights = 1.0 / (x_safe * x_safe)
        else:
            weights = np.ones_like(x)

        eff_order = 2 if (poly_order == 2 and len(np.unique(x)) >= (3 if not force_zero else 2)) else 1
        eff_force_zero = force_zero or (len(np.unique(x)) < 2)
        quad, slope, intercept = _solve_weighted_poly(x, y, weights, eff_order, eff_force_zero)

        y_pred = quad * (x * x) + slope * x + intercept
        ss_res = float(np.sum(weights * (y - y_pred) ** 2))
        y_wmean = float(np.average(y, weights=weights))
        ss_tot = float(np.sum(weights * (y - y_wmean) ** 2))
        r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-12 else 1.0
        lod = 0.0
        loq = 0.0
        if len(x) >= 3 and abs(slope) > 1e-9:
            ss_res_unw = float(np.sum((y - y_pred) ** 2))
            se_y = math.sqrt(ss_res_unw / max(1, len(x) - (2 if eff_order == 1 else 3)))
            lod = round(3.3 * se_y / abs(slope), 4)
            loq = round(10.0 * se_y / abs(slope), 4)
        curves[analyte] = CalibrationCurve(
            analyte=analyte,
            slope=round(slope, 6),
            intercept=round(intercept, 4),
            r_squared=round(max(0.0, min(1.0, r2)), 6),
            points=pts_sorted,
            force_zero=eff_force_zero,
            lod_mg_l=lod,
            loq_mg_l=loq,
            quad_coeff=round(quad, 6),
            weighting=w_mode,
            istd_analyte=istd_analyte,
            order=eff_order,
        )
    return curves


def quantify_run(
    integration: IntegrationResult,
    curves: dict[str, CalibrationCurve],
    dilution_factor: float = 1.0,
    nominal_concs: dict[str, float] | None = None,
    istd_analyte: str | None = None,
) -> list[QuantifiedPeak]:
    """Entegrasyon sonucundaki eşleşmiş pikleri kalibrasyon eğrisiyle miktarlar (ISTD destekli)."""
    out: list[QuantifiedPeak] = []
    nom = nominal_concs or {}

    istd_area: float | None = None
    inferred_istd = istd_analyte
    if inferred_istd is None:
        for c in curves.values():
            if c.istd_analyte:
                inferred_istd = c.istd_analyte
                break
    if inferred_istd:
        for pk in integration.peaks:
            if pk.matched_analyte == inferred_istd and (istd_area is None or pk.area > istd_area):
                istd_area = pk.area

    for pk in integration.peaks:
        if not pk.matched_analyte or pk.matched_analyte not in curves:
            continue
        curve = curves[pk.matched_analyte]
        inj_c = curve.predict_conc(pk.area, dilution_factor=1.0, istd_area=istd_area)
        final_c = inj_c * max(1e-6, dilution_factor)
        nom_c = nom.get(pk.matched_analyte)
        assay = round((final_c / nom_c) * 100.0, 2) if (nom_c is not None and nom_c > 0.0) else None
        out.append(
            QuantifiedPeak(
                analyte=pk.matched_analyte,
                t_r_min=pk.t_apex_min,
                area=pk.area,
                injected_conc_mg_l=round(inj_c, 4),
                dilution_factor=round(dilution_factor, 3),
                final_conc_mg_l=round(final_c, 4),
                nominal_conc_mg_l=round(nom_c, 4) if nom_c is not None else None,
                assay_pct=assay,
            )
        )
    return out


def compute_spike_recovery(
    measured_spiked_mg_l: float,
    measured_unspiked_mg_l: float,
    spike_added_mg_l: float,
) -> dict[str, float | bool]:
    """Standart ekleme (Spike Recovery) yüzdesini ve Ph. Eur./ICH kabul durumunu (90–110%) hesaplar."""
    if spike_added_mg_l <= 0.0:
        raise ValueError("Eklenen spike konsantrasyonu 0'dan büyük olmalıdır.")
    rec_pct = ((float(measured_spiked_mg_l) - float(measured_unspiked_mg_l)) / float(spike_added_mg_l)) * 100.0
    return {
        "recovered_mg_l": round(float(measured_spiked_mg_l) - float(measured_unspiked_mg_l), 4),
        "spike_added_mg_l": float(spike_added_mg_l),
        "recovery_pct": round(rec_pct, 2),
        "pass_90_110": 90.0 <= rec_pct <= 110.0,
    }


def compute_repeatability_rsd(
    integrations: list[IntegrationResult], rsd_limit_pct: float = 2.0
) -> list[ReplicateStats]:
    """Tekrarlı enjeksiyonlar arasında RT ve Alan %RSD istatistiklerini hesaplar."""
    if len(integrations) < 2:
        return []
    rt_map: dict[str, list[float]] = {}
    area_map: dict[str, list[float]] = {}

    for res in integrations:
        seen_in_run: set[str] = set()
        for pk in res.peaks:
            if pk.matched_analyte and pk.matched_analyte not in seen_in_run:
                seen_in_run.add(pk.matched_analyte)
                rt_map.setdefault(pk.matched_analyte, []).append(pk.t_apex_min)
                area_map.setdefault(pk.matched_analyte, []).append(pk.area)

    stats: list[ReplicateStats] = []
    for analyte, rts in rt_map.items():
        areas = area_map[analyte]
        if len(rts) < 2:
            continue
        rt_arr = np.asarray(rts, dtype=float)
        ar_arr = np.asarray(areas, dtype=float)
        mean_rt = float(np.mean(rt_arr))
        mean_ar = float(np.mean(ar_arr))
        rsd_rt = (float(np.std(rt_arr, ddof=1)) / mean_rt) * 100.0 if mean_rt > 0 else 0.0
        rsd_ar = (float(np.std(ar_arr, ddof=1)) / mean_ar) * 100.0 if mean_ar > 0 else 0.0
        stats.append(
            ReplicateStats(
                analyte=analyte,
                n_runs=len(rts),
                mean_rt_min=round(mean_rt, 4),
                rsd_rt_pct=round(rsd_rt, 3),
                mean_area=round(mean_ar, 2),
                rsd_area_pct=round(rsd_ar, 3),
                rsd_pass=(rsd_ar <= rsd_limit_pct),
            )
        )
    return stats
