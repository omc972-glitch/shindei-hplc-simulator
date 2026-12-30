"""Shindei pampam / uwu-Compact / uwu-Pro hibrit veri modelleri ve doğrulama kuralları."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from enum import Enum
from pathlib import Path
from typing import Any


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _filter_fields(dc_cls: type, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"{dc_cls.__name__} JSON nesnesi dict olmalıdır.")
    allowed = {f.name for f in fields(dc_cls)}
    return {k: v for k, v in raw.items() if k in allowed}


class InstrumentState(str, Enum):
    """uwu-S2 / uwu-P2 / pampam birleşik 25 durumlu cihaz durum makinesi."""

    POWER_OFF = "POWER_OFF"
    POWER_ON = "POWER_ON"
    Z_HOME = "Z_HOME"
    MANUAL_PRIME = "MANUAL_PRIME"
    PURGE_A = "PURGE_A"
    PURGE_B = "PURGE_B"
    PURGE_C = "PURGE_C"
    PURGE_D = "PURGE_D"
    SAMPLER_PURGE = "SAMPLER_PURGE"
    INIT_CONC_FLOW = "INIT_CONC_FLOW"
    WARM_UP = "WARM_UP"
    WAIT_OVEN = "WAIT_OVEN"
    WAIT_COOLER = "WAIT_COOLER"
    WAIT_CELL_TEMP = "WAIT_CELL_TEMP"
    READY = "READY"
    PRETREAT = "PRETREAT"
    INJECTING = "INJECTING"
    RUNNING = "RUNNING"
    PAUSE = "PAUSE"
    POSTTREAT = "POSTTREAT"
    COOLING_DOWN = "COOLING_DOWN"
    SLEEP = "SLEEP"
    SAFETY_LOCK = "SAFETY_LOCK"
    ERROR = "ERROR"
    FATAL_ERROR = "FATAL_ERROR"


@dataclass
class GradientStep:
    """LC Time Program adımı (Shindei kuralı: t >= 0.01 dk)."""

    time_min: float
    module: str
    action: str
    value: float

    def validate(self) -> None:
        if not _is_finite_num(self.time_min) or not _is_finite_num(self.value):
            raise ValueError("Time Program değerleri sonlu sayı olmalıdır.")
        if self.time_min < 0.01 or self.time_min > 1440.0:
            raise ValueError(
                f"Time Program adımı 0.01–1440.0 dk arasında olmalıdır (girilen: {self.time_min})."
            )
        act_up = self.action.upper()
        if act_up.endswith(".CURV") and not (-10.0 <= self.value <= 10.0):
            raise ValueError(
                f"Gradyan eğri katsayısı (.CURV) -10 ile +10 arasında olmalıdır (girilen: {self.value})."
            )
        if act_up.endswith(".CONC") and not (0.0 <= self.value <= 100.0):
            raise ValueError(
                f"Çözücü yüzdesi (.CONC) 0 ile 100 arasında olmalıdır (girilen: {self.value})."
            )


@dataclass
class PumpMethod:
    """Pompa metot parametreleri (uwu-P1 / uwu-S2 / uwu-P2 birleşik)."""

    mode: str = "isocratic"  # "isocratic" | "low_pressure_gradient"
    flow_ml_min: float = 1.0
    b_conc: float = 0.0
    c_conc: float = 0.0
    d_conc: float = 0.0
    p_max_mpa: float = 40.0
    p_min_mpa: float = 0.0
    system_protect: bool = False
    comp_a: float = 0.45
    comp_b: float = 1.20
    comp_c: float = 1.25
    comp_d: float = 1.20
    lpge_cycle: str = "auto"  # "auto" | "2" | "4" | "8"
    mixer_volume_ul: float = 40.0
    volatile_buffer: bool = True

    @property
    def a_conc(self) -> float:
        return round(100.0 - (self.b_conc + self.c_conc + self.d_conc), 4)

    def validate(self) -> None:
        if self.mode not in ("isocratic", "low_pressure_gradient"):
            raise ValueError(f"Geçersiz pompa modu: {self.mode}")
        for fname in ("flow_ml_min", "b_conc", "c_conc", "d_conc", "p_max_mpa", "p_min_mpa"):
            if not _is_finite_num(getattr(self, fname)):
                raise ValueError(f"Pompa parametresi sonlu sayı olmalıdır: {fname}")
        if not (0.0 <= self.flow_ml_min <= 10.0):
            raise ValueError(
                f"Akış hızı 0.0 ile 10.0 mL/dk arasında olmalıdır (girilen: {self.flow_ml_min})."
            )
        for name, val in (("b_conc", self.b_conc), ("c_conc", self.c_conc), ("d_conc", self.d_conc)):
            if not (0.0 <= val <= 100.0):
                raise ValueError(f"{name} 0 ile 100 arasında olmalıdır (girilen: {val}).")
        bcd = self.b_conc + self.c_conc + self.d_conc
        if bcd > 100.0 + 1e-9:
            raise ValueError(f"B + C + D toplamı %100'ü aşamaz (toplam: {bcd}%).")
        if self.p_min_mpa < 0.0 or self.p_max_mpa <= 0.0 or self.p_min_mpa > self.p_max_mpa:
            raise ValueError(
                f"Geçersiz basınç sınırları: P.MIN={self.p_min_mpa}, P.MAX={self.p_max_mpa}."
            )
        if self.lpge_cycle not in ("auto", "2", "4", "8"):
            raise ValueError(f"Geçersiz LPGE çevrim modu: {self.lpge_cycle}")


@dataclass
class OvenMethod:
    """Kolon fırını parametreleri (uwu-Ov2 / uwu-Ov1 / uwu-S2)."""

    enabled: bool = True
    temp_c: float = 40.0
    max_temp_c: float = 85.0
    ready_range_c: float = 0.5

    def validate(self) -> None:
        if not (_is_finite_num(self.temp_c) and _is_finite_num(self.max_temp_c) and _is_finite_num(self.ready_range_c)):
            raise ValueError("Fırın sıcaklık parametreleri sonlu sayı olmalıdır.")
        if not (4.0 <= self.temp_c <= 90.0):
            raise ValueError(f"Fırın sıcaklığı 4–90 °C arasında olmalıdır (girilen: {self.temp_c}).")
        if not (5.0 <= self.max_temp_c <= 90.0):
            raise ValueError(
                f"Maksimum fırın sıcaklığı 5–90 °C arasında olmalıdır (girilen: {self.max_temp_c})."
            )
        if self.temp_c > self.max_temp_c:
            raise ValueError(
                f"Hedef sıcaklık ({self.temp_c} °C) maksimum sınırı ({self.max_temp_c} °C) aşamaz."
            )
        if not (0.1 <= self.ready_range_c <= 5.0):
            raise ValueError("Ready Range 0.1–5.0 °C arasında olmalıdır.")


@dataclass
class AutosamplerMethod:
    """Oto-örnekleyici parametreleri (uwu-AS1 / uwu-AS2 / uwu-S3)."""

    rack_type: str = "Rack 1.5mL 70 vials"
    cooler_enabled: bool = True
    cooler_temp_c: float = 15.0
    rinse_volume_ul: float = 500.0
    needle_stroke_mm: float = 52.0
    sampling_speed_ul_s: float = 15.0
    purge_time_min: float = 25.0
    overlap_injection: bool = False
    on_time_delay_ul: float = 385.0

    def validate(self) -> None:
        if not (_is_finite_num(self.cooler_temp_c) and _is_finite_num(self.sampling_speed_ul_s) and _is_finite_num(self.purge_time_min)):
            raise ValueError("Oto-örnekleyici parametreleri sonlu sayı olmalıdır.")
        if not (4.0 <= self.cooler_temp_c <= 45.0):
            raise ValueError("Soğutucu sıcaklığı 4–45 °C arasında olmalıdır.")
        if not (0.1 <= self.sampling_speed_ul_s <= 15.0):
            raise ValueError("Örnekleme hızı 0.1–15.0 µL/sn arasında olmalıdır.")
        if not (0.0 <= self.purge_time_min <= 25.0):
            raise ValueError("Purge süresi 0–25.0 dk arasında olmalıdır.")


@dataclass
class MRMTransition:
    """Üçlü kuadrupol (uwu-MS3) MRM geçiş tanımı."""

    precursor_mz: float
    product_mz: float
    collision_energy_ev: float = 20.0
    dwell_time_ms: float = 20.0
    name: str = ""

    def validate(self) -> None:
        if not (2.0 <= self.precursor_mz <= 2000.0):
            raise ValueError(f"Precursor m/z 2–2000 aralığında olmalıdır (girilen: {self.precursor_mz}).")
        if not (2.0 <= self.product_mz <= 2000.0):
            raise ValueError(f"Product m/z 2–2000 aralığında olmalıdır (girilen: {self.product_mz}).")
        if not (0.0 <= self.collision_energy_ev <= 100.0):
            raise ValueError(
                f"Çarpışma enerjisi (CE) 0–100 eV aralığında olmalıdır (girilen: {self.collision_energy_ev})."
            )
        if self.dwell_time_ms <= 0.0:
            raise ValueError(f"Dwell süresi 0'dan büyük olmalıdır (girilen: {self.dwell_time_ms}).")


@dataclass
class DetectorMethod:
    """Dedektör parametreleri (uwu-UV, uwu-PDA, uwu-RI, uwu-FL, uwu-MS1, uwu-MS3)."""

    detector_type: str = "uwu-UV"  # "uwu-UV" | "uwu-PDA" | "uwu-RI" | "uwu-FL" | "uwu-MS1" | "uwu-MS3"
    enabled: bool = True
    lamp: str = "D2"  # "D2" | "W" | "D2+W" | "Xe" | "OFF"
    polarity: int = 1  # 1 or -1
    wavelength_ch1_nm: float = 254.0
    wavelength_ch2_nm: float | None = None
    pda_start_nm: float = 190.0
    pda_end_nm: float = 400.0
    ex_nm: float = 280.0
    em_nm: float = 340.0
    response_sec: float = 1.0
    cell_temp_c: float = 40.0
    sampling_hz: float = 2.0
    ms_ion_source: str = "ESI+"  # "ESI+" | "ESI-" | "APCI+" | "APCI-" | "uwu-Dual"
    ms_mode: str = "SCAN"  # "SCAN" | "SIM" | "MRM"
    ms_mz_start: float = 50.0
    ms_mz_end: float = 1000.0
    ms_sim_mz: list[float] = field(default_factory=list)
    ms_mrm_transitions: list[MRMTransition] = field(default_factory=list)
    ms_flow_split_ratio: float = 1.0
    ms_dl_temp_c: float = 250.0
    ms_heat_block_c: float = 400.0
    ms_nebulizing_gas_l_min: float = 1.5
    ms_drying_gas_l_min: float = 15.0

    @property
    def is_ms(self) -> bool:
        return self.detector_type in ("uwu-MS1", "uwu-MS3")

    @property
    def is_destructive(self) -> bool:
        return self.is_ms

    def validate(self, pump_mode: str = "isocratic", volatile_buffer: bool = True) -> None:
        valid_types = ("uwu-UV", "uwu-PDA", "uwu-RI", "uwu-FL", "uwu-MS1", "uwu-MS3")
        if self.detector_type not in valid_types:
            raise ValueError(f"Desteklenmeyen dedektör tipi: {self.detector_type}")
        if self.polarity not in (1, -1):
            raise ValueError("Dedektör polaritesi 1 veya -1 olmalıdır.")
        if not _is_finite_num(self.sampling_hz) or not (0.1 <= self.sampling_hz <= 100.0):
            raise ValueError("Örnekleme frekansı 0.1 <= Hz <= 100 aralığında sonlu olmalıdır.")
        if not _is_finite_num(self.response_sec) or not (0.0 <= self.response_sec <= 30.0):
            raise ValueError("Response süresi 0.0 <= s <= 30.0 aralığında sonlu olmalıdır.")

        if not self.enabled:
            return

        if self.detector_type == "uwu-UV":
            for wl in (self.wavelength_ch1_nm, self.wavelength_ch2_nm):
                if wl is not None and not (190.0 <= wl <= 700.0):
                    raise ValueError(f"uwu-UV dalga boyu 190–700 nm arasında olmalıdır (girilen: {wl}).")
            if self.wavelength_ch2_nm is not None:
                c1_uv = 190.0 <= self.wavelength_ch1_nm <= 370.0
                c2_uv = 190.0 <= self.wavelength_ch2_nm <= 370.0
                if c1_uv != c2_uv:
                    raise ValueError(
                        "uwu-UV Dual modda Ch1 ve Ch2 aynı spektral bantta olmalıdır "
                        "(her ikisi 190–370 nm veya her ikisi 371–700 nm)."
                    )
        elif self.detector_type == "uwu-PDA":
            if not (190.0 <= self.pda_start_nm < self.pda_end_nm <= 800.0):
                raise ValueError("uwu-PDA PDA aralığı 190 <= start < end <= 800 nm olmalıdır.")
        elif self.detector_type == "uwu-RI":
            if pump_mode != "isocratic":
                raise ValueError("uwu-RI refraktif indeks dedektörü yalnızca izokratik modda kullanılabilir.")
        elif self.detector_type == "uwu-FL":
            if not (200.0 <= self.ex_nm <= 900.0 and 200.0 <= self.em_nm <= 900.0):
                raise ValueError("uwu-FL Ex/Em dalga boyları 200–900 nm arasında olmalıdır.")
        elif self.is_ms:
            if not volatile_buffer:
                raise ValueError(
                    f"{self.detector_type} ile uçucu olmayan tampon (fosfat vb.) kullanılamaz."
                )
            if self.ms_ion_source not in ("ESI+", "ESI-", "APCI+", "APCI-", "uwu-Dual"):
                raise ValueError(f"Geçersiz MS iyon kaynağı: {self.ms_ion_source}")
            if self.ms_mode not in ("SCAN", "SIM", "MRM"):
                raise ValueError(f"Geçersiz MS tarama modu: {self.ms_mode}")
            if self.detector_type == "uwu-MS1" and self.ms_mode == "MRM":
                raise ValueError("uwu-MS1 (tekli kuadrupol) MRM modunu desteklemez; SCAN veya SIM seçin.")
            if not (0.0 < self.ms_flow_split_ratio <= 1.0):
                raise ValueError("MS akış bölücü oranı (0.0, 1.0] aralığında olmalıdır.")
            if not (50.0 <= self.ms_dl_temp_c <= 350.0):
                raise ValueError("MS Desolvation Line sıcaklığı 50–350 °C arasında olmalıdır.")
            if not (50.0 <= self.ms_heat_block_c <= 500.0):
                raise ValueError("MS Heat Block sıcaklığı 50–500 °C arasında olmalıdır.")
            if self.ms_mode == "SCAN":
                if not (2.0 <= self.ms_mz_start < self.ms_mz_end <= 2000.0):
                    raise ValueError("MS SCAN aralığı 2 <= mz_start < mz_end <= 2000 olmalıdır.")
            elif self.ms_mode == "SIM":
                if not self.ms_sim_mz:
                    raise ValueError("SIM modu için en az bir hedef m/z girilmelidir.")
                for mz in self.ms_sim_mz:
                    if not (2.0 <= mz <= 2000.0):
                        raise ValueError(f"SIM hedef m/z 2–2000 aralığında olmalıdır (girilen: {mz}).")
            elif self.ms_mode == "MRM":
                if not self.ms_mrm_transitions:
                    raise ValueError("MRM modu için en az bir MRMTransition tanımlanmalıdır.")
                for tr in self.ms_mrm_transitions:
                    tr.validate()


@dataclass
class ColumnSpec:
    """Kolon geometrisi, kimyası ve yaşlanma durumu."""

    name: str = "kalinka C18 150x4.6 (5um)"
    length_mm: float = 150.0
    id_mm: float = 4.6
    particle_um: float = 5.0
    pore_a: float = 100.0
    stationary_phase: str = "C18"
    silica_type: str = "B"  # "A" | "B"
    porosity: float = 0.68
    max_pressure_mpa: float = 40.0
    age_column_volumes: float = 0.0
    health: float = 1.0  # 0.0 - 1.0
    particle_type: str = "FPP"  # "FPP" | "SPP" (Core-Shell)
    ph_min: float = 2.0
    ph_max: float = 8.0

    def validate(self) -> None:
        for fname in ("length_mm", "id_mm", "particle_um", "porosity", "max_pressure_mpa", "ph_min", "ph_max"):
            if not _is_finite_num(getattr(self, fname)):
                raise ValueError(f"Kolon parametresi sonlu sayı olmalıdır: {fname}")
        if not (1.0 <= self.length_mm <= 2000.0) or not (0.05 <= self.id_mm <= 200.0) or not (0.5 <= self.particle_um <= 50.0):
            raise ValueError("Kolon boyutları ve partikül çapı geçerli fiziksel aralıkta olmalıdır.")
        if not (0.1 <= self.porosity <= 0.99):
            raise ValueError("Kolon porozitesi 0.1–0.99 arasında olmalıdır.")
        if not (1.0 <= self.max_pressure_mpa <= 200.0):
            raise ValueError("Maksimum kolon basıncı 1–200 MPa arasında olmalıdır.")
        if self.particle_type not in ("FPP", "SPP"):
            raise ValueError(f"Geçersiz partikül tipi: {self.particle_type} (FPP veya SPP olmalı)")
        if not (0.0 <= self.ph_min < self.ph_max <= 14.0):
            raise ValueError(f"Geçersiz pH aralığı: {self.ph_min} - {self.ph_max}")

    @property
    def l_over_dp(self) -> float:
        return (self.length_mm * 1000.0) / self.particle_um

    @property
    def column_volume_ml(self) -> float:
        radius_cm = (self.id_mm / 10.0) / 2.0
        length_cm = self.length_mm / 10.0
        return math.pi * (radius_cm**2) * length_cm * self.porosity


@dataclass
class IntegrationParams:
    """anane ve klasik uwu-Classic pik entegrasyon parametreleri."""

    algorithm: str = "anane"  # "anane" | "uwu_classic"
    # anane parametreleri
    noise_estimation_mode: str = "auto"  # "auto" | "off" | "time_range"
    noise_start_min: float = 0.0
    noise_end_min: float = 1.0
    manual_noise_level: float = 0.05
    detection_threshold: float = 5.0  # NR seviyesi (Threshold = Noise * NR)
    min_half_width_sec: float = 1.5
    max_half_width_sec: float = 60.0
    detect_shoulder_peaks: bool = True
    shoulder_sensitivity: float = 4.0
    baseline_type: str = "standard_auto"  # "standard_auto" | "vertical_division" | "base_to_base"
    baseline_method: str = "airpls"  # "airpls" | "snip" | "asls" | "linear"
    valley_height_ratio: float = 0.10
    baseline_length_min: float = 5.0
    tangential_skim_ratio: float = 0.10
    detect_negative_peaks: bool = False
    # Klasik uwu-Classic parametreleri
    slope_threshold: float = 50.0  # birim / dk
    width_sec: float = 5.0
    drift_per_min: float = 0.0
    # Ortak eleme filtreleri
    min_area: float = 0.0
    min_height: float = 0.0
    exclude_before_min: float = 0.0

    def validate(self) -> None:
        if self.algorithm not in ("anane", "uwu_classic"):
            raise ValueError(f"Geçersiz entegrasyon algoritması: {self.algorithm}")
        if self.noise_estimation_mode not in ("auto", "off", "time_range"):
            raise ValueError(f"Geçersiz gürültü kestirim modu: {self.noise_estimation_mode}")
        if self.noise_end_min < self.noise_start_min:
            raise ValueError("noise_end_min, noise_start_min değerinden küçük olamaz.")
        if self.manual_noise_level <= 0.0:
            raise ValueError("manual_noise_level 0'dan büyük olmalıdır.")
        if not (0.5 <= self.detection_threshold <= 100.0):
            raise ValueError("detection_threshold (NR) 0.5 ile 100.0 arasında olmalıdır.")
        if not (0.2 <= self.min_half_width_sec < self.max_half_width_sec <= 600.0):
            raise ValueError("0.2 <= min_half_width_sec < max_half_width_sec <= 600.0 olmalıdır.")
        if self.baseline_type not in ("standard_auto", "vertical_division", "base_to_base"):
            raise ValueError(f"Geçersiz baseline_type: {self.baseline_type}")
        if self.baseline_method not in ("airpls", "snip", "asls", "linear"):
            raise ValueError(f"Geçersiz baseline_method: {self.baseline_method}")
        if not (0.0 <= self.valley_height_ratio <= 1.0):
            raise ValueError("valley_height_ratio 0.0 ile 1.0 arasında olmalıdır.")


@dataclass
class ManualIntegrationEvent:
    """21 CFR Part 11 izlenebilirlikli manuel entegrasyon müdahalesi."""

    event_type: str  # "set_bounds" | "split_at" | "delete_peak" | "integration_on_time"
    target_time_min: float
    t_start_min: float | None = None
    t_end_min: float | None = None
    operator: str = "Admin"
    reason_code: str = "Analist manuel inceleme"
    timestamp_utc: str = ""


@dataclass
class MethodFile:
    """Shindei `.lcm` eşdeğeri metot dosyası modeli."""

    name: str = "DefaultMethod"
    stop_time_min: float = 10.0
    pump: PumpMethod = field(default_factory=PumpMethod)
    oven: OvenMethod = field(default_factory=OvenMethod)
    autosampler: AutosamplerMethod = field(default_factory=AutosamplerMethod)
    detectors: list[DetectorMethod] = field(default_factory=lambda: [DetectorMethod()])
    time_program: list[GradientStep] = field(default_factory=list)
    column: ColumnSpec = field(default_factory=ColumnSpec)
    integration: IntegrationParams = field(default_factory=IntegrationParams)

    def validate(self) -> None:
        if not _is_finite_num(self.stop_time_min) or not (0.1 <= self.stop_time_min <= 240.0):
            raise ValueError("LC Stop Time 0.1–240.0 dk arasında sonlu sayı olmalıdır.")
        self.pump.validate()
        self.oven.validate()
        self.autosampler.validate()
        self.column.validate()
        active_detectors = [d for d in self.detectors if d.enabled]
        if self.detectors and not active_detectors:
            raise ValueError("Metotta en az bir aktif dedektör bulunmalıdır.")
        for idx, det in enumerate(active_detectors):
            det.validate(self.pump.mode, self.pump.volatile_buffer)
            if det.is_destructive and det.ms_flow_split_ratio >= 1.0 and idx < len(active_detectors) - 1:
                raise ValueError(
                    f"{det.detector_type} yıkıcı (destructive) bir dedektördür; akış bölücü (split_ratio < 1.0) "
                    "olmadan ardından başka bir aktif dedektör bağlanamaz."
                )
        for step in self.time_program:
            step.validate()
        self.integration.validate()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MethodFile":
        if not isinstance(data, dict):
            raise ValueError("Method JSON üst nesnesi dict olmalıdır.")
        try:
            detectors: list[DetectorMethod] = []
            for raw_det in data.get("detectors", [{}]):
                d = _filter_fields(DetectorMethod, raw_det)
                d["ms_mrm_transitions"] = [
                    MRMTransition(**_filter_fields(MRMTransition, tr))
                    for tr in d.get("ms_mrm_transitions", [])
                ]
                detectors.append(DetectorMethod(**d))
            return cls(
                name=str(data.get("name", "DefaultMethod")),
                stop_time_min=float(data.get("stop_time_min", 10.0)),
                pump=PumpMethod(**_filter_fields(PumpMethod, data.get("pump", {}))),
                oven=OvenMethod(**_filter_fields(OvenMethod, data.get("oven", {}))),
                autosampler=AutosamplerMethod(**_filter_fields(AutosamplerMethod, data.get("autosampler", {}))),
                detectors=detectors,
                time_program=[GradientStep(**_filter_fields(GradientStep, s)) for s in data.get("time_program", [])],
                column=ColumnSpec(**_filter_fields(ColumnSpec, data.get("column", {}))),
                integration=IntegrationParams(**_filter_fields(IntegrationParams, data.get("integration", {}))),
            )
        except (TypeError, KeyError) as exc:
            raise ValueError(f"Geçersiz metot JSON yapısı: {exc}") from exc

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "MethodFile":
        return cls.from_dict(json.loads(raw))

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_json(), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> "MethodFile":
        obj = cls.from_json(Path(path).read_text(encoding="utf-8"))
        obj.validate()
        return obj


@dataclass
class BatchRow:
    """Batch Tablosu satırı (Vial# = -1 enjeksiyonsuz `-da` bekleme satırını temsil eder)."""

    vial_num: int
    tray_name: str = "1"
    sample_name: str = "Sample"
    sample_id: str = "ID-01"
    sample_type: str = "Unknown"  # "Unknown" | "Standard" | "Blank"
    method_file: str = "default.lcm.json"
    data_file: str = "run_01.lcd.json"
    level_num: int = 0
    inj_volume_ul: float = 10.0
    report_format_file: str = "defaultSystemDefault.lsr"

    def validate(self) -> None:
        if self.vial_num < -1 or self.vial_num == 0:
            raise ValueError(
                f"Vial# pozitif tam sayı veya enjeksiyonsuz bekleme için -1 olmalıdır (girilen: {self.vial_num})."
            )
        if not _is_finite_num(self.inj_volume_ul):
            raise ValueError("Enjeksiyon hacmi sonlu sayı olmalıdır.")
        if self.vial_num > 0 and not (0.1 <= self.inj_volume_ul <= 2000.0):
            raise ValueError(f"Enjeksiyon hacmi 0.1–2000 µL aralığında olmalıdır (girilen: {self.inj_volume_ul}).")


@dataclass
class BatchFile:
    """Shindei `.lcb` eşdeğeri Batch dosyası modeli."""

    name: str = "DefaultBatch"
    rows: list[BatchRow] = field(default_factory=list)

    def validate(self) -> None:
        for row in self.rows:
            row.validate()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BatchFile":
        if not isinstance(data, dict):
            raise ValueError("Batch JSON üst nesnesi dict olmalıdır.")
        try:
            return cls(
                name=str(data.get("name", "DefaultBatch")),
                rows=[BatchRow(**_filter_fields(BatchRow, r)) for r in data.get("rows", [])],
            )
        except (TypeError, KeyError) as exc:
            raise ValueError(f"Geçersiz batch JSON yapısı: {exc}") from exc

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> "BatchFile":
        return cls.from_dict(json.loads(raw))

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_json(), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: str | Path) -> "BatchFile":
        obj = cls.from_json(Path(path).read_text(encoding="utf-8"))
        obj.validate()
        return obj


@dataclass
class VialSample:
    """Oto-örnekleyici tepsisindeki bir numune/standart/blank viali."""

    vial_num: int
    name: str
    sample_type: str = "Unknown"  # "Blank" | "Standard" | "Unknown"
    level_num: int = 0
    dilution_factor: float = 1.0
    scale_factor: float = 1.0
    mix_name: str = "QC Paraben (Koruyucu-MT)"
    custom_concentrations: dict[str, float] = field(default_factory=dict)
    is_blind_unknown: bool = False
    true_assay_pct: float | None = None
    prep_mass_mg: float | None = None
    prep_volume_ml: float | None = None
    nominal_label: str = ""

    def validate(self) -> None:
        if self.sample_type not in ("Blank", "Standard", "Unknown"):
            raise ValueError(f"Geçersiz sample_type: {self.sample_type}")
        if not _is_finite_num(self.dilution_factor) or self.dilution_factor <= 0.0:
            raise ValueError("dilution_factor 0'dan büyük sonlu sayı olmalıdır.")
        if not _is_finite_num(self.scale_factor) or self.scale_factor < 0.0:
            raise ValueError("scale_factor negatif olmayan sonlu sayı olmalıdır.")
        for k, val in self.custom_concentrations.items():
            if not _is_finite_num(val) or not (0.0 <= float(val) <= 1e7):
                raise ValueError(f"Geçersiz analit konsantrasyonu ({k}): {val}")

