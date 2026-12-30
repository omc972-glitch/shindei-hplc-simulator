"""labgotory Analysis Report HTML/PDF (QPdfWriter) ve CSV pik tablosu dışa aktarma."""

from __future__ import annotations

import csv
import html
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .calibration import CalibrationCurve, QuantifiedPeak, ReplicateStats
from .integrator import IntegrationResult


def _build_signatures_html(signatures: list[Any] | None, esc: Any) -> list[str]:
    """21 CFR Part 11 elektronik imza tablosu HTML parçası üretir."""
    if not signatures:
        return []
    rows: list[str] = []
    for s in signatures:
        if isinstance(s, dict):
            op = s.get("operator", "-")
            role = s.get("role", "-")
            reason = s.get("reason", "-")
            ts = s.get("timestamp_utc", "-")
            sh = str(s.get("signature_hash", "-"))[:16]
        else:
            op = getattr(s, "operator", "-")
            role = getattr(s, "role", "-")
            reason = getattr(s, "reason", "-")
            ts = getattr(s, "timestamp_utc", "-")
            sh = str(getattr(s, "signature_hash", "-"))[:16]
        rows.append(
            f"<tr><td>{esc(str(op))}</td><td>{esc(str(role))}</td>"
            f"<td>{esc(str(reason))}</td><td>{esc(str(ts))}</td>"
            f"<td><code>{esc(sh)}...</code></td></tr>"
        )
    return [
        "<h3>Elektronik İmzalar (21 CFR Part 11)</h3>",
        "<table><tr><th>Operatör</th><th>Rol</th><th>Gerekçe</th><th>Zaman (UTC)</th><th>SHA-256 Özet</th></tr>",
        *rows,
        "</table>",
    ]


def build_analysis_report_html(
    run_meta: dict[str, Any],
    integration: IntegrationResult,
    curves: dict[str, CalibrationCurve] | None = None,
    quantified: list[QuantifiedPeak] | None = None,
    repeatability: list[ReplicateStats] | None = None,
    audit_logs: list[str] | None = None,
    signatures: list[Any] | None = None,
) -> str:
    """Shindei labgotory tarzı HTML analiz raporu üretir."""
    esc = html.escape
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    rows_peaks = []
    for pk in integration.peaks:
        sst = pk.sst
        rs_s = f"{sst.resolution_rs:.2f}" if (sst and sst.resolution_rs is not None) else "-"
        as_s = f"{sst.symmetry_as:.2f}" if sst else "-"
        n_s = f"{sst.plates_n:.0f}" if sst else "-"
        sn_s = f"{sst.signal_to_noise:.1f}" if sst else "-"
        rows_peaks.append(
            f"<tr><td>{pk.peak_id}</td><td>{esc(pk.matched_analyte or 'Unknown')}</td>"
            f"<td>{pk.t_apex_min:.3f}</td><td>{pk.area:.2f}</td><td>{pk.area_pct:.2f}%</td>"
            f"<td>{pk.height:.3f}</td><td>{esc(pk.split_type)}</td>"
            f"<td>{n_s}</td><td>{rs_s}</td><td>{as_s}</td><td>{sn_s}</td></tr>"
        )

    quant_html = ""
    if quantified:
        q_rows = []
        for q in quantified:
            assay_s = f"{q.assay_pct:.2f}%" if q.assay_pct is not None else "-"
            nom_s = f"{q.nominal_conc_mg_l:.2f}" if q.nominal_conc_mg_l is not None else "-"
            q_rows.append(
                f"<tr><td>{esc(q.analyte)}</td><td>{q.t_r_min:.3f}</td><td>{q.area:.2f}</td>"
                f"<td>{q.injected_conc_mg_l:.3f}</td><td>{q.dilution_factor:.2f}</td>"
                f"<td><b>{q.final_conc_mg_l:.3f}</b></td><td>{nom_s}</td><td><b>{assay_s}</b></td></tr>"
            )
        quant_html = (
            "<h3>Kantitatif Sonuçlar (Calibration Assay)</h3>"
            "<table><tr><th>Analit</th><th>t_R</th><th>Alan</th><th>Enj. (mg/L)</th>"
            "<th>DF</th><th>Sonuç (mg/L)</th><th>Nominal</th><th>Assay %</th></tr>"
            + "".join(q_rows)
            + "</table>"
        )

    curve_html = ""
    if curves:
        c_rows = [
            f"<tr><td>{esc(c.analyte)}</td><td>y = {c.slope:.3f}x + {c.intercept:.3f}</td>"
            f"<td>{c.r_squared:.5f}</td><td>{len(c.points)}</td></tr>"
            for c in curves.values()
        ]
        curve_html = (
            "<h3>Kalibrasyon Eğrileri</h3>"
            "<table><tr><th>Analit</th><th>Denklem</th><th>R²</th><th>Nokta</th></tr>"
            + "".join(c_rows)
            + "</table>"
        )

    rsd_html = ""
    if repeatability:
        r_rows = [
            f"<tr><td>{esc(s.analyte)}</td><td>{s.n_runs}</td><td>{s.mean_rt_min:.3f}</td>"
            f"<td>{s.rsd_rt_pct:.3f}%</td><td>{s.mean_area:.1f}</td><td>{s.rsd_area_pct:.3f}%</td>"
            f"<td>{'PASS' if s.rsd_pass else 'FAIL'}</td></tr>"
            for s in repeatability
        ]
        rsd_html = (
            "<h3>Sistem Tekrarlanabilirliği (%RSD — Ph. Eur. 2.2.46)</h3>"
            "<table><tr><th>Analit</th><th>n</th><th>Ort. t_R</th><th>RT %RSD</th>"
            "<th>Ort. Alan</th><th>Alan %RSD</th><th>Sonuç</th></tr>"
            + "".join(r_rows)
            + "</table>"
        )

    audit_items = list(integration.audit_flags) + list(audit_logs or [])
    audit_html = ""
    if audit_items:
        audit_html = (
            "<h3>21 CFR Part 11 Audit Trail</h3><ul>"
            + "".join(f"<li>{esc(a)}</li>" for a in audit_items[-12:])
            + "</ul>"
        )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
body {{ font-family: Arial, sans-serif; font-size: 9pt; color: #111827; }}
h2 {{ color: #1c4e80; border-bottom: 2px solid #1c4e80; padding-bottom: 4px; }}
h3 {{ color: #1c4e80; margin-top: 12px; margin-bottom: 4px; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 8px; }}
th, td {{ border: 1px solid #94a3b8; padding: 3px 5px; text-align: left; font-size: 8.5pt; }}
th {{ background-color: #dce2eb; }}
.meta {{ background: #f1f5f9; padding: 6px; border: 1px solid #cbd5e1; margin-bottom: 8px; }}
.sim-disclaimer {{ background: #fffbeb; border: 1.5px solid #d97706; color: #92400e; padding: 6px 8px; margin: 6px 0 8px 0; font-weight: bold; font-size: 8.5pt; }}
</style>
</head>
<body>
<h2>Shindei labgotory — Analysis Report</h2>
<div class="sim-disclaimer">SIMULATION ONLY — EDUCATIONAL USE ONLY: Bu rapor eğitim ve akademik simülasyon amacıyla sentetik verilerle üretilmiştir; gerçek GMP, klinik veya resmi/regülatör kalite kontrol analizlerinde kullanılamaz.</div>
<div class="meta">
<b>Data File:</b> {esc(str(run_meta.get('data_file', '-')))} &nbsp;|&nbsp;
<b>Sample:</b> {esc(str(run_meta.get('sample_name', '-')))} ({esc(str(run_meta.get('sample_type', '-')))}) &nbsp;|&nbsp;
<b>Vial#:</b> {esc(str(run_meta.get('vial_num', '-')))} &nbsp;|&nbsp;
<b>Inj. Vol:</b> {esc(str(run_meta.get('inj_vol_ul', '-')))} µL<br>
<b>Method:</b> {esc(str(run_meta.get('method_name', '-')))} &nbsp;|&nbsp;
<b>Detector:</b> {esc(str(run_meta.get('detector', '-')))} &nbsp;|&nbsp;
<b>Algorithm:</b> {esc(integration.algorithm)} &nbsp;|&nbsp;
<b>Generated:</b> {now_str}
</div>
<h3>Peak Table & Ph. Eur. 11.0 (2.2.46) SST</h3>
<table>
<tr><th>#</th><th>Analit</th><th>t_R</th><th>Alan</th><th>Alan%</th><th>Yükseklik</th><th>Tip</th><th>N</th><th>R_s</th><th>A_s</th><th>S/N</th></tr>
{''.join(rows_peaks) or '<tr><td colspan="11">Pik tespit edilmedi.</td></tr>'}
</table>
{quant_html}
{curve_html}
{rsd_html}
{audit_html}
{"".join(_build_signatures_html(signatures, esc))}
</body>
</html>"""


def export_report_pdf(html_content: str, pdf_path: str | Path) -> Path:
    """HTML raporu QTextDocument + QPdfWriter ile A4 PDF olarak dışa aktarır."""
    from PySide6 import QtGui

    target = Path(pdf_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    writer = QtGui.QPdfWriter(str(target))
    writer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.PageSizeId.A4))
    writer.setResolution(120)
    doc = QtGui.QTextDocument()
    doc.setHtml(html_content)
    doc.print_(writer)
    return target


def _sanitize_csv_cell(val: Any) -> Any:
    """CSV formül enjeksiyonuna karşı tehlikeli önekleri nötralize eder."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


def export_peak_table_csv(integration: IntegrationResult, csv_path: str | Path) -> Path:
    """Entegrasyon pik tablosunu ve SST metriklerini UTF-8 CSV olarak kaydeder."""
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(
            [
                "Peak#",
                "Analyte",
                "t_start_min",
                "t_apex_min",
                "t_end_min",
                "Area",
                "Area_pct",
                "Height",
                "Split_Type",
                "N_EP",
                "Rs_EP",
                "As_EP",
                "SN_EP",
            ]
        )
        for pk in integration.peaks:
            sst = pk.sst
            row = [
                pk.peak_id,
                pk.matched_analyte or "Unknown",
                pk.t_start_min,
                pk.t_apex_min,
                pk.t_end_min,
                pk.area,
                pk.area_pct,
                pk.height,
                pk.split_type,
                sst.plates_n if sst else "",
                sst.resolution_rs if (sst and sst.resolution_rs is not None) else "",
                sst.symmetry_as if sst else "",
                sst.signal_to_noise if sst else "",
            ]
            writer.writerow([_sanitize_csv_cell(v) for v in row])
    return target
