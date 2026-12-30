"""Gerçek cihaz CSV/TSV ve mzML TIC kromatogram içe aktarıcıları."""

from __future__ import annotations

import base64
import csv
import math
import struct
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

import numpy as np


def import_chromatogram_csv(
    path: str | Path,
    channel_name: str | None = None,
) -> dict[str, Any]:
    """İki veya çok sütunlu CSV/TSV kromatogram dosyasını standart run sözlüğüne dönüştürür.

    `# key: value` biçimindeki başlık yorumlarını metadata olarak okur; noktalı virgül,
    sekme veya virgül ayraçlarını otomatik tanır.
    """
    src = Path(path)
    text = src.read_text(encoding="utf-8-sig")
    meta: dict[str, str] = {}
    data_lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") or line.startswith(";"):
            clean = line.lstrip("#;").strip()
            if ":" in clean:
                k, v = clean.split(":", 1)
                meta[k.strip().lower()] = v.strip()
            continue
        data_lines.append(line)

    if not data_lines:
        raise ValueError(f"CSV içinde veri satırı bulunamadı: {src.name}")

    sample_block = "\n".join(data_lines[:8])
    delim = ","
    for cand in ("\t", ";", ","):
        if cand in data_lines[0]:
            delim = cand
            break
    try:
        dialect = csv.Sniffer().sniff(sample_block, delimiters=",;\t ")
        delim = dialect.delimiter
    except Exception:
        pass

    rows = list(csv.reader(data_lines, delimiter=delim))
    headers: list[str] = []
    start_idx = 0

    def _is_float(s: str) -> bool:
        try:
            v = float(s.replace(",", "."))
            return math.isfinite(v)
        except Exception:
            return False

    first = [c.strip() for c in rows[0] if c.strip() != ""]
    if len(first) >= 2 and not (_is_float(first[0]) and _is_float(first[1])):
        headers = [c.strip() for c in rows[0]]
        start_idx = 1

    times: list[float] = []
    cols: dict[int, list[float]] = {}
    for row in rows[start_idx:]:
        cells = [c.strip() for c in row]
        if len(cells) < 2:
            continue
        if not _is_float(cells[0]):
            continue
        t_val = float(cells[0].replace(",", "."))
        row_vals: dict[int, float] = {}
        ok = False
        for ci in range(1, len(cells)):
            if _is_float(cells[ci]):
                row_vals[ci] = float(cells[ci].replace(",", "."))
                ok = True
        if not ok:
            continue
        times.append(t_val)
        for ci, val in row_vals.items():
            cols.setdefault(ci, []).append(val)

    if len(times) < 3 or not cols:
        raise ValueError(f"Geçerli (zaman, sinyal) çiftleri okunamadı: {src.name}")

    t_arr = np.asarray(times, dtype=float)
    order = np.argsort(t_arr)
    t_arr = t_arr[order]

    channels: dict[str, np.ndarray] = {}
    for ci, vals in sorted(cols.items()):
        if len(vals) != len(times):
            continue
        lbl = (
            headers[ci]
            if ci < len(headers) and headers[ci]
            else (channel_name or (f"Imported Ch{ci}" if len(cols) > 1 else "Imported Ch1"))
        )
        if channel_name and len(cols) == 1:
            lbl = channel_name
        channels[lbl] = np.asarray(vals, dtype=float)[order]

    if not channels:
        raise ValueError(f"Kanal sütunları zaman vektörüyle eşleşmedi: {src.name}")

    active_ch = next(iter(channels.keys()))
    return {
        "run_id": meta.get("run_id", f"IMP_{src.stem}"),
        "sample_name": meta.get("sample", meta.get("sample_name", src.stem)),
        "sample_type": meta.get("type", meta.get("sample_type", "Unknown")),
        "vial": meta.get("vial", "IMP-1"),
        "mix_key": "",
        "conc_level": 1.0,
        "dilution_factor": float(meta.get("dilution", "1.0") or 1.0),
        "inj_vol_uL": float(meta.get("inj_vol", "10.0") or 10.0),
        "timestamp": meta.get("timestamp", ""),
        "active_channel": active_ch,
        "pressure_bar_mean": 0.0,
        "faults_snapshot": [],
        "time": t_arr,
        "channels": channels,
        "imported_source": str(src),
        "imported_meta": meta,
    }


def _decode_mzml_binary(
    b64_text: str,
    compressed: bool,
    dtype_str: str,
) -> np.ndarray:
    raw = base64.b64decode(b64_text.strip())
    if compressed:
        raw = zlib.decompress(raw)
    dt = np.float64 if dtype_str == "64" else np.float32
    return np.frombuffer(raw, dtype=dt).astype(float)


def import_mzml_tic(path: str | Path) -> dict[str, Any]:
    """Bir .mzML kütle spektrometresi dosyasından TIC kromatogramını çıkarır."""
    src = Path(path)
    times: list[float] = []
    tics: list[float] = []

    # 1) Pyteomics varsa doğrudan onu kullan
    try:
        from pyteomics import mzml  # type: ignore

        with mzml.read(str(src)) as reader:
            for spec in reader:
                scans = spec.get("scanList", {}).get("scan", [])
                rt = None
                if scans:
                    rt_val = scans[0].get("scan start time")
                    if rt_val is not None:
                        rt = float(rt_val)
                        # pyteomics unit_info may be second or minute
                        unit = getattr(rt_val, "unit_info", None)
                        if unit and "second" in str(unit).lower():
                            rt = rt / 60.0
                tic_val = spec.get("total ion current")
                if tic_val is None and "intensity array" in spec:
                    tic_val = float(np.sum(spec["intensity array"]))
                if rt is not None and tic_val is not None:
                    times.append(float(rt))
                    tics.append(float(tic_val))
    except Exception:
        times.clear()
        tics.clear()

    # 2) Pure-Python ElementTree fallback (pyteomics yoksa veya başarısızsa)
    if len(times) < 2:
        tree = ET.parse(str(src))
        root = tree.getroot()
        # Önce <chromatogram id="TIC"> veya <spectrum> tara
        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            if tag == "chromatogram" and "TIC" in str(elem.attrib.get("id", "")).upper():
                t_vec: np.ndarray | None = None
                i_vec: np.ndarray | None = None
                for bda in elem.iter():
                    if bda.tag.split("}")[-1] != "binaryDataArray":
                        continue
                    is_time = False
                    is_int = False
                    compressed = False
                    bits = "64"
                    b64 = ""
                    for child in bda:
                        ctag = child.tag.split("}")[-1]
                        if ctag == "cvParam":
                            name = child.attrib.get("name", "").lower()
                            if "time array" in name:
                                is_time = True
                            elif "intensity array" in name:
                                is_int = True
                            elif "zlib" in name:
                                compressed = True
                            elif "32-bit float" in name:
                                bits = "32"
                            elif "64-bit float" in name:
                                bits = "64"
                        elif ctag == "binary" and child.text:
                            b64 = child.text
                    if b64:
                        arr = _decode_mzml_binary(b64, compressed, bits)
                        if is_time:
                            t_vec = arr
                        elif is_int:
                            i_vec = arr
                if t_vec is not None and i_vec is not None and len(t_vec) == len(i_vec):
                    times = t_vec.tolist()
                    tics = i_vec.tolist()
                    break

        if len(times) < 2:
            for spec in root.iter():
                if spec.tag.split("}")[-1] != "spectrum":
                    continue
                rt_val: float | None = None
                tic_val: float | None = None
                for cv in spec.iter():
                    if cv.tag.split("}")[-1] != "cvParam":
                        continue
                    name = cv.attrib.get("name", "").lower()
                    val = cv.attrib.get("value", "")
                    if not val:
                        continue
                    if name == "scan start time":
                        rt_val = float(val)
                        if "second" in cv.attrib.get("unitName", "").lower():
                            rt_val /= 60.0
                    elif name == "total ion current":
                        tic_val = float(val)
                if rt_val is not None and tic_val is not None:
                    times.append(rt_val)
                    tics.append(tic_val)

    if len(times) < 2:
        raise ValueError(f"mzML dosyasından geçerli TIC kromatogramı çıkarılamadı: {src.name}")

    t_arr = np.asarray(times, dtype=float)
    y_arr = np.asarray(tics, dtype=float)
    order = np.argsort(t_arr)
    t_arr = t_arr[order]
    y_arr = y_arr[order]

    return {
        "run_id": f"MZML_{src.stem}",
        "sample_name": src.stem,
        "sample_type": "Unknown",
        "vial": "MS-1",
        "mix_key": "",
        "conc_level": 1.0,
        "dilution_factor": 1.0,
        "inj_vol_uL": 10.0,
        "timestamp": "",
        "active_channel": "MS TIC",
        "pressure_bar_mean": 0.0,
        "faults_snapshot": [],
        "time": t_arr,
        "channels": {"MS TIC": y_arr},
        "imported_source": str(src),
    }
