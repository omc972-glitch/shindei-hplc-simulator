"""Hazır analit karışımları ve Shindei kolon tanımları."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .models import ColumnSpec, VialSample


@dataclass(frozen=True)
class Analyte:
    """Kromatografi, UV/PDA, Floresans, RI ve MS dedektör parametrelerine sahip analit."""

    name: str
    formula: str
    monoisotopic_mass: float
    log_kw: float
    s_param: float
    delta_h_kj_mol: float
    pka: float | None
    charge_type: str  # "neutral" | "acid" | "base"
    uv_lambda_max_nm: float
    uv_sigma_nm: float
    epsilon_max: float  # mAU / (mg/L) ölçek katsayısı (10 mm yol)
    rf_ex_nm: float = 280.0
    rf_em_nm: float = 340.0
    rf_quantum_yield: float = 0.0
    ri_dn_dc: float = 0.14
    ms_adduct_pos: float | None = None
    ms_mrm_product_mz: float | None = None
    conc_mg_l: float = 10.0

    def __post_init__(self) -> None:
        if self.ms_adduct_pos is None:
            object.__setattr__(self, "ms_adduct_pos", round(self.monoisotopic_mass + 1.007276, 4))


SAMPLE_MIXES: dict[str, list[Analyte]] = {
    "QC Paraben (Koruyucu-MT)": [
        Analyte(
            name="Caffeine",
            formula="C8H10N4O2",
            monoisotopic_mass=194.0804,
            log_kw=1.20,
            s_param=2.9,
            delta_h_kj_mol=-10.5,
            pka=14.0,
            charge_type="neutral",
            uv_lambda_max_nm=272.0,
            uv_sigma_nm=18.0,
            epsilon_max=1.8,
            rf_ex_nm=272.0,
            rf_em_nm=340.0,
            rf_quantum_yield=0.02,
            ri_dn_dc=0.16,
            ms_adduct_pos=195.0877,
            ms_mrm_product_mz=138.0662,
            conc_mg_l=12.0,
        ),
        Analyte(
            name="Methylparaben",
            formula="C8H8O3",
            monoisotopic_mass=152.0473,
            log_kw=1.75,
            s_param=3.5,
            delta_h_kj_mol=-12.0,
            pka=8.3,
            charge_type="acid",
            uv_lambda_max_nm=254.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.4,
            rf_ex_nm=256.0,
            rf_em_nm=310.0,
            rf_quantum_yield=0.08,
            ri_dn_dc=0.15,
            ms_adduct_pos=153.0546,
            ms_mrm_product_mz=121.0284,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Ethylparaben",
            formula="C9H10O3",
            monoisotopic_mass=166.0630,
            log_kw=2.12,
            s_param=3.9,
            delta_h_kj_mol=-13.2,
            pka=8.3,
            charge_type="acid",
            uv_lambda_max_nm=255.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.3,
            rf_ex_nm=256.0,
            rf_em_nm=312.0,
            rf_quantum_yield=0.09,
            ri_dn_dc=0.15,
            ms_adduct_pos=167.0703,
            ms_mrm_product_mz=139.0390,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Propylparaben",
            formula="C10H12O3",
            monoisotopic_mass=180.0786,
            log_kw=2.48,
            s_param=4.3,
            delta_h_kj_mol=-14.5,
            pka=8.4,
            charge_type="acid",
            uv_lambda_max_nm=256.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.2,
            rf_ex_nm=256.0,
            rf_em_nm=314.0,
            rf_quantum_yield=0.10,
            ri_dn_dc=0.14,
            ms_adduct_pos=181.0859,
            ms_mrm_product_mz=139.0390,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Butylparaben",
            formula="C11H14O3",
            monoisotopic_mass=194.0943,
            log_kw=2.82,
            s_param=4.7,
            delta_h_kj_mol=-15.8,
            pka=8.4,
            charge_type="acid",
            uv_lambda_max_nm=256.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.1,
            rf_ex_nm=256.0,
            rf_em_nm=315.0,
            rf_quantum_yield=0.10,
            ri_dn_dc=0.14,
            ms_adduct_pos=195.1016,
            ms_mrm_product_mz=139.0390,
            conc_mg_l=15.0,
        ),
    ],
    "Analgesic QC Mix": [
        Analyte(
            name="Paracetamol",
            formula="C8H9NO2",
            monoisotopic_mass=151.0633,
            log_kw=0.95,
            s_param=2.5,
            delta_h_kj_mol=-9.5,
            pka=9.4,
            charge_type="acid",
            uv_lambda_max_nm=243.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.1,
            rf_quantum_yield=0.03,
            ri_dn_dc=0.16,
            ms_adduct_pos=152.0706,
            ms_mrm_product_mz=110.0600,
            conc_mg_l=20.0,
        ),
        Analyte(
            name="Caffeine",
            formula="C8H10N4O2",
            monoisotopic_mass=194.0804,
            log_kw=1.25,
            s_param=2.9,
            delta_h_kj_mol=-10.5,
            pka=14.0,
            charge_type="neutral",
            uv_lambda_max_nm=272.0,
            uv_sigma_nm=18.0,
            epsilon_max=1.8,
            rf_quantum_yield=0.02,
            ri_dn_dc=0.16,
            ms_adduct_pos=195.0877,
            ms_mrm_product_mz=138.0662,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Aspirin",
            formula="C9H8O4",
            monoisotopic_mass=180.0423,
            log_kw=1.80,
            s_param=3.4,
            delta_h_kj_mol=-11.5,
            pka=3.5,
            charge_type="acid",
            uv_lambda_max_nm=230.0,
            uv_sigma_nm=20.0,
            epsilon_max=1.6,
            rf_ex_nm=280.0,
            rf_em_nm=405.0,
            rf_quantum_yield=0.12,
            ri_dn_dc=0.15,
            ms_adduct_pos=181.0495,
            ms_mrm_product_mz=139.0390,
            conc_mg_l=18.0,
        ),
        Analyte(
            name="Ibuprofen",
            formula="C13H18O2",
            monoisotopic_mass=206.1307,
            log_kw=2.75,
            s_param=4.5,
            delta_h_kj_mol=-14.0,
            pka=4.9,
            charge_type="acid",
            uv_lambda_max_nm=222.0,
            uv_sigma_nm=15.0,
            epsilon_max=1.9,
            rf_ex_nm=260.0,
            rf_em_nm=290.0,
            rf_quantum_yield=0.18,
            ri_dn_dc=0.13,
            ms_adduct_pos=207.1380,
            ms_mrm_product_mz=161.1325,
            conc_mg_l=18.0,
        ),
    ],
    "Basic Pharma (Silanol Test)": [
        Analyte(
            name="Caffeine",
            formula="C8H10N4O2",
            monoisotopic_mass=194.0804,
            log_kw=1.20,
            s_param=2.9,
            delta_h_kj_mol=-10.5,
            pka=14.0,
            charge_type="neutral",
            uv_lambda_max_nm=272.0,
            uv_sigma_nm=18.0,
            epsilon_max=1.8,
            rf_quantum_yield=0.02,
            ms_adduct_pos=195.0877,
            ms_mrm_product_mz=138.0662,
            conc_mg_l=12.0,
        ),
        Analyte(
            name="Lidocaine",
            formula="C14H22N2O",
            monoisotopic_mass=234.1732,
            log_kw=1.95,
            s_param=3.6,
            delta_h_kj_mol=-12.5,
            pka=7.9,
            charge_type="base",
            uv_lambda_max_nm=230.0,
            uv_sigma_nm=17.0,
            epsilon_max=1.9,
            rf_quantum_yield=0.05,
            ms_adduct_pos=235.1805,
            ms_mrm_product_mz=86.0964,
            conc_mg_l=14.0,
        ),
        Analyte(
            name="Propranolol",
            formula="C16H21NO2",
            monoisotopic_mass=259.1572,
            log_kw=2.35,
            s_param=4.1,
            delta_h_kj_mol=-13.8,
            pka=9.4,
            charge_type="base",
            uv_lambda_max_nm=290.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.0,
            rf_ex_nm=290.0,
            rf_em_nm=340.0,
            rf_quantum_yield=0.72,
            ms_adduct_pos=260.1645,
            ms_mrm_product_mz=116.1070,
            conc_mg_l=14.0,
        ),
        Analyte(
            name="Amitriptyline",
            formula="C20H23N",
            monoisotopic_mass=277.1830,
            log_kw=2.80,
            s_param=4.6,
            delta_h_kj_mol=-15.0,
            pka=9.4,
            charge_type="base",
            uv_lambda_max_nm=239.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.2,
            rf_ex_nm=240.0,
            rf_em_nm=355.0,
            rf_quantum_yield=0.14,
            ms_adduct_pos=278.1903,
            ms_mrm_product_mz=233.1325,
            conc_mg_l=14.0,
        ),
    ],
    "NSAID Ağrı Kesici Paneli": [
        Analyte(
            name="Paracetamol",
            formula="C8H9NO2",
            monoisotopic_mass=151.0633,
            log_kw=0.95,
            s_param=2.5,
            delta_h_kj_mol=-9.5,
            pka=9.4,
            charge_type="acid",
            uv_lambda_max_nm=243.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.1,
            rf_quantum_yield=0.03,
            ri_dn_dc=0.16,
            ms_adduct_pos=152.0706,
            ms_mrm_product_mz=110.0600,
            conc_mg_l=16.0,
        ),
        Analyte(
            name="Naproxen",
            formula="C14H14O3",
            monoisotopic_mass=230.0943,
            log_kw=2.25,
            s_param=3.9,
            delta_h_kj_mol=-13.0,
            pka=4.2,
            charge_type="acid",
            uv_lambda_max_nm=232.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.5,
            rf_ex_nm=270.0,
            rf_em_nm=355.0,
            rf_quantum_yield=0.42,
            ri_dn_dc=0.15,
            ms_adduct_pos=231.1016,
            ms_mrm_product_mz=185.0961,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Ibuprofen",
            formula="C13H18O2",
            monoisotopic_mass=206.1307,
            log_kw=2.75,
            s_param=4.5,
            delta_h_kj_mol=-14.0,
            pka=4.9,
            charge_type="acid",
            uv_lambda_max_nm=222.0,
            uv_sigma_nm=15.0,
            epsilon_max=1.9,
            rf_ex_nm=260.0,
            rf_em_nm=290.0,
            rf_quantum_yield=0.18,
            ri_dn_dc=0.13,
            ms_adduct_pos=207.1380,
            ms_mrm_product_mz=161.1325,
            conc_mg_l=18.0,
        ),
        Analyte(
            name="Diclofenac",
            formula="C14H11Cl2NO2",
            monoisotopic_mass=295.0167,
            log_kw=3.10,
            s_param=4.8,
            delta_h_kj_mol=-15.5,
            pka=4.0,
            charge_type="acid",
            uv_lambda_max_nm=276.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.3,
            rf_quantum_yield=0.05,
            ri_dn_dc=0.15,
            ms_adduct_pos=296.0240,
            ms_mrm_product_mz=215.0260,
            conc_mg_l=12.0,
        ),
    ],
    "Suda Çözünen Vitaminler (C, B6, B2)": [
        Analyte(
            name="Ascorbic Acid (Vit C)",
            formula="C6H8O6",
            monoisotopic_mass=176.0321,
            log_kw=0.48,
            s_param=1.8,
            delta_h_kj_mol=-8.0,
            pka=4.2,
            charge_type="acid",
            uv_lambda_max_nm=265.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.0,
            rf_quantum_yield=0.01,
            ri_dn_dc=0.15,
            conc_mg_l=20.0,
        ),
        Analyte(
            name="Pyridoxine (Vit B6)",
            formula="C8H11NO3",
            monoisotopic_mass=169.0739,
            log_kw=0.88,
            s_param=2.3,
            delta_h_kj_mol=-9.2,
            pka=5.0,
            charge_type="base",
            uv_lambda_max_nm=290.0,
            uv_sigma_nm=17.0,
            epsilon_max=1.8,
            rf_ex_nm=290.0,
            rf_em_nm=395.0,
            rf_quantum_yield=0.25,
            ri_dn_dc=0.15,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Caffeine",
            formula="C8H10N4O2",
            monoisotopic_mass=194.0804,
            log_kw=1.20,
            s_param=2.9,
            delta_h_kj_mol=-10.5,
            pka=14.0,
            charge_type="neutral",
            uv_lambda_max_nm=272.0,
            uv_sigma_nm=18.0,
            epsilon_max=1.8,
            rf_quantum_yield=0.02,
            ri_dn_dc=0.16,
            ms_adduct_pos=195.0877,
            ms_mrm_product_mz=138.0662,
            conc_mg_l=12.0,
        ),
        Analyte(
            name="Riboflavin (Vit B2)",
            formula="C17H20N4O6",
            monoisotopic_mass=376.1383,
            log_kw=1.68,
            s_param=3.4,
            delta_h_kj_mol=-12.2,
            pka=10.2,
            charge_type="neutral",
            uv_lambda_max_nm=268.0,
            uv_sigma_nm=20.0,
            epsilon_max=2.4,
            rf_ex_nm=445.0,
            rf_em_nm=530.0,
            rf_quantum_yield=0.65,
            ri_dn_dc=0.15,
            conc_mg_l=10.0,
        ),
    ],
    "Gıda Koruyucu & Polifenol": [
        Analyte(
            name="Sorbic Acid",
            formula="C6H8O2",
            monoisotopic_mass=112.0524,
            log_kw=1.35,
            s_param=3.0,
            delta_h_kj_mol=-10.0,
            pka=4.76,
            charge_type="acid",
            uv_lambda_max_nm=254.0,
            uv_sigma_nm=16.0,
            epsilon_max=2.3,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Benzoic Acid",
            formula="C7H6O2",
            monoisotopic_mass=122.0368,
            log_kw=1.58,
            s_param=3.2,
            delta_h_kj_mol=-11.0,
            pka=4.20,
            charge_type="acid",
            uv_lambda_max_nm=230.0,
            uv_sigma_nm=17.0,
            epsilon_max=1.9,
            conc_mg_l=15.0,
        ),
        Analyte(
            name="Vanillin",
            formula="C8H8O3",
            monoisotopic_mass=152.0473,
            log_kw=1.82,
            s_param=3.5,
            delta_h_kj_mol=-11.8,
            pka=7.40,
            charge_type="acid",
            uv_lambda_max_nm=280.0,
            uv_sigma_nm=18.0,
            epsilon_max=2.2,
            conc_mg_l=14.0,
        ),
        Analyte(
            name="Ferulic Acid",
            formula="C10H10O4",
            monoisotopic_mass=194.0579,
            log_kw=2.18,
            s_param=3.9,
            delta_h_kj_mol=-13.0,
            pka=4.50,
            charge_type="acid",
            uv_lambda_max_nm=322.0,
            uv_sigma_nm=20.0,
            epsilon_max=2.4,
            conc_mg_l=12.0,
        ),
        Analyte(
            name="Quercetin",
            formula="C15H10O7",
            monoisotopic_mass=302.0427,
            log_kw=2.62,
            s_param=4.4,
            delta_h_kj_mol=-14.5,
            pka=7.10,
            charge_type="acid",
            uv_lambda_max_nm=370.0,
            uv_sigma_nm=22.0,
            epsilon_max=2.1,
            conc_mg_l=12.0,
        ),
    ],
    "Şeker Profili (RID / HILIC)": [
        Analyte(
            name="Fructose",
            formula="C6H12O6",
            monoisotopic_mass=180.0634,
            log_kw=0.35,
            s_param=1.5,
            delta_h_kj_mol=-7.5,
            pka=12.0,
            charge_type="neutral",
            uv_lambda_max_nm=195.0,
            uv_sigma_nm=10.0,
            epsilon_max=0.25,
            ri_dn_dc=0.145,
            conc_mg_l=250.0,
        ),
        Analyte(
            name="Glucose",
            formula="C6H12O6",
            monoisotopic_mass=180.0634,
            log_kw=0.10,
            s_param=1.4,
            delta_h_kj_mol=-7.8,
            pka=12.3,
            charge_type="neutral",
            uv_lambda_max_nm=195.0,
            uv_sigma_nm=10.0,
            epsilon_max=0.25,
            ri_dn_dc=0.147,
            conc_mg_l=250.0,
        ),
        Analyte(
            name="Sucrose",
            formula="C12H22O11",
            monoisotopic_mass=342.1162,
            log_kw=-0.25,
            s_param=1.3,
            delta_h_kj_mol=-8.4,
            pka=12.6,
            charge_type="neutral",
            uv_lambda_max_nm=195.0,
            uv_sigma_nm=10.0,
            epsilon_max=0.25,
            ri_dn_dc=0.149,
            conc_mg_l=250.0,
        ),
        Analyte(
            name="Maltose",
            formula="C12H22O11",
            monoisotopic_mass=342.1162,
            log_kw=-0.55,
            s_param=1.2,
            delta_h_kj_mol=-8.8,
            pka=12.0,
            charge_type="neutral",
            uv_lambda_max_nm=195.0,
            uv_sigma_nm=10.0,
            epsilon_max=0.25,
            ri_dn_dc=0.148,
            conc_mg_l=250.0,
        ),
    ],
}

ANALYTE_LIBRARY: dict[str, Analyte] = {
    an.name: an for mix in SAMPLE_MIXES.values() for an in mix
}
ANALYTE_LIBRARY["Atenolol"] = Analyte(
    name="Atenolol",
    formula="C14H22N2O3",
    monoisotopic_mass=266.1630,
    log_kw=0.72,
    s_param=2.4,
    delta_h_kj_mol=-9.5,
    pka=9.6,
    charge_type="base",
    uv_lambda_max_nm=226.0,
    uv_sigma_nm=16.0,
    epsilon_max=1.8,
    rf_ex_nm=228.0,
    rf_em_nm=300.0,
    rf_quantum_yield=0.22,
    ms_adduct_pos=267.1703,
    ms_mrm_product_mz=145.0648,
    conc_mg_l=14.0,
)
ANALYTE_LIBRARY["Metformin"] = Analyte(
    name="Metformin",
    formula="C4H11N5",
    monoisotopic_mass=129.1014,
    log_kw=0.35,
    s_param=1.9,
    delta_h_kj_mol=-8.0,
    pka=12.4,
    charge_type="base",
    uv_lambda_max_nm=234.0,
    uv_sigma_nm=15.0,
    epsilon_max=2.1,
    ms_adduct_pos=130.1087,
    ms_mrm_product_mz=71.0604,
    conc_mg_l=15.0,
)

COLUMN_PRESETS: dict[str, ColumnSpec] = {
    "kalinka C18 150x4.6 (5um, Type B)": ColumnSpec(
        name="kalinka C18 150x4.6 (5um, Type B)",
        length_mm=150.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="C18",
        silica_type="B",
        porosity=0.68,
        max_pressure_mpa=40.0,
    ),
    "kalinka C18 250x4.6 (5um, Type A)": ColumnSpec(
        name="kalinka C18 250x4.6 (5um, Type A)",
        length_mm=250.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="C18",
        silica_type="A",
        porosity=0.68,
        max_pressure_mpa=40.0,
    ),
    "kalinka kek 100x3.0 (2.2um, 60 MPa)": ColumnSpec(
        name="kalinka kek 100x3.0 (2.2um, 60 MPa)",
        length_mm=100.0,
        id_mm=3.0,
        particle_um=2.2,
        pore_a=80.0,
        stationary_phase="C18",
        silica_type="B",
        porosity=0.66,
        max_pressure_mpa=60.0,
    ),
    "kalinka Micro 150x2.0 (3um)": ColumnSpec(
        name="kalinka Micro 150x2.0 (3um)",
        length_mm=150.0,
        id_mm=2.0,
        particle_um=3.0,
        pore_a=100.0,
        stationary_phase="C18",
        silica_type="B",
        porosity=0.67,
        max_pressure_mpa=44.0,
    ),
    "kalinka kek SP-C18 100x4.6 (2.7um, Core-Shell)": ColumnSpec(
        name="kalinka kek SP-C18 100x4.6 (2.7um, Core-Shell)",
        length_mm=100.0,
        id_mm=4.6,
        particle_um=2.7,
        pore_a=90.0,
        stationary_phase="C18",
        silica_type="B",
        porosity=0.63,
        max_pressure_mpa=45.0,
        particle_type="SPP",
        ph_min=2.0,
        ph_max=9.0,
    ),
    "kalinka kek C8 100x4.6 (2.7um, Core-Shell)": ColumnSpec(
        name="kalinka kek C8 100x4.6 (2.7um, Core-Shell)",
        length_mm=100.0,
        id_mm=4.6,
        particle_um=2.7,
        pore_a=90.0,
        stationary_phase="C8",
        silica_type="B",
        porosity=0.63,
        max_pressure_mpa=45.0,
        particle_type="SPP",
        ph_min=2.0,
        ph_max=9.0,
    ),
    "kalinka kek C8 150x4.6 (5um, Type B)": ColumnSpec(
        name="kalinka kek C8 150x4.6 (5um, Type B)",
        length_mm=150.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="C8",
        silica_type="B",
        porosity=0.68,
        max_pressure_mpa=40.0,
        particle_type="FPP",
        ph_min=2.0,
        ph_max=8.0,
    ),
    "kalinka kek Phenyl-Hexyl 150x4.6 (5um)": ColumnSpec(
        name="kalinka kek Phenyl-Hexyl 150x4.6 (5um)",
        length_mm=150.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="Phenyl-Hexyl",
        silica_type="B",
        porosity=0.68,
        max_pressure_mpa=40.0,
        particle_type="FPP",
        ph_min=1.0,
        ph_max=10.0,
    ),
    "kalinka kek PFPP 100x3.0 (2.7um, PFP)": ColumnSpec(
        name="kalinka kek PFPP 100x3.0 (2.7um, PFP)",
        length_mm=100.0,
        id_mm=3.0,
        particle_um=2.7,
        pore_a=90.0,
        stationary_phase="PFP",
        silica_type="B",
        porosity=0.63,
        max_pressure_mpa=60.0,
        particle_type="SPP",
        ph_min=2.0,
        ph_max=8.0,
    ),
    "kalinka kek C18-AQ 150x4.6 (5um, Polar)": ColumnSpec(
        name="kalinka kek C18-AQ 150x4.6 (5um, Polar)",
        length_mm=150.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="C18-AQ",
        silica_type="B",
        porosity=0.68,
        max_pressure_mpa=40.0,
        particle_type="FPP",
        ph_min=1.5,
        ph_max=9.5,
    ),
    "kalinka kek C18 50x2.1 (1.9um, UHPLC 100 MPa)": ColumnSpec(
        name="kalinka kek C18 50x2.1 (1.9um, UHPLC 100 MPa)",
        length_mm=50.0,
        id_mm=2.1,
        particle_um=1.9,
        pore_a=100.0,
        stationary_phase="C18",
        silica_type="B",
        porosity=0.66,
        max_pressure_mpa=100.0,
        particle_type="FPP",
        ph_min=1.0,
        ph_max=10.0,
    ),
    "kalinka kek NH2 / HILIC 150x4.6 (5um)": ColumnSpec(
        name="kalinka kek NH2 / HILIC 150x4.6 (5um)",
        length_mm=150.0,
        id_mm=4.6,
        particle_um=5.0,
        pore_a=100.0,
        stationary_phase="HILIC",
        silica_type="B",
        porosity=0.68,
        max_pressure_mpa=35.0,
        particle_type="FPP",
        ph_min=2.0,
        ph_max=9.0,
    ),
}


_BUILTIN_ANALYTES: frozenset[str] = frozenset(ANALYTE_LIBRARY.keys())
_BUILTIN_MIXES: frozenset[str] = frozenset(SAMPLE_MIXES.keys())
_BUILTIN_COLUMNS: frozenset[str] = frozenset(COLUMN_PRESETS.keys())


def _validate_analyte(an: Analyte) -> None:
    if not an.name.strip():
        raise ValueError("Analit adı boş olamaz.")
    for fld in ("monoisotopic_mass", "log_kw", "s_param", "delta_h_kj_mol", "uv_lambda_max_nm", "uv_sigma_nm", "epsilon_max", "conc_mg_l"):
        val = getattr(an, fld)
        if not math.isfinite(float(val)):
            raise ValueError(f"Analit parametresi sonlu sayı olmalıdır ({an.name}.{fld}).")
    if an.monoisotopic_mass <= 0.0:
        raise ValueError("Analit moleküler kütlesi 0'dan büyük olmalıdır.")
    if not (0.0 <= an.conc_mg_l <= 1e7):
        raise ValueError("Analit stok konsantrasyonu 0–1e7 mg/L aralığında olmalıdır.")


def register_custom_analyte(analyte: Analyte) -> Analyte:
    """Özel analiti kütüphaneye kaydeder ve döner (yerleşik standartları korur)."""
    _validate_analyte(analyte)
    if analyte.name in _BUILTIN_ANALYTES:
        raise ValueError(f"Yerleşik referans analit üzerine yazılamaz: {analyte.name}")
    ANALYTE_LIBRARY[analyte.name] = analyte
    return analyte


def register_custom_mix(mix_name: str, analytes: list[Analyte]) -> list[Analyte]:
    """Yeni bir özel analit karışımını `SAMPLE_MIXES` içine kaydeder (yerleşik karışımları korur)."""
    clean_name = mix_name.strip()
    if not clean_name:
        raise ValueError("Karışım adı boş olamaz.")
    if clean_name in _BUILTIN_MIXES:
        raise ValueError(f"Yerleşik referans karışım üzerine yazılamaz: {clean_name}")
    if not analytes:
        raise ValueError("Karışımda en az bir analit bulunmalıdır.")
    for an in analytes:
        _validate_analyte(an)
        ANALYTE_LIBRARY.setdefault(an.name, an)
    SAMPLE_MIXES[clean_name] = list(analytes)
    return SAMPLE_MIXES[clean_name]


def register_custom_column(col: ColumnSpec) -> ColumnSpec:
    """Kullanıcı tanımlı özel kolonu doğrulayarak repertuvara ekler (yerleşik kolonları korur)."""
    col.validate()
    clean_name = col.name.strip()
    if not clean_name:
        raise ValueError("Kolon adı boş olamaz.")
    if clean_name in _BUILTIN_COLUMNS:
        raise ValueError(f"Yerleşik referans kolon üzerine yazılamaz: {clean_name}")
    COLUMN_PRESETS[clean_name] = col
    return col


def compute_gravimetric_conc_mg_l(
    mass_mg: float, flask_ml: float, aliquot_ml: float = 1.0, final_ml: float = 1.0
) -> tuple[float, float]:
    """Gravimetrik tartım (mg) ve seyreltmeden stok konsantrasyon (mg/L) ile DF döner."""
    if mass_mg <= 0.0 or flask_ml <= 0.0 or aliquot_ml <= 0.0 or final_ml <= 0.0:
        raise ValueError("Tartım ve hacim değerleri 0'dan büyük olmalıdır.")
    stock_mg_l = (mass_mg / flask_ml) * 1000.0
    df = final_ml / aliquot_ml
    return (round(stock_mg_l, 4), round(df, 4))


def build_calibration_rack(
    mix_name: str,
    levels_pct: list[float] | None = None,
    include_blind: bool = True,
    blind_true_pct: float = 96.0,
) -> list[VialSample]:
    """Seçilen karışım için Blank + Kalibrasyon Standartları + Numune vial tepsisi üretir."""
    lvls = levels_pct or [25.0, 50.0, 100.0, 150.0]
    vials: list[VialSample] = [
        VialSample(1, "Çözücü Blank", "Blank", level_num=0, scale_factor=0.0, mix_name=mix_name)
    ]
    next_v = 2
    for idx, pct in enumerate(lvls, start=1):
        vials.append(
            VialSample(
                next_v,
                f"Std-L{idx} ({pct:.0f}%)",
                "Standard",
                level_num=idx,
                scale_factor=round(pct / 100.0, 4),
                mix_name=mix_name,
            )
        )
        next_v += 1
    vials.append(
        VialSample(
            next_v,
            f"Numune-1 ({mix_name.split('(')[0].strip()})",
            "Unknown",
            level_num=0,
            dilution_factor=1.0,
            scale_factor=1.0,
            mix_name=mix_name,
        )
    )
    if include_blind:
        next_v += 1
        vials.append(
            VialSample(
                next_v,
                "Bilinmeyen QC Numunesi",
                "Unknown",
                level_num=0,
                dilution_factor=1.0,
                scale_factor=round(blind_true_pct / 100.0, 4),
                mix_name=mix_name,
                is_blind_unknown=True,
                true_assay_pct=round(blind_true_pct, 2),
            )
        )
    return vials


def resolve_vial_analytes(vial: VialSample) -> list[Analyte]:
    """Vial tanımına göre enjekte edilen analit konsantrasyonlarını (mg/L) döner."""
    if vial.sample_type == "Blank" or vial.vial_num == -1:
        return []
    base_list = SAMPLE_MIXES.get(vial.mix_name, SAMPLE_MIXES["QC Paraben (Koruyucu-MT)"])
    df = max(1e-6, vial.dilution_factor) if vial.sample_type == "Unknown" else 1.0
    resolved: list[Analyte] = []
    for an in base_list:
        stock_c = vial.custom_concentrations.get(an.name, an.conc_mg_l * vial.scale_factor)
        inj_c = max(0.0, stock_c / df)
        resolved.append(replace(an, conc_mg_l=round(inj_c, 6)))
    return resolved


def default_qc_vial_rack() -> list[VialSample]:
    """Eğitim ve QC kalibrasyon iş akışı için hazır 8 viallik tepsi."""
    return [
        VialSample(1, "Çözücü Blank", "Blank", level_num=0, scale_factor=0.0),
        VialSample(2, "Std-L1 (25%)", "Standard", level_num=1, scale_factor=0.25),
        VialSample(3, "Std-L2 (50%)", "Standard", level_num=2, scale_factor=0.50),
        VialSample(4, "Std-L3 (100%)", "Standard", level_num=3, scale_factor=1.00),
        VialSample(5, "Std-L4 (150%)", "Standard", level_num=4, scale_factor=1.50),
        VialSample(6, "125mg-Numune-1", "Unknown", level_num=0, dilution_factor=1.0, scale_factor=1.00),
        VialSample(7, "250mg-Numune-2 (DF=2)", "Unknown", level_num=0, dilution_factor=2.0, scale_factor=2.00),
        VialSample(
            8,
            "Bilinmeyen QC Numunesi",
            "Unknown",
            level_num=0,
            dilution_factor=1.0,
            scale_factor=0.94,
            is_blind_unknown=True,
            true_assay_pct=94.0,
        ),
    ]
