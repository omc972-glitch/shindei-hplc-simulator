"""Shindei anane, uwu-Classic ve Manuel Entegrasyon Motoru."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np

from ..core.models import IntegrationParams, ManualIntegrationEvent
from ..physics.chromatography import ElutionPeakInfo
from ._backends import estimate_baseline, find_local_peaks, savgol_smooth
from .sst import SSTMetrics, compute_sst_for_peak_bounds


@dataclass
class IntegratedPeak:
    """Sinyalden entegre edilmiş tek bir kromatografik pik."""

    peak_id: int
    t_start_min: float
    t_apex_min: float
    t_end_min: float
    y_base_start: float
    y_base_end: float
    area: float
    area_pct: float
    height: float
    height_pct: float
    split_type: str  # "base_to_base" | "vertical_division" | "tangential_skim" | "shoulder" | "negative" | "manual"
    is_shoulder: bool = False
    is_negative: bool = False
    is_manual: bool = False
    matched_analyte: str | None = None
    sst: SSTMetrics | None = None


@dataclass
class IntegrationResult:
    """Tam kromatogram entegrasyon çıktısı."""

    algorithm: str
    peaks: list[IntegratedPeak]
    baseline_trace: np.ndarray
    noise_trace: np.ndarray
    threshold_trace: np.ndarray
    audit_flags: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total_area: float = 0.0


def _rolling_mad_noise(
    time_min: np.ndarray, y: np.ndarray, params: IntegrationParams
) -> np.ndarray:
    """2. sonlu fark üzerinde MAD ile spike-korumalı yerel gürültü σ_noise(t) kestirir."""
    n = len(y)
    if n < 10:
        return np.full(n, params.manual_noise_level, dtype=float)

    if params.noise_estimation_mode == "off":
        return np.full(n, params.manual_noise_level, dtype=float)

    d2 = np.diff(y, n=2, prepend=y[0], append=y[-1])

    if params.noise_estimation_mode == "time_range":
        mask = (time_min >= params.noise_start_min) & (time_min <= params.noise_end_min)
        seg = d2[mask] if np.sum(mask) >= 6 else d2
        med = float(np.median(seg))
        mad = float(np.median(np.abs(seg - med))) * 1.4826
        sigma = max(1e-4, mad / math.sqrt(6.0))
        return np.full(n, sigma, dtype=float)

    # "auto": kayan pencereli MAD (geniş pencere ile pik tepelerinden etkilenmeden taban gürültüsünü yakalar)
    dt_sec = float(np.mean(np.diff(time_min))) * 60.0 if n > 1 else 0.5
    win = max(21, int(round(max(20.0, 2.0 * params.max_half_width_sec) / max(0.05, dt_sec))))
    if win % 2 == 0:
        win += 1
    win = min(win, n if n % 2 == 1 else max(5, n - 1))

    # Kaba pik baskılama: mutlak 2. farkların üst %20'sini kırp
    global_mad = float(np.median(np.abs(d2 - np.median(d2)))) * 1.4826
    clip_lim = max(1e-4, 4.5 * global_mad)
    d2_clipped = np.clip(d2, -clip_lim, clip_lim)

    step = max(1, win // 4)
    sample_idx = list(range(0, n, step))
    if sample_idx[-1] != n - 1:
        sample_idx.append(n - 1)
    half = win // 2
    vals: list[float] = []
    for idx in sample_idx:
        lo = max(0, idx - half)
        hi = min(n, idx + half + 1)
        seg = d2_clipped[lo:hi]
        med = float(np.median(seg))
        mad = float(np.median(np.abs(seg - med))) * 1.4826
        vals.append(max(1e-4, mad / math.sqrt(6.0)))

    return np.interp(np.arange(n, dtype=float), np.asarray(sample_idx, dtype=float), np.asarray(vals, dtype=float))


def _find_peak_bounds(
    y_smooth: np.ndarray,
    noise_trace: np.ndarray,
    apex_indices: list[int],
    max_half_pts: int,
    y_d2: np.ndarray | None = None,
) -> list[tuple[int, int, int]]:
    """Her tepe indeksi için (i_start, i_apex, i_end) sınırlarını ve komşu vadi bölünmesini bulur."""
    n = len(y_smooth)
    raw_bounds: list[tuple[int, int, int]] = []
    for apex in apex_indices:
        floor = 0.8 * float(noise_trace[apex])
        rise_tol = 3.5 * float(noise_trace[apex])
        # Sol yürüyüş
        i_l = apex
        limit_l = max(0, apex - max_half_pts)
        min_l_val = float(y_smooth[apex])
        while i_l > limit_l:
            val = float(y_smooth[i_l])
            if val <= floor:
                break
            if val < min_l_val:
                min_l_val = val
            elif val > min_l_val + rise_tol and val < 0.35 * float(y_smooth[apex]):
                break
            i_l -= 1

        # Sağ yürüyüş
        i_r = apex
        limit_r = min(n - 1, apex + max_half_pts)
        min_r_val = float(y_smooth[apex])
        while i_r < limit_r:
            val = float(y_smooth[i_r])
            if val <= floor:
                break
            if val < min_r_val:
                min_r_val = val
            elif val > min_r_val + rise_tol and val < 0.35 * float(y_smooth[apex]):
                break
            i_r += 1

        if i_r > i_l + 1:
            raw_bounds.append((i_l, apex, i_r))

    # Çakışan komşu pikleri gerçek vadi noktasından (minimum) böl
    resolved: list[list[int]] = [[b[0], b[1], b[2]] for b in raw_bounds]
    for idx in range(len(resolved) - 1):
        left = resolved[idx]
        right = resolved[idx + 1]
        if left[2] >= right[0]:
            lo = min(left[1] + 1, right[1])
            hi = max(left[1] + 1, right[1])
            if hi > lo:
                valley_rel = int(np.argmin(y_smooth[lo:hi]))
                valley_idx = lo + valley_rel
                if y_d2 is not None and float(y_smooth[valley_idx]) >= min(
                    float(y_smooth[left[1]]), float(y_smooth[right[1]])
                ):
                    # Monotonik omuz kanadında gerçek çukur yoksa 2. türev eğrilik eyerinden böl
                    valley_idx = lo + int(np.argmax(y_d2[lo:hi]))
            else:
                valley_idx = (left[1] + right[1]) // 2
            left[2] = valley_idx
            right[0] = valley_idx
    return [(b[0], b[1], b[2]) for b in resolved if b[2] > b[0] + 1]


def _finalize_peaks(
    time_min: np.ndarray,
    signal: np.ndarray,
    baseline: np.ndarray,
    noise_trace: np.ndarray,
    bounds_list: list[tuple[int, int, int, str, bool, bool, bool]],
    params: IntegrationParams,
    reference_peaks: list[ElutionPeakInfo] | None = None,
) -> tuple[list[IntegratedPeak], float]:
    """Alan/yükseklik hesabı, filtreleme, % dağılım, analit eşleme ve SST hesaplar."""
    filtered_raw: list[tuple[int, int, int, str, bool, bool, bool, float, float, float, float]] = []

    for i_s, i_a, i_e, split_type, is_sh, is_neg, is_man in bounds_list:
        t_s, t_a, t_e = float(time_min[i_s]), float(time_min[i_a]), float(time_min[i_e])
        if t_a < params.exclude_before_min:
            continue

        # Taban noktası seçimi: vertical_division dış tabanı veya base_to_base yerel akoru
        yb_s = float(baseline[i_s])
        yb_e = float(baseline[i_e])
        if split_type == "base_to_base" and not is_neg:
            yb_s = float(min(signal[i_s], baseline[i_s] + 0.5 * (signal[i_s] - baseline[i_s])))
            yb_e = float(min(signal[i_e], baseline[i_e] + 0.5 * (signal[i_e] - baseline[i_e])))
        elif split_type in ("tangential_skim", "shoulder"):
            yb_s = float(signal[i_s])
            yb_e = float(signal[i_e])

        t_seg = time_min[i_s : i_e + 1]
        y_seg = signal[i_s : i_e + 1]
        if split_type in ("tangential_skim", "shoulder", "base_to_base", "manual") and t_e > t_s:
            b_seg = yb_s + (yb_e - yb_s) * ((t_seg - t_s) / (t_e - t_s))
        else:
            b_seg = baseline[i_s : i_e + 1]
            yb_s = float(b_seg[0])
            yb_e = float(b_seg[-1])

        diff = (-1.0 if is_neg else 1.0) * (y_seg - b_seg)
        diff = np.maximum(0.0, diff)
        # Birim: signal_unit * saniye (Shindei alanı sn cinsinden entegre eder)
        area = float(np.trapezoid(diff, t_seg * 60.0))
        height = float(np.max(diff))
        if area < params.min_area or height < params.min_height or area <= 0.0:
            continue
        filtered_raw.append((i_s, i_a, i_e, split_type, is_sh, is_neg, is_man, yb_s, yb_e, area, height))

    if not filtered_raw:
        return [], 0.0

    sst_bounds = [(b[0], b[1], b[2], b[5]) for b in filtered_raw]
    sst_list = compute_sst_for_peak_bounds(time_min, signal, baseline, sst_bounds, noise_trace)

    total_area = sum(b[9] for b in filtered_raw)
    total_height = sum(b[10] for b in filtered_raw) or 1.0
    ref_eluted = [r for r in (reference_peaks or []) if r.eluted and math.isfinite(r.t_r_min)]

    peaks: list[IntegratedPeak] = []
    for idx, item in enumerate(filtered_raw):
        i_s, i_a, i_e, split_type, is_sh, is_neg, is_man, yb_s, yb_e, area, height = item
        t_apex = float(time_min[i_a])
        matched: str | None = None
        if ref_eluted and not is_neg:
            best_ref = min(ref_eluted, key=lambda r: abs(r.t_r_min - t_apex))
            if abs(best_ref.t_r_min - t_apex) <= max(0.35, 3.0 * best_ref.sigma_min):
                matched = best_ref.analyte

        peaks.append(
            IntegratedPeak(
                peak_id=idx + 1,
                t_start_min=round(float(time_min[i_s]), 4),
                t_apex_min=round(t_apex, 4),
                t_end_min=round(float(time_min[i_e]), 4),
                y_base_start=round(yb_s, 4),
                y_base_end=round(yb_e, 4),
                area=round(area, 3),
                area_pct=round((area / total_area) * 100.0, 2) if total_area > 0 else 0.0,
                height=round(height, 4),
                height_pct=round((height / total_height) * 100.0, 2),
                split_type=split_type,
                is_shoulder=is_sh,
                is_negative=is_neg,
                is_manual=is_man,
                matched_analyte=matched,
                sst=sst_list[idx],
            )
        )

    return peaks, round(total_area, 3)


class BaseIntegrator(ABC):
    """Tüm pik entegrasyon motorları için soyut arayüz."""

    @abstractmethod
    def integrate(
        self,
        time_min: np.ndarray,
        signal: np.ndarray,
        params: IntegrationParams,
        dead_time_min: float | None = None,
        reference_peaks: list[ElutionPeakInfo] | None = None,
    ) -> IntegrationResult:
        """Verilen zaman-sinyal serisini entegre eder."""


class UwuClassicIntegrator(BaseIntegrator):
    """Klasik Shindei uwu-Classic (global slope + sabit width + lineer drift) algoritması."""

    def integrate(
        self,
        time_min: np.ndarray,
        signal: np.ndarray,
        params: IntegrationParams,
        dead_time_min: float | None = None,
        reference_peaks: list[ElutionPeakInfo] | None = None,
    ) -> IntegrationResult:
        n = len(signal)
        if n < 6:
            return IntegrationResult("uwu_classic", [], signal.copy(), np.zeros(n), np.zeros(n))

        dt_min = float(np.mean(np.diff(time_min)))
        n_edge = max(3, min(12, n // 20))
        y0 = float(np.median(signal[:n_edge]))
        # Klasik uwu-Classic doğrusal taban çizgisi (eğrisel drift'i izleyemez)
        baseline = y0 + params.drift_per_min * (time_min - time_min[0])
        y_corr = signal - baseline
        y_smooth = savgol_smooth(y_corr, window=5, polyorder=2)
        dy_dt = np.gradient(y_smooth, dt_min)

        # Global sabit gürültü ve slope eşiği
        noise_est = float(np.median(np.abs(np.diff(signal)))) * 1.4826 / math.sqrt(2.0)
        noise_est = max(1e-4, noise_est)
        noise_trace = np.full(n, noise_est, dtype=float)
        thresh = max(3.5 * noise_est, params.slope_threshold * dt_min * 2.0)
        threshold_trace = baseline + thresh

        # Eğim tabanlı lokal maksimum taraması (genişlik koruması zayıf -> spike yakalayabilir)
        cand_indices: list[int] = []
        min_dist = max(2, int(round((params.width_sec * 0.4) / max(0.05, dt_min * 60.0))))
        for i in range(1, n - 1):
            if y_corr[i] >= y_corr[i - 1] and y_corr[i] > y_corr[i + 1]:
                local_slope = max(abs(dy_dt[i - 1]), abs(dy_dt[i]))
                if (local_slope >= params.slope_threshold or y_corr[i] >= thresh * 1.5) and y_corr[i] >= 3.0 * noise_est:
                    if not cand_indices or (i - cand_indices[-1]) >= min_dist:
                        cand_indices.append(i)
                    elif y_corr[i] > y_corr[cand_indices[-1]]:
                        cand_indices[-1] = i

        max_half_pts = max(10, int(round((params.width_sec * 12.0) / max(0.05, dt_min * 60.0))))
        bounds = _find_peak_bounds(y_smooth, noise_trace, cand_indices, max_half_pts)
        packed = []
        for idx, (i_s, i_a, i_e) in enumerate(bounds):
            fused_prev = idx > 0 and bounds[idx - 1][2] == i_s
            fused_next = idx < len(bounds) - 1 and bounds[idx + 1][0] == i_e
            stype = "vertical_division" if (fused_prev or fused_next) else "base_to_base"
            packed.append((i_s, i_a, i_e, stype, False, False, False))

        peaks, total_area = _finalize_peaks(
            time_min, signal, baseline, noise_trace, packed, params, reference_peaks
        )
        return IntegrationResult(
            algorithm="uwu_classic",
            peaks=peaks,
            baseline_trace=baseline,
            noise_trace=noise_trace,
            threshold_trace=threshold_trace,
            total_area=total_area,
        )


class AnaneIntegrator(BaseIntegrator):
    """Shindei labgotory anane 6 aşamalı pik entegrasyon algoritması."""

    def integrate(
        self,
        time_min: np.ndarray,
        signal: np.ndarray,
        params: IntegrationParams,
        dead_time_min: float | None = None,
        reference_peaks: list[ElutionPeakInfo] | None = None,
    ) -> IntegrationResult:
        n = len(signal)
        if n < 8:
            return IntegrationResult("anane", [], signal.copy(), np.zeros(n), np.zeros(n))

        dt_min = float(np.mean(np.diff(time_min)))
        dt_sec = max(0.01, dt_min * 60.0)

        # 1) Dinamik yerel gürültü kestirimi (spike-korumalı MAD)
        noise_trace = _rolling_mad_noise(time_min, signal, params)

        # 2) Adaptif eğrisel taban çizgisi
        baseline = estimate_baseline(
            time_min,
            signal,
            method=params.baseline_method,
            mask_negative=not params.detect_negative_peaks,
        )
        y_corr = signal - baseline

        # 3) Dinamik eşikli pik bulma (Min Half Width ile 1-nokta spike reddi)
        min_w_pts = max(2, int(round(params.min_half_width_sec / dt_sec)))
        max_half_pts = max(min_w_pts + 2, int(round((params.max_half_width_sec * 1.8) / dt_sec)))
        sg_win = max(5, min(21, int(round(0.7 * params.min_half_width_sec / dt_sec)) | 1))
        y_smooth = savgol_smooth(y_corr, window=sg_win, polyorder=3)

        thresh_vec = params.detection_threshold * noise_trace
        pos_peaks = find_local_peaks(
            y_smooth,
            height=thresh_vec,
            prominence=thresh_vec,
            distance=max(2, int(round(0.6 * min_w_pts))),
            min_width_pts=min_w_pts,
        )

        # Tek-örnekli (1-nokta) gürültü spike'larını ham sinyal genişliği ve komşu sürekliliği ile kesin ele
        filtered_pos: list[int] = []
        for idx in map(int, pos_peaks):
            if 0 < idx < n - 1 and min_w_pts >= 2:
                nbr_max = max(float(y_corr[idx - 1]), float(y_corr[idx + 1]))
                if float(y_corr[idx]) > 0.0 and nbr_max < 0.55 * float(y_corr[idx]):
                    continue
            lo_chk = max(0, idx - min_w_pts)
            hi_chk = min(n, idx + min_w_pts + 1)
            local_max_raw = float(np.max(y_corr[lo_chk:hi_chk]))
            support_pts = int(np.sum(y_corr[lo_chk:hi_chk] >= max(float(thresh_vec[idx]), 0.35 * local_max_raw)))
            if support_pts >= max(2, min_w_pts):
                filtered_pos.append(idx)

        # 4) 2. türev tabanlı omuz pik tespiti (yalnız aktif pik kanatlarında ve ayırıcı sırt varsa)
        pos_list = filtered_pos
        shoulder_set: set[int] = set()
        y_d2: np.ndarray | None = None
        if params.detect_shoulder_peaks and len(pos_list) > 0:
            d2_win = max(7, min(25, (min_w_pts * 2 + 1) | 1))
            y_d2 = savgol_smooth(y_smooth, window=d2_win, polyorder=3, deriv=2, delta=dt_min)
            w_local_min = max(dt_min * 2.0, params.min_half_width_sec / 60.0)
            base_bounds = _find_peak_bounds(y_smooth, noise_trace, pos_list, max_half_pts)
            for i_s, p_apex, i_e in base_bounds:
                parent_h = float(y_smooth[p_apex])
                parent_neg_d2 = max(1e-6, -float(y_d2[p_apex]))
                for idx in range(max(2, i_s + 2), min(n - 2, i_e - 1)):
                    if abs(idx - p_apex) < max(3, min_w_pts + 1):
                        continue
                    if y_smooth[idx] < max(float(thresh_vec[idx]), 0.04 * parent_h):
                        continue
                    if y_d2[idx] < y_d2[idx - 1] and y_d2[idx] <= y_d2[idx + 1] and y_d2[idx] < 0.0:
                        if (-float(y_d2[idx])) < 0.05 * parent_neg_d2:
                            continue
                        # Ana tepe ile aday omuz arasında 2. türev sırtı (büküm değişimi) olmalı
                        seg_lo, seg_hi = min(idx, p_apex), max(idx, p_apex)
                        ridge_d2 = float(np.max(y_d2[seg_lo : seg_hi + 1]))
                        if ridge_d2 <= 0.35 * float(y_d2[idx]):
                            continue
                        # Yalnız omuzun kendi negatif eğrilik çukurunu ölç (ana pik büküm sırtını şişirme)
                        eff_drop = min(ridge_d2, 0.0) - float(y_d2[idx])
                        curv_snr = (eff_drop * (w_local_min**2)) / max(
                            1e-5, float(noise_trace[idx])
                        )
                        if curv_snr >= params.shoulder_sensitivity and all(
                            abs(idx - p) >= max(2, min_w_pts) for p in pos_list
                        ):
                            pos_list.append(idx)
                            shoulder_set.add(idx)
            pos_list.sort()

        bounds = _find_peak_bounds(y_smooth, noise_trace, pos_list, max_half_pts, y_d2=y_d2)
        packed: list[tuple[int, int, int, str, bool, bool, bool]] = []

        for idx, (i_s, i_a, i_e) in enumerate(bounds):
            is_sh = i_a in shoulder_set
            fused_prev = idx > 0 and bounds[idx - 1][2] == i_s
            fused_next = idx < len(bounds) - 1 and bounds[idx + 1][0] == i_e
            if fused_prev or fused_next:
                if params.baseline_type == "vertical_division":
                    stype = "vertical_division"
                elif is_sh:
                    stype = "shoulder"
                elif params.baseline_type == "base_to_base":
                    h_curr = max(1e-6, float(y_smooth[i_a]))
                    v_h = float(y_smooth[i_s]) if fused_prev else float(y_smooth[i_e])
                    stype = "base_to_base" if (v_h / h_curr) <= params.valley_height_ratio else "vertical_division"
                else:
                    # standard_auto: küçük yan pikte tangential_skim, diğerinde vertical_division
                    h_curr = max(1e-6, float(y_smooth[i_a]))
                    neighbor_h = float(y_smooth[bounds[idx - 1][1]]) if fused_prev else float(y_smooth[bounds[idx + 1][1]])
                    if (h_curr / max(1e-6, neighbor_h)) <= params.tangential_skim_ratio:
                        stype = "tangential_skim"
                    else:
                        stype = "vertical_division"
            elif is_sh:
                stype = "shoulder"
            else:
                stype = "base_to_base"
            packed.append((i_s, i_a, i_e, stype, is_sh, False, False))

        # Negatif pikler (ör. RID t0 boşluk piki) istenirse yakala
        if params.detect_negative_peaks:
            neg_peaks = find_local_peaks(
                -y_smooth,
                height=thresh_vec,
                prominence=thresh_vec,
                distance=max(2, int(round(0.6 * min_w_pts))),
                min_width_pts=min_w_pts,
            )
            neg_bounds = _find_peak_bounds(-y_smooth, noise_trace, list(map(int, neg_peaks)), max_half_pts)
            for i_s, i_a, i_e in neg_bounds:
                packed.append((i_s, i_a, i_e, "negative", False, True, False))
            packed.sort(key=lambda b: b[1])

        peaks, total_area = _finalize_peaks(
            time_min, signal, baseline, noise_trace, packed, params, reference_peaks
        )
        return IntegrationResult(
            algorithm="anane",
            peaks=peaks,
            baseline_trace=baseline,
            noise_trace=noise_trace,
            threshold_trace=baseline + thresh_vec,
            total_area=total_area,
        )


class ManualIntegrator:
    """Temel entegrasyon sonucuna 21 CFR Part 11 izlenebilir manuel düzeltmeler uygular."""

    @staticmethod
    def apply(
        base: IntegrationResult,
        time_min: np.ndarray,
        signal: np.ndarray,
        params: IntegrationParams,
        events: list[ManualIntegrationEvent],
        reference_peaks: list[ElutionPeakInfo] | None = None,
    ) -> IntegrationResult:
        if not events:
            return base

        # Mevcut piklerden indeks sınırlarını geri kur
        bounds: list[tuple[int, int, int, str, bool, bool, bool]] = []
        for pk in base.peaks:
            i_s = int(np.argmin(np.abs(time_min - pk.t_start_min)))
            i_a = int(np.argmin(np.abs(time_min - pk.t_apex_min)))
            i_e = int(np.argmin(np.abs(time_min - pk.t_end_min)))
            if i_e > i_s + 1:
                bounds.append((i_s, i_a, i_e, pk.split_type, pk.is_shoulder, pk.is_negative, pk.is_manual))

        audit_flags = list(base.audit_flags)
        for ev in events:
            if ev.event_type == "integration_on_time":
                cutoff = ev.target_time_min
                bounds = [b for b in bounds if float(time_min[b[1]]) >= cutoff]
                audit_flags.append(
                    f"MANUAL_INTEGRATION [Integration On >= {cutoff:.2f} dk] ({ev.operator}): {ev.reason_code}"
                )
            elif ev.event_type == "delete_peak" and bounds:
                idx = min(range(len(bounds)), key=lambda i: abs(float(time_min[bounds[i][1]]) - ev.target_time_min))
                removed_t = float(time_min[bounds[idx][1]])
                bounds.pop(idx)
                audit_flags.append(
                    f"MANUAL_INTEGRATION [Reject Peak @ {removed_t:.2f} dk] ({ev.operator}): {ev.reason_code}"
                )
            elif ev.event_type == "set_bounds" and ev.t_start_min is not None and ev.t_end_min is not None:
                i_s = int(np.argmin(np.abs(time_min - ev.t_start_min)))
                i_e = int(np.argmin(np.abs(time_min - ev.t_end_min)))
                if i_e > i_s + 1:
                    seg = signal[i_s : i_e + 1] - base.baseline_trace[i_s : i_e + 1]
                    i_a = i_s + int(np.argmax(seg))
                    bounds = [b for b in bounds if not (b[0] <= ev.target_time_min <= b[2] or abs(float(time_min[b[1]]) - ev.target_time_min) < 0.25)]
                    bounds.append((i_s, i_a, i_e, "manual", False, False, True))
                    bounds.sort(key=lambda b: b[1])
                    audit_flags.append(
                        f"MANUAL_INTEGRATION [Set Bounds {ev.t_start_min:.2f}-{ev.t_end_min:.2f} dk] ({ev.operator}): {ev.reason_code}"
                    )
            elif ev.event_type == "split_at":
                i_split = int(np.argmin(np.abs(time_min - ev.target_time_min)))
                new_bounds: list[tuple[int, int, int, str, bool, bool, bool]] = []
                for b in bounds:
                    if b[0] + 2 < i_split < b[2] - 2:
                        y_rel = signal - base.baseline_trace
                        ia1 = b[0] + int(np.argmax(y_rel[b[0] : i_split + 1]))
                        ia2 = i_split + int(np.argmax(y_rel[i_split : b[2] + 1]))
                        new_bounds.append((b[0], ia1, i_split, "manual", False, b[5], True))
                        new_bounds.append((i_split, ia2, b[2], "manual", False, b[5], True))
                    else:
                        new_bounds.append(b)
                bounds = new_bounds
                audit_flags.append(
                    f"MANUAL_INTEGRATION [Split @ {ev.target_time_min:.2f} dk] ({ev.operator}): {ev.reason_code}"
                )

        peaks, total_area = _finalize_peaks(
            time_min, signal, base.baseline_trace, base.noise_trace, bounds, params, reference_peaks
        )
        return IntegrationResult(
            algorithm=f"{base.algorithm}+manual",
            peaks=peaks,
            baseline_trace=base.baseline_trace,
            noise_trace=base.noise_trace,
            threshold_trace=base.threshold_trace,
            audit_flags=audit_flags,
            warnings=list(base.warnings),
            total_area=total_area,
        )


class IntegrationEngine:
    """uwu-Classic, anane ve Manuel Entegrasyonu koordine eden ana arayüz."""

    _REGISTRY: dict[str, BaseIntegrator] = {
        "uwu_classic": UwuClassicIntegrator(),
        "anane": AnaneIntegrator(),
    }

    @classmethod
    def integrate(
        cls,
        time_min: np.ndarray,
        signal: np.ndarray,
        params: IntegrationParams,
        dead_time_min: float | None = None,
        manual_events: list[ManualIntegrationEvent] | None = None,
        reference_peaks: list[ElutionPeakInfo] | None = None,
    ) -> IntegrationResult:
        impl = cls._REGISTRY.get(params.algorithm)
        if impl is None:
            raise ValueError(f"Desteklenmeyen entegrasyon algoritması: {params.algorithm}")
        res = impl.integrate(
            time_min,
            signal,
            params,
            dead_time_min=dead_time_min,
            reference_peaks=reference_peaks,
        )
        if manual_events:
            res = ManualIntegrator.apply(
                res,
                time_min,
                signal,
                params,
                manual_events,
                reference_peaks=reference_peaks,
            )
        return res
