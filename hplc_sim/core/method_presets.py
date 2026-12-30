"""Hazır Shindei HPLC/LC-MS metot şablonları ve `-da` düşük akış dönüştürücüsü."""

from __future__ import annotations

from dataclasses import replace

from .chemistry_db import COLUMN_PRESETS
from .models import (
    AutosamplerMethod,
    DetectorMethod,
    GradientStep,
    IntegrationParams,
    MethodFile,
    MRMTransition,
    OvenMethod,
    PumpMethod,
)


def make_low_flow_da_method(method: MethodFile) -> MethodFile:
    """Gece/bekleme için `-da` düşük akış metodunu üretir."""
    low_flow = 0.2 if method.pump.mode == "low_pressure_gradient" else 0.1
    out = replace(
        method,
        name=f"{method.name}-da" if not method.name.endswith("-da") else method.name,
        stop_time_min=min(method.stop_time_min, 10.0),
        pump=replace(method.pump, flow_ml_min=low_flow),
        time_program=[],
    )
    out.validate()
    return out


METHOD_PRESETS: dict[str, MethodFile] = {
    "Koruyucu-MT (İzokratik UV 254nm)": MethodFile(
        name="Koruyucu-MT",
        stop_time_min=18.0,
        pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=45.0, p_max_mpa=40.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=40.0, max_temp_c=85.0),
        autosampler=AutosamplerMethod(cooler_temp_c=15.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=254.0, sampling_hz=2.0)],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
        integration=IntegrationParams(algorithm="anane", detection_threshold=5.0),
    ),
    "Koruyucu-Gradyan (LPGE 25→85% ACN)": MethodFile(
        name="Koruyucu-Gradyan",
        stop_time_min=15.0,
        pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.0, b_conc=25.0, p_max_mpa=40.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=40.0, max_temp_c=85.0),
        autosampler=AutosamplerMethod(cooler_temp_c=15.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=254.0, sampling_hz=2.0)],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 25.0),
            GradientStep(9.00, "Pumps", "B.CONC", 85.0),
            GradientStep(11.00, "Pumps", "B.CONC", 85.0),
            GradientStep(12.50, "Pumps", "B.CONC", 25.0),
            GradientStep(15.00, "Controller", "Stop", 0.0),
        ],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
        integration=IntegrationParams(algorithm="anane", baseline_method="airpls"),
    ),
    "Koruyucu-da (Düşük Akış 0.1 mL/dk)": MethodFile(
        name="Koruyucu-da",
        stop_time_min=10.0,
        pump=PumpMethod(mode="isocratic", flow_ml_min=0.1, b_conc=45.0, p_max_mpa=40.0, p_min_mpa=0.0),
        oven=OvenMethod(enabled=True, temp_c=40.0, max_temp_c=85.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=254.0, sampling_hz=2.0)],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
    ),
    "Analgesic-PDA (3D 190-400nm Gradyan)": MethodFile(
        name="Analgesic-PDA",
        stop_time_min=12.0,
        pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.2, b_conc=20.0, p_max_mpa=60.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=40.0, max_temp_c=85.0),
        detectors=[
            DetectorMethod(
                detector_type="uwu-PDA",
                wavelength_ch1_nm=243.0,
                pda_start_nm=190.0,
                pda_end_nm=400.0,
                sampling_hz=2.0,
            )
        ],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 20.0),
            GradientStep(7.50, "Pumps", "B.CONC", 75.0),
            GradientStep(9.50, "Pumps", "B.CONC", 20.0),
            GradientStep(12.00, "Controller", "Stop", 0.0),
        ],
        column=COLUMN_PRESETS["kalinka kek 100x3.0 (2.2um, 60 MPa)"],
    ),
    "uwu-MS3-MRM (ESI+ Uçucu Tampon)": MethodFile(
        name="uwu-MS3-MRM",
        stop_time_min=12.0,
        pump=PumpMethod(
            mode="low_pressure_gradient",
            flow_ml_min=0.5,
            b_conc=25.0,
            p_max_mpa=44.0,
            p_min_mpa=0.2,
            volatile_buffer=True,
        ),
        oven=OvenMethod(enabled=True, temp_c=40.0),
        detectors=[
            DetectorMethod(
                detector_type="uwu-MS3",
                ms_ion_source="ESI+",
                ms_mode="MRM",
                ms_mrm_transitions=[
                    MRMTransition(195.0877, 138.0662, 22.0, name="Caffeine"),
                    MRMTransition(153.0546, 121.0284, 20.0, name="Methylparaben"),
                    MRMTransition(167.0703, 139.0390, 20.0, name="Ethylparaben"),
                ],
                sampling_hz=5.0,
            )
        ],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 25.0),
            GradientStep(7.00, "Pumps", "B.CONC", 85.0),
            GradientStep(9.50, "Pumps", "B.CONC", 25.0),
        ],
        column=COLUMN_PRESETS["kalinka Micro 150x2.0 (3um)"],
    ),
    "Basic-Pharma-RF (Ex290/Em340 Floresans)": MethodFile(
        name="Basic-Pharma-RF",
        stop_time_min=14.0,
        pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=45.0, p_max_mpa=40.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=35.0),
        detectors=[
            DetectorMethod(detector_type="uwu-FL", lamp="Xe", ex_nm=290.0, em_nm=340.0, sampling_hz=5.0)
        ],
        column=COLUMN_PRESETS["kalinka C18 150x4.6 (5um, Type B)"],
    ),
    "NSAID-C8-CoreShell (kek 2.7µm Gradyan)": MethodFile(
        name="NSAID-C8-CoreShell",
        stop_time_min=12.0,
        pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.1, b_conc=22.0, p_max_mpa=45.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=38.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=232.0, sampling_hz=5.0)],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 22.0),
            GradientStep(7.00, "Pumps", "B.CONC", 80.0),
            GradientStep(9.50, "Pumps", "B.CONC", 22.0),
            GradientStep(12.00, "Controller", "Stop", 0.0),
        ],
        column=COLUMN_PRESETS["kalinka kek C8 100x4.6 (2.7um, Core-Shell)"],
    ),
    "Vitaminler-Polar-AQ (C18-AQ 270nm)": MethodFile(
        name="Vitaminler-Polar-AQ",
        stop_time_min=12.0,
        pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.0, b_conc=5.0, p_max_mpa=40.0, p_min_mpa=0.2),
        oven=OvenMethod(enabled=True, temp_c=30.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=270.0, sampling_hz=2.0)],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 5.0),
            GradientStep(7.00, "Pumps", "B.CONC", 45.0),
            GradientStep(9.50, "Pumps", "B.CONC", 5.0),
            GradientStep(12.00, "Controller", "Stop", 0.0),
        ],
        column=COLUMN_PRESETS["kalinka kek C18-AQ 150x4.6 (5um, Polar)"],
    ),
    "Polifenol-PhenylHexyl (280nm Gradyan)": MethodFile(
        name="Polifenol-PhenylHexyl",
        stop_time_min=14.0,
        pump=PumpMethod(mode="low_pressure_gradient", flow_ml_min=1.0, b_conc=18.0, p_max_mpa=40.0, p_min_mpa=0.5),
        oven=OvenMethod(enabled=True, temp_c=35.0),
        detectors=[DetectorMethod(detector_type="uwu-UV", wavelength_ch1_nm=280.0, sampling_hz=2.0)],
        time_program=[
            GradientStep(0.10, "Pumps", "B.CONC", 18.0),
            GradientStep(9.00, "Pumps", "B.CONC", 70.0),
            GradientStep(11.50, "Pumps", "B.CONC", 18.0),
            GradientStep(14.00, "Controller", "Stop", 0.0),
        ],
        column=COLUMN_PRESETS["kalinka kek Phenyl-Hexyl 150x4.6 (5um)"],
    ),
    "Şekerler-uwu-RI-NH2 (İzokratik %75 ACN)": MethodFile(
        name="Şekerler-uwu-RI-NH2",
        stop_time_min=14.0,
        pump=PumpMethod(mode="isocratic", flow_ml_min=1.0, b_conc=75.0, p_max_mpa=35.0, p_min_mpa=0.2),
        oven=OvenMethod(enabled=True, temp_c=35.0),
        detectors=[DetectorMethod(detector_type="uwu-RI", sampling_hz=2.0)],
        column=COLUMN_PRESETS["kalinka kek NH2 / HILIC 150x4.6 (5um)"],
    ),
}
