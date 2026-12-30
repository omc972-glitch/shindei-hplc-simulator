"""6 dedektörlü (uwu-UV, uwu-PDA PDA, uwu-FL, uwu-RI, uwu-MS1, uwu-MS3) sinyal ve spektrum motoru."""

from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..core.chemistry_db import Analyte
from ..core.models import DetectorMethod, MethodFile
from .chromatography import ElutionResult
from .faults import FaultConfig

try:
    from molmass import Formula as _MolmassFormula

    _HAS_MOLMASS = True
except ImportError:
    _HAS_MOLMASS = False

_FORMULA_TOKEN_RE = re.compile(r"([A-Z][a-z]?)(\d*)")
_SAFE_FORMULA_RE = re.compile(r"^[A-Za-z0-9()\s]+$")


@dataclass
class DetectorOutput:
    """Bir dedektörden çıkan kromatogram kanalları ve opsiyonel 2B spektrum matrisi."""

    detector_type: str
    channel_labels: list[str]
    y_unit: str
    time_min: np.ndarray
    signals: dict[str, np.ndarray]
    spectrum_axis: np.ndarray | None = None  # nm (PDA) veya m/z (MS)
    spectrum_matrix: np.ndarray | None = None  # shape: (n_time, n_axis)
    spectrum_axis_unit: str = ""
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


def compute_isotope_cluster(
    formula: str, monoisotopic_mass: float, charge: int = 1
) -> list[tuple[float, float]]:
    """Kimyasal formülden (m/z, göreli kesir) izotop kümesi üretir (formül bombası korumalı)."""
    mz_shift = 1.007276 if charge >= 0 else -1.007276
    counts: dict[str, int] = {}
    for elem, num in _FORMULA_TOKEN_RE.findall(formula or ""):
        counts[elem] = counts.get(elem, 0) + min(1000, int(num) if num else 1)
    total_atoms = sum(counts.values())

    safe_for_molmass = (
        _HAS_MOLMASS
        and bool(formula)
        and len(formula) <= 64
        and formula.count("(") <= 3
        and bool(_SAFE_FORMULA_RE.match(formula))
        and total_atoms <= 500
    )
    if safe_for_molmass:
        try:
            sp = _MolmassFormula(formula).spectrum()
            cluster = [
                (round(entry.mz + mz_shift, 4), float(entry.fraction))
                for entry in sp.values()
                if entry.fraction >= 0.002
            ]
            if cluster:
                total = sum(frac for _, frac in cluster)
                return sorted(((mz, frac / total) for mz, frac in cluster), key=lambda x: x[0])
        except Exception:
            pass

    # Saf Python/NumPy binomiyal yedek izotop kestirimi (C13 & Cl37)
    n_c = min(300, max(0, counts.get("C", 8)))
    n_cl = min(20, max(0, counts.get("Cl", 0)))
    m0_mz = monoisotopic_mass + mz_shift
    p_c13 = 0.0107
    # C izotopları (M, M+1, M+2)
    w0 = (1.0 - p_c13) ** n_c
    w1 = n_c * p_c13 * ((1.0 - p_c13) ** max(0, n_c - 1))
    w2 = (n_c * max(0, n_c - 1) / 2.0) * (p_c13**2) * ((1.0 - p_c13) ** max(0, n_c - 2))
    raw = [(m0_mz, w0), (m0_mz + 1.00335, w1), (m0_mz + 2.0067, w2)]
    if n_cl > 0:
        raw.append((m0_mz + 1.9970, w0 * 0.32 * n_cl))
    tot = sum(w for _, w in raw) or 1.0
    return [(round(mz, 4), w / tot) for mz, w in raw if w / tot >= 0.002]


def _rc_filter(time_min: np.ndarray, signal: np.ndarray, response_sec: float) -> np.ndarray:
    """1. derece ayrık RC alçak geçiren dedektör filtresi."""
    if len(time_min) < 2 or response_sec <= 0.0:
        return signal.copy()
    dt_sec = float(np.mean(np.diff(time_min))) * 60.0
    tau = max(1e-6, response_sec * 0.45)
    alpha = dt_sec / (tau + dt_sec)
    out = np.empty_like(signal, dtype=float)
    out[0] = signal[0]
    for i in range(1, len(signal)):
        out[i] = out[i - 1] + alpha * (signal[i] - out[i - 1])
    return out


def _condition_signal(
    time_min: np.ndarray,
    raw_signal: np.ndarray,
    response_sec: float,
    polarity: int,
    baseline_drift: np.ndarray | float,
    noise_std: float,
    spike_prob: float,
    spike_amp: float,
    seed: int,
) -> np.ndarray:
    filtered = _rc_filter(time_min, raw_signal, response_sec)
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, max(0.0, noise_std), size=len(time_min))
    spikes = np.zeros(len(time_min), dtype=float)
    if spike_prob > 0.0:
        hits = rng.random(len(time_min)) < spike_prob
        spikes[hits] = rng.uniform(0.4, 1.0, size=int(np.sum(hits))) * spike_amp
    return (filtered * polarity) + baseline_drift + noise + spikes


def _uv_molar_factor(analyte: Analyte, wl_nm: np.ndarray | float) -> np.ndarray | float:
    return analyte.epsilon_max * np.exp(
        -0.5 * ((wl_nm - analyte.uv_lambda_max_nm) / max(5.0, analyte.uv_sigma_nm)) ** 2
    )


def _analyte_map(analytes: list[Analyte]) -> dict[str, Analyte]:
    return {a.name: a for a in analytes}


def _ghost_uv_factor(wl_nm: np.ndarray | float) -> np.ndarray | float:
    return 1.2 * np.exp(-0.5 * ((wl_nm - 245.0) / 22.0) ** 2)


def extract_spectrum_at_time(
    output: DetectorOutput, t_min: float
) -> tuple[np.ndarray, np.ndarray] | None:
    """2B spektrum matrisinden (PDA veya MS SCAN) verilen zamana en yakın spektrumu döner."""
    if output.spectrum_matrix is None or output.spectrum_axis is None or len(output.time_min) == 0:
        return None
    idx = int(np.argmin(np.abs(output.time_min - t_min)))
    return output.spectrum_axis, output.spectrum_matrix[idx]


class BaseDetector(ABC):
    """Tüm sanal Shindei dedektörleri için soyut temel sınıf."""

    @abstractmethod
    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        """Elüsyon profilinden dedektöre özgü sinyal/spektrum üretir."""


class UwuUVDetector(BaseDetector):
    """Shindei uwu-UV Tek/Çift Kanallı UV-Vis Dedektörü (mAU)."""

    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        t = elution.time_min
        warnings: list[str] = []
        lamp_off = det.lamp.upper() == "OFF"
        if lamp_off:
            warnings.append("uwu-UV D2 lambası kapalı: sinyal üretilmiyor.")

        gain = 0.0 if lamp_off else (1.0 - 0.45 * faults.immiscible_or_aged_lamp) * 18.0
        noise_std = 0.02 + 0.14 * faults.immiscible_or_aged_lamp + 0.08 * faults.pump_air_bubble
        spike_prob = 0.008 * faults.immiscible_or_aged_lamp + 0.005 * faults.pump_air_bubble
        amap = _analyte_map(analytes)

        def build_channel(wl_nm: float, ch_seed: int) -> np.ndarray:
            raw = np.zeros_like(t, dtype=float)
            for name, trace in elution.analyte_traces.items():
                if name in amap:
                    raw += trace * float(_uv_molar_factor(amap[name], wl_nm)) * gain
                else:
                    raw += trace * float(_ghost_uv_factor(wl_nm)) * gain

            # Gradyan UV arka plan sürüklenmesi (düşük dalga boyunda belirgin)
            phi_delta = elution.phi_b_trace - elution.phi_b_trace[0]
            uv_slope = math.exp(-(wl_nm - 200.0) / 45.0)
            grad_drift = 0.35 * phi_delta * uv_slope
            eq_drift = 4.5 * faults.insufficient_equilibration * np.exp(-t / 4.0)
            return _condition_signal(
                t, raw, det.response_sec, det.polarity, grad_drift + eq_drift, noise_std, spike_prob, 2.5, ch_seed
            )

        ch1_label = f"Ch1 ({det.wavelength_ch1_nm:.0f} nm)"
        signals = {ch1_label: build_channel(det.wavelength_ch1_nm, seed)}
        labels = [ch1_label]
        if det.wavelength_ch2_nm is not None:
            ch2_label = f"Ch2 ({det.wavelength_ch2_nm:.0f} nm)"
            signals[ch2_label] = build_channel(det.wavelength_ch2_nm, seed + 1)
            labels.append(ch2_label)

        return DetectorOutput(
            detector_type=det.detector_type,
            channel_labels=labels,
            y_unit="mAU",
            time_min=t,
            signals=signals,
            warnings=warnings,
            metadata={"lamp": det.lamp, "cell_temp_c": det.cell_temp_c},
        )


class UwuPDADetector(BaseDetector):
    """Shindei uwu-PDA 3D Fotodiyot Dizi (PDA) Dedektörü (mAU, t × λ)."""

    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        t = elution.time_min
        warnings: list[str] = []
        lamp_off = det.lamp.upper() == "OFF"
        if lamp_off:
            warnings.append("uwu-PDA lambası kapalı.")

        max_axis_pts = max(40, 8_000_000 // max(1, len(t)))
        wl_step = max(2.0, (det.pda_end_nm - det.pda_start_nm) / max_axis_pts)
        wl_axis = np.arange(det.pda_start_nm, det.pda_end_nm + 0.1, wl_step)
        gain = 0.0 if lamp_off else (1.0 - 0.45 * faults.immiscible_or_aged_lamp) * 18.0
        amap = _analyte_map(analytes)

        matrix = np.zeros((len(t), len(wl_axis)), dtype=np.float32)
        for name, trace in elution.analyte_traces.items():
            if name in amap:
                spec = _uv_molar_factor(amap[name], wl_axis) * gain
            else:
                spec = _ghost_uv_factor(wl_axis) * gain
            matrix += np.outer(trace, spec).astype(np.float32)

        rng = np.random.default_rng(seed)
        noise_std = 0.025 + 0.12 * faults.immiscible_or_aged_lamp + 0.06 * faults.pump_air_bubble
        matrix = (matrix * det.polarity) + rng.normal(0.0, noise_std, size=matrix.shape).astype(np.float32)

        # Seçili Ch1 + MaxPlot kanalları
        wl_idx = int(np.argmin(np.abs(wl_axis - det.wavelength_ch1_nm)))
        ch1_sig = _rc_filter(t, matrix[:, wl_idx].astype(float), det.response_sec)
        max_plot = np.max(matrix, axis=1).astype(float)
        eq_drift = 4.0 * faults.insufficient_equilibration * np.exp(-t / 4.0)

        ch1_label = f"PDA Ch1 ({wl_axis[wl_idx]:.0f} nm)"
        signals = {
            ch1_label: ch1_sig + eq_drift,
            "PDA MaxPlot": max_plot + eq_drift,
        }
        return DetectorOutput(
            detector_type=det.detector_type,
            channel_labels=[ch1_label, "PDA MaxPlot"],
            y_unit="mAU",
            time_min=t,
            signals=signals,
            spectrum_axis=wl_axis,
            spectrum_matrix=matrix,
            spectrum_axis_unit="nm",
            warnings=warnings,
            metadata={"pda_range_nm": (float(wl_axis[0]), float(wl_axis[-1]))},
        )


class UwuFLDetector(BaseDetector):
    """Shindei uwu-FL Floresans Dedektörü (RFU, yüksek seçicilik)."""

    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        t = elution.time_min
        warnings: list[str] = []
        if elution.max_pressure_mpa > 2.0:
            # Gerçek HPLC'de hücre kolon sonrasındadır; kullanıcı yüksek geri basınçlı hatta dikkat etmelidir.
            pass

        amap = _analyte_map(analytes)
        raw = np.zeros_like(t, dtype=float)
        for name, trace in elution.analyte_traces.items():
            an = amap.get(name)
            if an is None:
                continue
            ex_match = math.exp(-0.5 * ((det.ex_nm - an.rf_ex_nm) / 22.0) ** 2)
            em_match = math.exp(-0.5 * ((det.em_nm - an.rf_em_nm) / 26.0) ** 2)
            raw += trace * an.rf_quantum_yield * ex_match * em_match * 450.0

        noise_std = 0.08 + 0.35 * faults.immiscible_or_aged_lamp
        eq_drift = 2.0 * faults.insufficient_equilibration * np.exp(-t / 4.0)
        sig = _condition_signal(
            t, raw, det.response_sec, det.polarity, eq_drift, noise_std, 0.004 * faults.immiscible_or_aged_lamp, 5.0, seed
        )
        label = f"RF (Ex {det.ex_nm:.0f} / Em {det.em_nm:.0f} nm)"
        return DetectorOutput(
            detector_type=det.detector_type,
            channel_labels=[label],
            y_unit="RFU",
            time_min=t,
            signals={label: sig},
            warnings=warnings,
        )


class UwuRIDetector(BaseDetector):
    """Shindei uwu-RI Refraktif İndeks Dedektörü (µRIU, yalnız izokratik + negatif boşluk piki)."""

    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        t = elution.time_min
        warnings: list[str] = []
        phi_span = float(np.max(elution.phi_b_trace) - np.min(elution.phi_b_trace))
        if method.pump.mode != "isocratic" or phi_span > 0.5:
            warnings.append("uwu-RI gradyan elüsyonda kararlı çalışamaz (şiddetli baseline kayması).")

        amap = _analyte_map(analytes)
        raw = np.zeros_like(t, dtype=float)
        for name, trace in elution.analyte_traces.items():
            dn_dc = amap[name].ri_dn_dc if name in amap else 0.14
            raw += trace * dn_dc * 120.0

        # Çözücü/boşluk negatif piki t0 civarında (Boşluk piki davranışı)
        if math.isfinite(elution.dead_time_min) and not faults.needle_blocked:
            t0 = elution.dead_time_min
            raw -= 18.0 * np.exp(-0.5 * ((t - t0) / 0.07) ** 2)

        grad_drift = 18.0 * (elution.phi_b_trace - elution.phi_b_trace[0])
        eq_drift = 6.0 * faults.insufficient_equilibration * np.exp(-t / 5.0)
        noise_std = 0.06 + 0.15 * faults.pump_air_bubble + 0.12 * faults.immiscible_or_aged_lamp
        sig = _condition_signal(
            t, raw, det.response_sec, det.polarity, grad_drift + eq_drift, noise_std, 0.0, 0.0, seed
        )
        return DetectorOutput(
            detector_type=det.detector_type,
            channel_labels=["RID Ch1"],
            y_unit="µRIU",
            time_min=t,
            signals={"RID Ch1": sig},
            warnings=warnings,
        )


class LCMSDetector(BaseDetector):
    """Shindei uwu-MS1 (Single Quad) & uwu-MS3 (Triple Quad) Kütle Dedektörü (cps)."""

    def measure(
        self,
        det: DetectorMethod,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig,
        seed: int = 42,
    ) -> DetectorOutput:
        t = elution.time_min
        warnings: list[str] = []

        charge = -1 if det.ms_ion_source.endswith("-") else 1
        split_eff = max(0.05, min(1.0, det.ms_flow_split_ratio))
        dl_eff = math.exp(-0.5 * ((det.ms_dl_temp_c - 250.0) / 140.0) ** 2)
        hb_eff = math.exp(-0.5 * ((det.ms_heat_block_c - 400.0) / 220.0) ** 2)
        buffer_eff = 1.0
        if not method.pump.volatile_buffer:
            buffer_eff = 0.15
            warnings.append(
                f"{det.detector_type}: Uçucu olmayan tampon nedeniyle %85 iyon baskılanması ve kaynak kirlenmesi!"
            )

        scale = 12000.0 * split_eff * dl_eff * hb_eff * buffer_eff
        amap = _analyte_map(analytes)
        noise_std = 45.0 + 180.0 * faults.pump_air_bubble + 140.0 * faults.immiscible_or_aged_lamp
        rng = np.random.default_rng(seed)

        if det.ms_mode == "SCAN":
            base_step = 0.5 if (det.ms_mz_end - det.ms_mz_start) <= 600.0 else 1.0
            max_mz_pts = max(50, 8_000_000 // max(1, len(t)))
            mz_step = max(base_step, (det.ms_mz_end - det.ms_mz_start) / max_mz_pts)
            mz_axis = np.arange(det.ms_mz_start, det.ms_mz_end + 0.01, mz_step)
            matrix = np.zeros((len(t), len(mz_axis)), dtype=np.float32)

            for name, trace in elution.analyte_traces.items():
                an = amap.get(name)
                if an is None:
                    cluster = [(279.1591, 0.85), (280.1624, 0.15)]  # Ghost ftalat benzeri m/z
                else:
                    cluster = compute_isotope_cluster(an.formula, an.monoisotopic_mass, charge=charge)

                spec_vec = np.zeros_like(mz_axis, dtype=np.float32)
                for mz_val, frac in cluster:
                    spec_vec += (frac * np.exp(-0.5 * ((mz_axis - mz_val) / 0.32) ** 2)).astype(np.float32)
                matrix += np.outer(trace * scale, spec_vec).astype(np.float32)

            matrix = np.maximum(0.0, matrix + rng.normal(0.0, noise_std * 0.25, size=matrix.shape).astype(np.float32))
            tic = np.sum(matrix, axis=1, dtype=float)
            bpc = np.max(matrix, axis=1).astype(float)
            return DetectorOutput(
                detector_type=det.detector_type,
                channel_labels=[f"TIC ({det.ms_ion_source})", f"BPC ({det.ms_ion_source})"],
                y_unit="cps",
                time_min=t,
                signals={f"TIC ({det.ms_ion_source})": tic, f"BPC ({det.ms_ion_source})": bpc},
                spectrum_axis=mz_axis,
                spectrum_matrix=matrix,
                spectrum_axis_unit="m/z",
                warnings=warnings,
                metadata={"ion_source": det.ms_ion_source, "mode": "SCAN", "split_ratio": split_eff},
            )

        if det.ms_mode == "SIM":
            signals: dict[str, np.ndarray] = {}
            labels: list[str] = []
            targets = det.ms_sim_mz or [a.ms_adduct_pos or (a.monoisotopic_mass + 1.007276) for a in analytes[:2]]
            if not targets:
                targets = [100.0]
                warnings.append("SIM hedefi boş (Blank) — referans m/z 100.0 taban kanalı üretildi.")
            for idx, target_mz in enumerate(targets):
                raw = np.zeros_like(t, dtype=float)
                for name, trace in elution.analyte_traces.items():
                    an = amap.get(name)
                    if an is None:
                        continue
                    an_mz = (an.monoisotopic_mass + 1.007276) if charge >= 0 else (an.monoisotopic_mass - 1.007276)
                    if abs(an_mz - target_mz) <= 0.65:
                        raw += trace * scale * 2.5
                lbl = f"SIM m/z {target_mz:.2f}"
                labels.append(lbl)
                signals[lbl] = np.maximum(
                    0.0, _condition_signal(t, raw, det.response_sec * 0.3, 1, 0.0, noise_std * 0.35, 0.0, 0.0, seed + idx)
                )
            return DetectorOutput(
                detector_type=det.detector_type,
                channel_labels=labels,
                y_unit="cps",
                time_min=t,
                signals=signals,
                warnings=warnings,
                metadata={"ion_source": det.ms_ion_source, "mode": "SIM"},
            )

        # MRM (uwu-MS3)
        if det.detector_type == "uwu-MS1":
            warnings.append("uwu-MS1 MRM modunu desteklemez; lütfen SCAN veya SIM kullanın.")
        signals = {}
        labels = []
        transitions = det.ms_mrm_transitions
        if not transitions:
            # Otomatik analit MRM geçişleri (preview kolaylığı)
            from ..core.models import MRMTransition

            transitions = [
                MRMTransition(
                    precursor_mz=a.ms_adduct_pos or (a.monoisotopic_mass + 1.0073),
                    product_mz=a.ms_mrm_product_mz or max(50.0, a.monoisotopic_mass - 42.0),
                    collision_energy_ev=22.0,
                    name=a.name,
                )
                for a in analytes
            ]
        for idx, tr in enumerate(transitions):
            raw = np.zeros_like(t, dtype=float)
            ce_eff = math.exp(-0.5 * ((tr.collision_energy_ev - 22.0) / 14.0) ** 2)
            for name, trace in elution.analyte_traces.items():
                an = amap.get(name)
                if an is None:
                    continue
                an_prec = an.ms_adduct_pos or (an.monoisotopic_mass + 1.0073)
                an_prod = an.ms_mrm_product_mz or max(50.0, an.monoisotopic_mass - 42.0)
                if abs(an_prec - tr.precursor_mz) <= 0.7 and abs(an_prod - tr.product_mz) <= 0.8:
                    raw += trace * scale * 5.0 * ce_eff
            lbl = f"MRM {tr.precursor_mz:.1f}->{tr.product_mz:.1f}" + (f" ({tr.name})" if tr.name else "")
            labels.append(lbl)
            signals[lbl] = np.maximum(
                0.0, _condition_signal(t, raw, det.response_sec * 0.25, 1, 0.0, noise_std * 0.15, 0.0, 0.0, seed + idx)
            )
        if not labels:
            labels = ["MRM Blank (TIC)"]
            signals["MRM Blank (TIC)"] = np.maximum(
                0.0, _condition_signal(t, np.zeros_like(t, dtype=float), det.response_sec * 0.25, 1, 0.0, noise_std * 0.15, 0.0, 0.0, seed)
            )
            warnings.append("MRM geçiş listesi boş (Blank) — referans gürültü kanalı üretildi.")
        return DetectorOutput(
            detector_type=det.detector_type,
            channel_labels=labels,
            y_unit="cps",
            time_min=t,
            signals=signals,
            warnings=warnings,
            metadata={"ion_source": det.ms_ion_source, "mode": "MRM"},
        )


class DetectorBus:
    """Aktif dedektör zincirini sırayla yürüten strateji yöneticisi."""

    _REGISTRY: dict[str, type[BaseDetector]] = {
        "uwu-UV": UwuUVDetector,
        "uwu-PDA": UwuPDADetector,
        "uwu-FL": UwuFLDetector,
        "uwu-RI": UwuRIDetector,
        "uwu-MS1": LCMSDetector,
        "uwu-MS3": LCMSDetector,
    }

    @classmethod
    def run_detectors(
        cls,
        method: MethodFile,
        analytes: list[Analyte],
        elution: ElutionResult,
        faults: FaultConfig | None = None,
        seed: int = 42,
    ) -> list[DetectorOutput]:
        f = faults or FaultConfig()
        outputs: list[DetectorOutput] = []
        for idx, det in enumerate(method.detectors):
            if not det.enabled:
                continue
            impl_cls = cls._REGISTRY.get(det.detector_type)
            if impl_cls is None:
                raise ValueError(f"Kayıtsız dedektör tipi: {det.detector_type}")
            outputs.append(impl_cls().measure(det, method, analytes, elution, f, seed=seed + idx * 17))
        if not outputs:
            raise ValueError("En az bir aktif dedektör etkinleştirilmelidir.")
        return outputs
