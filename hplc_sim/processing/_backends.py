"""Sinyal yumuşatma, taban çizgisi ve pik bulma için scipy/pybaselines + saf NumPy yedek katmanı."""

from __future__ import annotations

import math

import numpy as np

try:
    from scipy.signal import find_peaks as _scipy_find_peaks
    from scipy.signal import savgol_filter as _scipy_savgol

    _HAS_SCIPY = True
except ImportError:
    _HAS_SCIPY = False

try:
    from pybaselines import Baseline as _PyBaseline

    _HAS_PYBASELINES = True
except ImportError:
    _HAS_PYBASELINES = False


def savgol_smooth(
    y: np.ndarray, window: int, polyorder: int = 3, deriv: int = 0, delta: float = 1.0
) -> np.ndarray:
    """Savitzky-Golay yumuşatma veya türev (scipy varsa onu, yoksa saf NumPy Vandermonde kullanır)."""
    n = len(y)
    if n < 5:
        return y.copy() if deriv == 0 else np.zeros_like(y, dtype=float)

    w = min(int(window), n if n % 2 == 1 else n - 1)
    if w % 2 == 0:
        w -= 1
    p = min(polyorder, max(1, w - 2))
    w = max(w, p + 2 if (p + 2) % 2 == 1 else p + 3)
    if w > n:
        return y.copy() if deriv == 0 else np.zeros_like(y, dtype=float)

    if _HAS_SCIPY:
        return _scipy_savgol(y, window_length=w, polyorder=p, deriv=deriv, delta=delta)

    half = w // 2
    x = np.arange(-half, half + 1, dtype=float)
    a = np.vander(x, N=p + 1, increasing=True)
    pinv = np.linalg.pinv(a)
    coeffs = pinv[deriv] * (math.factorial(deriv) / (delta**deriv))
    padded = np.pad(y, half, mode="edge")
    return np.convolve(padded, coeffs[::-1], mode="valid")


def _suppress_sharp_negative_dips(y: np.ndarray) -> np.ndarray:
    """RID t0 boşluk piki gibi dar negatif çukurların taban çizgisini aşağı çekmesini önler."""
    n = len(y)
    if n < 20:
        return y
    win = max(9, min(n // 4, 41))
    if win % 2 == 0:
        win += 1
    half = win // 2
    padded = np.pad(y, half, mode="edge")
    out = y.copy()
    # Kayan pencere medyanı üzerinden yalnızca aşırı negatif çukurları baskıla
    local_med = np.empty(n, dtype=float)
    for i in range(n):
        local_med[i] = np.median(padded[i : i + win])
    mad = float(np.median(np.abs(y - local_med))) * 1.4826
    floor = local_med - max(3.5 * mad, 0.25)
    mask = y < floor
    out[mask] = local_med[mask]
    return out


def _numpy_whittaker_baseline(y: np.ndarray, lam: float = 1.5e5, asym_p: float = 0.002) -> np.ndarray:
    """Hızlı alt-örneklemeli asimetrik Whittaker taban çizgisi kestirici (saf NumPy)."""
    n = len(y)
    if n < 6:
        return np.full_like(y, float(np.min(y)))

    m = min(n, 220)
    idx_bins = np.array_split(np.arange(n), m)
    x_grid = np.array([float(np.mean(b)) for b in idx_bins], dtype=float)
    y_sub = np.array([float(np.percentile(y[b], 20)) for b in idx_bins], dtype=float)

    d2 = np.diff(np.eye(m), n=2, axis=0)
    penalty = lam * ((m / max(n, 1)) ** 3) * (d2.T @ d2)
    w = np.ones(m, dtype=float)
    z = y_sub.copy()
    for _ in range(12):
        mat = np.diag(w) + penalty
        z = np.linalg.solve(mat, w * y_sub)
        w = np.where(y_sub > z, asym_p, 1.0 - asym_p)

    return np.interp(np.arange(n, dtype=float), x_grid, z)


def estimate_baseline(
    time_min: np.ndarray,
    y: np.ndarray,
    method: str = "airpls",
    mask_negative: bool = True,
) -> np.ndarray:
    """Kromatogram için adaptif taban çizgisi b(t) kestirir."""
    n = len(y)
    if n < 4:
        return y.copy()

    if method == "linear":
        n_edge = max(3, min(10, n // 20))
        y0 = float(np.median(y[:n_edge]))
        y1 = float(np.median(y[-n_edge:]))
        return np.linspace(y0, y1, n, dtype=float)

    y_work = _suppress_sharp_negative_dips(y) if mask_negative else y.copy()

    if _HAS_PYBASELINES:
        try:
            fitter = _PyBaseline(x_data=time_min)
            if method == "snip":
                hw = max(8, min(n // 5, 45))
                b, _ = fitter.snip(y_work, max_half_window=hw, decreasing=True, smooth_half_window=3)
                return np.asarray(b, dtype=float)
            if method == "asls":
                b, _ = fitter.asls(y_work, lam=1e5, p=0.01)
                return np.asarray(b, dtype=float)
            # Varsayılan: airpls
            b, _ = fitter.airpls(y_work, lam=1e5)
            return np.asarray(b, dtype=float)
        except Exception:
            pass

    asym = 0.002 if method in ("airpls", "asls") else 0.015
    return _numpy_whittaker_baseline(y_work, lam=1.5e5, asym_p=asym)


def find_local_peaks(
    y: np.ndarray,
    height: np.ndarray | float,
    prominence: np.ndarray | float,
    distance: int,
    min_width_pts: int,
) -> np.ndarray:
    """Dinamik eşik, prominence ve genişlik filtreli pik tepe indekslerini döner."""
    n = len(y)
    if n < 5:
        return np.array([], dtype=int)

    dist = max(1, int(distance))
    min_w = max(1, int(min_width_pts))

    if _HAS_SCIPY:
        peaks, _ = _scipy_find_peaks(
            y,
            height=height,
            prominence=prominence,
            distance=dist,
            width=float(min_w),
        )
        return np.asarray(peaks, dtype=int)

    # Saf NumPy yedeği
    h_arr = np.broadcast_to(np.asarray(height, dtype=float), y.shape)
    p_arr = np.broadcast_to(np.asarray(prominence, dtype=float), y.shape)
    candidates: list[int] = []
    for i in range(1, n - 1):
        if y[i] >= y[i - 1] and y[i] > y[i + 1] and y[i] >= h_arr[i]:
            # Sol/sağ vadi yüksekliğine göre basit prominence ve yarı-yükseklik genişliği
            left_min = float(np.min(y[max(0, i - 60) : i + 1]))
            right_min = float(np.min(y[i : min(n, i + 61)]))
            prom = y[i] - max(left_min, right_min)
            if prom < p_arr[i]:
                continue
            half_h = y[i] - 0.5 * prom
            li = i
            while li > 0 and y[li] > half_h:
                li -= 1
            ri = i
            while ri < n - 1 and y[ri] > half_h:
                ri += 1
            if (ri - li) >= min_w:
                candidates.append(i)

    # Distance filtresi: en yüksekten başlayarak seç
    candidates.sort(key=lambda idx: y[idx], reverse=True)
    kept: list[int] = []
    for idx in candidates:
        if all(abs(idx - k) >= dist for k in kept):
            kept.append(idx)
    kept.sort()
    return np.asarray(kept, dtype=int)
