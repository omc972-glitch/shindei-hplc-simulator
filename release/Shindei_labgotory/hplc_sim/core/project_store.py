"""Proje kalıcılığı (.labproj.json) ve 21 CFR Part 11 elektronik imza altyapısı."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .chemistry_db import (
    ANALYTE_LIBRARY,
    COLUMN_PRESETS,
    SAMPLE_MIXES,
    Analyte,
    register_custom_analyte,
    register_custom_column,
    register_custom_mix,
)
from .models import BatchFile, ColumnSpec, MethodFile


def _canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass(frozen=True)
class ElectronicSignature:
    """21 CFR Part 11 uyumlu SHA-256 elektronik imza kaydı."""

    operator: str
    role: str
    reason: str
    timestamp_utc: str
    content_hash: str
    signature_hash: str
    record_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ElectronicSignature":
        return cls(
            operator=str(data.get("operator", "")),
            role=str(data.get("role", "Analist")),
            reason=str(data.get("reason", "Onay")),
            timestamp_utc=str(data.get("timestamp_utc", "")),
            content_hash=str(data.get("content_hash", "")),
            signature_hash=str(data.get("signature_hash", "")),
            record_id=str(data.get("record_id", "")),
        )


def compute_content_hash(payload: dict[str, Any]) -> str:
    """İçerik sözlüğünün kanonik SHA-256 özetini hesaplar."""
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def sign_content(
    payload: dict[str, Any],
    operator: str,
    role: str,
    reason: str,
    record_id: str = "",
) -> ElectronicSignature:
    """Verilen içerik sözlüğünü operatör kimliği, rol ve gerekçe ile SHA-256 imzalar."""
    clean_op = (operator or "").strip()
    if not clean_op:
        raise ValueError("Elektronik imza için geçerli bir operatör adı gerekli.")
    clean_role = (role or "Analist").strip() or "Analist"
    clean_reason = (reason or "Analiz Onayı").strip() or "Analiz Onayı"
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    c_hash = compute_content_hash(payload)
    sig_input = f"{c_hash}|{clean_op}|{clean_role}|{clean_reason}|{ts}|{record_id}"
    s_hash = hashlib.sha256(sig_input.encode("utf-8")).hexdigest()
    return ElectronicSignature(
        operator=clean_op,
        role=clean_role,
        reason=clean_reason,
        timestamp_utc=ts,
        content_hash=c_hash,
        signature_hash=s_hash,
        record_id=str(record_id or ""),
    )


def verify_signature(sig: ElectronicSignature, payload: dict[str, Any]) -> bool:
    """İmzalanan içerik veya imza meta verisi değiştirildiyse False döner."""
    c_hash = compute_content_hash(payload)
    if c_hash != sig.content_hash:
        return False
    sig_input = (
        f"{c_hash}|{sig.operator}|{sig.role}|{sig.reason}|{sig.timestamp_utc}|{sig.record_id}"
    )
    expected = hashlib.sha256(sig_input.encode("utf-8")).hexdigest()
    return expected == sig.signature_hash


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return obj


def _serialize_analyte(a: Analyte) -> dict[str, Any]:
    return {
        "name": a.name,
        "formula": a.formula,
        "monoisotopic_mass": float(a.monoisotopic_mass),
        "log_kw": float(a.log_kw),
        "s_param": float(a.s_param),
        "delta_h_kj_mol": float(a.delta_h_kj_mol),
        "pka": None if a.pka is None else float(a.pka),
        "charge_type": a.charge_type,
        "uv_lambda_max_nm": float(a.uv_lambda_max_nm),
        "uv_sigma_nm": float(a.uv_sigma_nm),
        "epsilon_max": float(a.epsilon_max),
        "rf_ex_nm": float(a.rf_ex_nm),
        "rf_em_nm": float(a.rf_em_nm),
        "rf_quantum_yield": float(a.rf_quantum_yield),
        "ri_dn_dc": float(a.ri_dn_dc),
        "ms_adduct_pos": None if a.ms_adduct_pos is None else float(a.ms_adduct_pos),
        "ms_mrm_product_mz": None if a.ms_mrm_product_mz is None else float(a.ms_mrm_product_mz),
        "conc_mg_l": float(a.conc_mg_l),
    }


def _serialize_run(run: dict[str, Any]) -> dict[str, Any]:
    """Tamamlanmış koşu kaydını kompakt .labproj.json formatına serileştirir."""
    out: dict[str, Any] = {
        "run_id": str(run.get("run_id", "")),
        "sample_name": str(run.get("sample_name", "")),
        "sample_type": str(run.get("sample_type", "Unknown")),
        "vial": str(run.get("vial", "")),
        "mix_key": str(run.get("mix_key", "")),
        "conc_level": float(run.get("conc_level", 1.0)),
        "dilution_factor": float(run.get("dilution_factor", 1.0)),
        "inj_vol_uL": float(run.get("inj_vol_uL", 10.0)),
        "timestamp": str(run.get("timestamp", "")),
        "active_channel": str(run.get("active_channel", "PDA Ch1")),
        "pressure_bar_mean": float(run.get("pressure_bar_mean", 0.0)),
        "faults_snapshot": list(run.get("faults_snapshot", [])),
        "time": _json_safe(run.get("time", [])),
        "channels": _json_safe(run.get("channels", {})),
    }
    if "nominal_concs" in run and isinstance(run["nominal_concs"], dict):
        out["nominal_concs"] = _json_safe(run["nominal_concs"])
    if "method_dict" in run and isinstance(run["method_dict"], dict):
        out["method_dict"] = _json_safe(run["method_dict"])
    elif isinstance(run.get("method"), MethodFile):
        out["method_dict"] = run["method"].to_dict()

    # PDA 3D matrisi büyükse makul çözünürlüğe seyreltilmiş haliyle sakla
    pda_time = run.get("pda_time")
    pda_wl = run.get("pda_wl")
    pda_mat = run.get("pda_matrix")
    if pda_time is not None and pda_wl is not None and pda_mat is not None:
        arr = np.asarray(pda_mat, dtype=float)
        if arr.ndim == 2 and arr.shape[0] > 0 and arr.shape[1] > 0:
            step_t = max(1, arr.shape[0] // 240)
            step_w = max(1, arr.shape[1] // 80)
            t_sub = np.asarray(pda_time, dtype=float)[::step_t]
            w_sub = np.asarray(pda_wl, dtype=float)[::step_w]
            m_sub = arr[::step_t, ::step_w]
            out["pda_time"] = np.round(t_sub, 4).tolist()
            out["pda_wl"] = np.round(w_sub, 2).tolist()
            out["pda_matrix"] = np.round(m_sub, 3).tolist()
    return out


def _deserialize_run(raw: dict[str, Any]) -> dict[str, Any]:
    out = dict(raw)
    out["time"] = np.asarray(raw.get("time", []), dtype=float)
    ch_raw = raw.get("channels", {}) or {}
    out["channels"] = {
        str(k): np.asarray(v, dtype=float)
        for k, v in ch_raw.items()
        if isinstance(v, (list, tuple, np.ndarray))
    }
    if "pda_matrix" in raw and "pda_time" in raw and "pda_wl" in raw:
        out["pda_time"] = np.asarray(raw["pda_time"], dtype=float)
        out["pda_wl"] = np.asarray(raw["pda_wl"], dtype=float)
        out["pda_matrix"] = np.asarray(raw["pda_matrix"], dtype=float)
    if "method_dict" in raw and isinstance(raw["method_dict"], dict):
        out["method"] = MethodFile.from_dict(raw["method_dict"])
    return out


def save_lab_project(
    path: str | Path,
    method: MethodFile,
    batch: BatchFile,
    runs: list[dict[str, Any]] | None = None,
    signatures: list[ElectronicSignature] | None = None,
    operator: str = "Admin",
    role: str = "Admin",
    extra_meta: dict[str, Any] | None = None,
) -> Path:
    """Tüm metodu, sekansı, koşuları, özel kütüphane öğelerini ve e-imzaları .labproj.json olarak kaydeder."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    custom_analytes = {
        k: _serialize_analyte(v)
        for k, v in ANALYTE_LIBRARY.items()
        if hasattr(v, "name")
    }
    custom_columns = {
        k: asdict(v)
        for k, v in COLUMN_PRESETS.items()
        if isinstance(v, ColumnSpec)
    }
    custom_mixes = {
        k: [_serialize_analyte(an) for an in v]
        for k, v in SAMPLE_MIXES.items()
        if isinstance(v, list)
    }

    payload: dict[str, Any] = {
        "schema": "shindei.labproj.v1",
        "saved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "operator": str(operator or "Admin"),
        "role": str(role or "Admin"),
        "method": method.to_dict(),
        "batch": batch.to_dict(),
        "custom_analytes": custom_analytes,
        "custom_columns": custom_columns,
        "custom_mixes": custom_mixes,
        "runs": [_serialize_run(r) for r in (runs or [])],
        "signatures": [
            s.to_dict() if isinstance(s, ElectronicSignature) else dict(s)
            for s in (signatures or [])
        ],
        "extra_meta": _json_safe(extra_meta or {}),
    }
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return target


def load_lab_project(
    path: str | Path,
    register_library: bool = True,
) -> dict[str, Any]:
    """Bir .labproj.json proje dosyasını okur, doğrular ve yapıları geri yükler."""
    src = Path(path)
    raw = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Geçersiz proje dosyası biçimi (JSON nesnesi bekleniyor).")
    schema = str(raw.get("schema", ""))
    if not schema.startswith("shindei.labproj"):
        raise ValueError(f"Desteklenmeyen proje şeması: {schema!r}")

    if register_library:
        for key, a_dict in (raw.get("custom_analytes") or {}).items():
            if key not in ANALYTE_LIBRARY and isinstance(a_dict, dict):
                try:
                    register_custom_analyte(Analyte(**a_dict))
                except Exception:
                    pass
        for key, c_dict in (raw.get("custom_columns") or {}).items():
            if key not in COLUMN_PRESETS and isinstance(c_dict, dict):
                try:
                    register_custom_column(ColumnSpec.from_dict(c_dict))
                except Exception:
                    pass
        for key, m_list in (raw.get("custom_mixes") or {}).items():
            if key not in SAMPLE_MIXES and isinstance(m_list, list):
                try:
                    analytes = [Analyte(**d) for d in m_list if isinstance(d, dict)]
                    if analytes:
                        register_custom_mix(str(key), analytes)
                except Exception:
                    pass

    method = MethodFile.from_dict(raw.get("method") or {})
    batch = BatchFile.from_dict(raw.get("batch") or {})
    runs = [_deserialize_run(r) for r in (raw.get("runs") or []) if isinstance(r, dict)]
    signatures = [
        ElectronicSignature.from_dict(s)
        for s in (raw.get("signatures") or [])
        if isinstance(s, dict)
    ]

    return {
        "schema": schema,
        "saved_utc": str(raw.get("saved_utc", "")),
        "operator": str(raw.get("operator", "Admin")),
        "role": str(raw.get("role", "Admin")),
        "method": method,
        "batch": batch,
        "runs": runs,
        "signatures": signatures,
        "extra_meta": raw.get("extra_meta") or {},
    }
