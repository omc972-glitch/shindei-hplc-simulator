"""PDA 3D diyot-dizi spektrum analizi: Pik Saflığı (Peak Purity) ve anane45 MCR-ALS dekonvolüsyon."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class PeakPurityResult:
    """Seçilen pik penceresi için PDA spektral pik saflığı (cosine benzerlik + SVD rank)."""

    t_start_min: float
    t_end_min: float
    t_apex_min: float
    purity_index: float
    min_similarity: float
    impurity_flag: bool
    svd_ratio_s2_s1: float
    apex_wavelength_nm: float
    spectrum_apex: np.ndarray
    wavelength_nm: np.ndarray


@dataclass(frozen=True)
class DeconvolutionResult:
    """Co-eluting pik bölgesi için MCR-ALS / NNLS anane45 dekonvolüsyon sonucu."""

    time_min: np.ndarray
    wavelength_nm: np.ndarray
    elution_profiles: np.ndarray  # shape: (n_time, n_components)
    pure_spectra: np.ndarray  # shape: (n_components, n_wavelength)
    explained_variance: float
    component_areas: list[float]
    component_apex_times: list[float]
    component_lambda_max: list[float]
    backend: str


def compute_peak_purity(
    pda_time_min: np.ndarray,
    pda_wavelength_nm: np.ndarray,
    pda_matrix: np.ndarray,
    t_start_min: float,
    t_end_min: float,
    purity_threshold: float = 0.990,
) -> PeakPurityResult:
    """Belirtilen zaman penceresinde tepe spektrumu ile yamaç spektrumlarının kosinüs benzerliğini hesaplar."""
    t_arr = np.asarray(pda_time_min, dtype=float)
    wl_arr = np.asarray(pda_wavelength_nm, dtype=float)
    mat = np.asarray(pda_matrix, dtype=float)
    if mat.ndim != 2 or mat.shape[0] != len(t_arr) or mat.shape[1] != len(wl_arr):
        raise ValueError("PDA matrisi (n_time, n_wavelength) boyutlarında olmalıdır.")

    mask = (t_arr >= float(t_start_min)) & (t_arr <= float(t_end_min))
    if np.count_nonzero(mask) < 3:
        raise ValueError("Pik saflığı hesabı için pencere içinde en az 3 spektral nokta olmalıdır.")

    sub_t = t_arr[mask]
    sub = np.maximum(0.0, mat[mask, :])
    tic_row = np.sum(sub, axis=1)
    apex_local = int(np.argmax(tic_row))
    t_apex = float(sub_t[apex_local])
    apex_spec = sub[apex_local, :].copy()
    apex_norm = float(np.linalg.norm(apex_spec))
    apex_wl = float(wl_arr[int(np.argmax(apex_spec))]) if len(wl_arr) > 0 else 254.0

    # Yeterli sinyal yoğunluğu olan noktalar (> %10 tepe) üzerinde kosinüs benzerliği
    cutoff = 0.10 * float(tic_row[apex_local])
    sims: list[float] = []
    for row_idx, val in enumerate(tic_row):
        if val <= max(1e-9, cutoff):
            continue
        spec = sub[row_idx, :]
        nrm = float(np.linalg.norm(spec))
        if nrm > 1e-12 and apex_norm > 1e-12:
            cos_sim = float(np.clip(np.dot(spec, apex_spec) / (nrm * apex_norm), 0.0, 1.0))
            sims.append(cos_sim)

    min_sim = float(min(sims)) if sims else 1.0
    mean_sim = float(np.mean(sims)) if sims else 1.0

    # SVD 2. tekil değer / 1. tekil değer oranı: tek saf bileşende ~0, co-elution varsa belirgin
    centered = sub[tic_row > max(1e-9, cutoff), :]
    svd_ratio = 0.0
    if centered.shape[0] >= 2 and centered.shape[1] >= 2:
        _, svals, _ = np.linalg.svd(centered, full_matrices=False)
        if len(svals) >= 2 and svals[0] > 1e-12:
            svd_ratio = float(svals[1] / svals[0])

    # Safsızlık bayrağı: düşük spektral benzerlik veya yüksek 2. bileşen tekil değeri
    impurity_flag = (min_sim < purity_threshold) or (svd_ratio > 0.08)

    return PeakPurityResult(
        t_start_min=float(t_start_min),
        t_end_min=float(t_end_min),
        t_apex_min=t_apex,
        purity_index=mean_sim,
        min_similarity=min_sim,
        impurity_flag=impurity_flag,
        svd_ratio_s2_s1=svd_ratio,
        apex_wavelength_nm=apex_wl,
        spectrum_apex=apex_spec,
        wavelength_nm=wl_arr,
    )


def _solve_nnls_proj(A: np.ndarray, B: np.ndarray, n_iter: int = 80) -> np.ndarray:
    """Saf NumPy yansıtmalı (projected) NNLS çözücü: min_{X >= 0} ||A X - B||_F^2."""
    # A: (m, k), B: (m, n) -> X: (k, n) >= 0
    k = A.shape[1]
    AtA = A.T @ A
    AtB = A.T @ B
    lipschitz = float(np.linalg.norm(AtA, ord=2)) + 1e-12
    step = 1.0 / lipschitz
    X = np.maximum(0.0, np.linalg.lstsq(A, B, rcond=None)[0])
    for _ in range(n_iter):
        grad = AtA @ X - AtB
        X = np.maximum(0.0, X - step * grad)
    return X


def deconvolve_pda_region(
    pda_time_min: np.ndarray,
    pda_wavelength_nm: np.ndarray,
    pda_matrix: np.ndarray,
    t_start_min: float,
    t_end_min: float,
    n_components: int = 2,
    max_iter: int = 60,
) -> DeconvolutionResult:
    """Çakışan PDA bölgesini MCR-ALS (Shindei anane45 konsepti) ile saf bileşenlere ayırır.

    WSL `.venv-wsl` ortamında `pyMCR` kullanır; `pyMCR` kurulu olmayan ortamlarda
    saf NumPy SVD + yansıtmalı MCR-ALS çözücüsüne sorunsuz düşer.
    """
    t_arr = np.asarray(pda_time_min, dtype=float)
    wl_arr = np.asarray(pda_wavelength_nm, dtype=float)
    mat = np.asarray(pda_matrix, dtype=float)
    if n_components < 1 or n_components > 6:
        raise ValueError("Bileşen sayısı 1 ile 6 arasında olmalıdır.")

    mask = (t_arr >= float(t_start_min)) & (t_arr <= float(t_end_min))
    if np.count_nonzero(mask) < max(4, n_components + 1):
        raise ValueError("Dekonvolüsyon penceresi içinde yeterli veri noktası yok.")

    sub_t = t_arr[mask]
    D = np.maximum(0.0, mat[mask, :])
    n_t, n_w = D.shape
    k = min(int(n_components), n_t, n_w)

    # Başlangıç spektral tahminleri: en belirgin k zaman diliminden seç (SIMPLISMA-benzeri uç noktalar)
    row_norms = np.linalg.norm(D, axis=1)
    idx_candidates = np.linspace(
        max(0, int(0.15 * n_t)),
        min(n_t - 1, int(0.85 * n_t)),
        num=k,
        dtype=int,
    )
    ST_init = np.zeros((k, n_w), dtype=float)
    for c_idx, r_idx in enumerate(idx_candidates):
        spec = D[r_idx, :].copy()
        nrm = float(np.linalg.norm(spec))
        if nrm > 1e-12:
            spec /= nrm
        else:
            spec = np.ones(n_w, dtype=float) / np.sqrt(max(1, n_w))
        ST_init[c_idx, :] = np.maximum(0.0, spec)

    backend = "numpy-als"
    C_opt: np.ndarray | None = None
    ST_opt: np.ndarray | None = None

    try:
        from pymcr.mcr import McrAR  # type: ignore
        from pymcr.regressors import NNLS  # type: ignore
        from pymcr.constraints import ConstraintNonneg  # type: ignore

        mcr = McrAR(
            c_regr=NNLS(),
            st_regr=NNLS(),
            c_constraints=[ConstraintNonneg()],
            st_constraints=[ConstraintNonneg()],
            max_iter=max_iter,
        )
        mcr.fit(D, ST=ST_init, verbose=False)
        C_opt = np.maximum(0.0, np.asarray(mcr.C_opt_, dtype=float))
        ST_opt = np.maximum(0.0, np.asarray(mcr.ST_opt_, dtype=float))
        backend = "pyMCR-NNLS"
    except Exception:
        C_cur = np.maximum(0.0, _solve_nnls_proj(ST_init.T, D.T).T)
        ST_cur = ST_init.copy()
        for _ in range(max_iter):
            ST_cur = _solve_nnls_proj(C_cur, D)
            # Her spektrumu birim norma normalize et
            norms = np.linalg.norm(ST_cur, axis=1, keepdims=True)
            norms = np.where(norms > 1e-12, norms, 1.0)
            ST_cur = ST_cur / norms
            C_cur = _solve_nnls_proj(ST_cur.T, D.T).T
        C_opt = np.maximum(0.0, C_cur)
        ST_opt = np.maximum(0.0, ST_cur)

    # Bileşenleri alıkonma zamanı (ağırlık merkezi / tepe) sırasına diz
    apex_times = [float(sub_t[int(np.argmax(C_opt[:, j]))]) for j in range(k)]
    order = np.argsort(apex_times)
    C_opt = C_opt[:, order]
    ST_opt = ST_opt[order, :]

    recon = C_opt @ ST_opt
    ss_tot = float(np.sum((D - np.mean(D)) ** 2))
    ss_res = float(np.sum((D - recon) ** 2))
    r2 = max(0.0, 1.0 - ss_res / ss_tot) if ss_tot > 1e-12 else 1.0

    # Alanlar, tepe zamanları ve lambda_max
    dt_sec = np.gradient(sub_t) * 60.0
    comp_areas: list[float] = []
    comp_apex: list[float] = []
    comp_lmax: list[float] = []
    for j in range(k):
        prof = C_opt[:, j]
        # Toplam absorbans katkısı için spektrum toplamı ile ölçekle
        spec_sum = float(np.sum(ST_opt[j, :]))
        area = float(np.trapezoid(prof * max(1e-9, spec_sum), x=sub_t * 60.0)) if hasattr(np, "trapezoid") else float(np.sum(prof * max(1e-9, spec_sum) * dt_sec))
        comp_areas.append(area)
        comp_apex.append(float(sub_t[int(np.argmax(prof))]))
        comp_lmax.append(float(wl_arr[int(np.argmax(ST_opt[j, :]))]) if len(wl_arr) > 0 else 254.0)

    return DeconvolutionResult(
        time_min=sub_t,
        wavelength_nm=wl_arr,
        elution_profiles=C_opt,
        pure_spectra=ST_opt,
        explained_variance=r2,
        component_areas=comp_areas,
        component_apex_times=comp_apex,
        component_lambda_max=comp_lmax,
        backend=backend,
    )
