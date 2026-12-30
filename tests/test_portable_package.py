"""Shindei labgotory Windows + macOS taşınabilir paket ve marka temizliği testleri."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

from PySide6 import QtWidgets

from hplc_sim.ui.virtual_instrument import _render_pampam_schematic

ROOT_DIR = Path(__file__).resolve().parents[1]
PORTABLE_DIR = ROOT_DIR / "release" / "Shindei_labgotory"
ZIP_PATH = ROOT_DIR / "release" / "Shindei_labgotory_Win_macOS.zip"


class TestPortableCrossPlatformPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_bundled_reference_assets_exist(self) -> None:
        pm1 = _render_pampam_schematic(dual_pump=False)
        pm2 = _render_pampam_schematic(dual_pump=True)
        self.assertFalse(pm1.isNull())
        self.assertFalse(pm2.isNull())
        self.assertEqual(pm1.width(), 720)
        self.assertEqual(pm2.height(), 420)

    def test_portable_folder_and_zip_structure_and_line_endings(self) -> None:
        self.assertTrue(PORTABLE_DIR.is_dir(), msg="release/Shindei_labgotory klasörü bulunamadı.")
        self.assertTrue(ZIP_PATH.is_file(), msg="release/Shindei_labgotory_Win_macOS.zip bulunamadı.")

        expected_files = (
            "launch_hplc_sim.py",
            "requirements.txt",
            "pyproject.toml",
            "LICENSE",
            "THIRD_PARTY_NOTICES.txt",
            "LICENSES/LGPL-3.0.txt",
            "LICENSES/GPL-3.0.txt",
            "Baslat_Windows.bat",
            "Baslat_macOS.command",
            "KURULUM_VE_KULLANIM.md",
            "build_tools/shindei_labgotory.spec",
            "build_tools/build_windows_exe.bat",
            "build_tools/build_macos_app.command",
            "hplc_sim/__main__.py",
        )
        for rel in expected_files:
            self.assertTrue((PORTABLE_DIR / rel).is_file(), msg=f"Eksik dosya: {rel}")

        bat_txt = (PORTABLE_DIR / "Baslat_Windows.bat").read_text(encoding="utf-8")
        self.assertIn("WindowsApps", bat_txt)
        self.assertNotIn("if %ERRORLEVEL%==0 (", bat_txt)
        self.assertIn("pythoncore-*", bat_txt)
        self.assertIn("UV_UNMANAGED_INSTALL", bat_txt)

        for cmd_rel in ("Baslat_macOS.command", "build_tools/build_macos_app.command"):
            raw = (PORTABLE_DIR / cmd_rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, msg=f"{cmd_rel} CRLF içeriyor!")
            self.assertTrue(raw.startswith(b"#!/usr/bin/env bash\n"))
        mac_txt = (PORTABLE_DIR / "Baslat_macOS.command").read_text(encoding="utf-8")
        self.assertIn("xcode-select -p", mac_txt)
        self.assertIn("UV_UNMANAGED_INSTALL", mac_txt)
        self.assertIn("UV_PYTHON_INSTALL_DIR", mac_txt)
        self.assertIn("--python 3.12", mac_txt)

        gh_wf = ROOT_DIR / ".github" / "workflows" / "build_release.yml"
        self.assertTrue(gh_wf.is_file())
        self.assertIn("shindei_labgotory.spec", gh_wf.read_text(encoding="utf-8"))

        forbidden_re = re.compile(
            "|".join([
                "shim" + "adzu",
                "lab" + "solutions",
                "lc" + "solution",
                "prom" + "inence",
                "shim" + "-pack",
                "i-peak" + "finder",
                "i-pd" + "ea",
                "nex" + "era",
                "i-ser" + "ies",
                "chroma" + "topac",
                "du" + "is",
                "c191" + "-e044",
                "lc-" + "20a",
                "lc-" + "2030",
                "lc-" + "2060",
                "lc-" + "40d",
                "dgu-" + "20a",
                "sil-" + "20a",
                "cto-" + "20a",
                "cto-" + "10a",
                "cbm-" + "20a",
                "spd-" + "20a",
                "spd-" + "m20a",
                "rf-" + "20axs",
                "rid-" + "20a",
                "lcms-" + "2020",
                "lcms-" + "8060",
                "xr-" + "ods",
                "vel" + "ox",
                r"gi" + r"s[st]?",
                "st" + "aj",
                "bf0268" + "8468",
                "shin" + "sonson",
                "lab" + "sim",
            ]),
            re.I,
        )
        with zipfile.ZipFile(ZIP_PATH, "r") as zf:
            names = set(zf.namelist())
            for rel in expected_files:
                arc = f"Shindei_labgotory/{rel}"
                self.assertIn(arc, names, msg=f"ZIP içinde eksik: {arc}")
            for name in names:
                self.assertNotRegex(name, forbidden_re)
                self.assertFalse(name.lower().endswith(".jpg"), msg=f"Beklenmeyen harici görsel: {name}")
            for cmd_rel in ("Baslat_macOS.command", "build_tools/build_macos_app.command"):
                arc = f"Shindei_labgotory/{cmd_rel}"
                zi = zf.getinfo(arc)
                posix_mode = (zi.external_attr >> 16) & 0o777
                self.assertEqual(posix_mode, 0o755, msg=f"ZIP izinleri +x değil: {arc} ({oct(posix_mode)})")
                self.assertNotIn(b"\r\n", zf.read(arc))

    def test_portable_copy_boots_check_and_headless_window(self) -> None:
        env = dict(os.environ)
        env["QT_QPA_PLATFORM"] = "offscreen"
        env.pop("PYTHONPATH", None)

        res = subprocess.run(
            [sys.executable, "launch_hplc_sim.py", "--check"],
            cwd=str(PORTABLE_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        report = json.loads(res.stdout)
        self.assertIn("python", report)
        self.assertTrue(str(report.get("PySide6", "")).startswith("6."))

        smoke_code = (
            "from PySide6 import QtWidgets; "
            "from hplc_sim.ui.labgotory_window import LabgotoryWindow; "
            "from hplc_sim.ui.virtual_instrument import _render_pampam_schematic; "
            "app = QtWidgets.QApplication([]); "
            "assert not _render_pampam_schematic(False).isNull(); "
            "w = LabgotoryWindow(); "
            "ms = w.minimumSizeHint(); "
            "assert ms.width() <= 1050 and ms.height() <= 650; "
            "w.close(); print('PORTABLE_UI_OK')"
        )
        res_ui = subprocess.run(
            [sys.executable, "-c", smoke_code],
            cwd=str(PORTABLE_DIR),
            env=env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertEqual(res_ui.returncode, 0, msg=res_ui.stderr)
        self.assertIn("PORTABLE_UI_OK", res_ui.stdout)

        import numpy as np
        from hplc_sim.processing.integrator import IntegrationResult
        from hplc_sim.processing.reporting import build_analysis_report_html

        rep_html = build_analysis_report_html(
            {}, IntegrationResult("anane", [], np.zeros(4), np.zeros(4), np.zeros(4))
        )
        self.assertIn("SIMULATION ONLY — EDUCATIONAL USE ONLY", rep_html)


if __name__ == "__main__":
    unittest.main()
