# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

SPEC_ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(SPEC_ROOT / "LICENSE"), "."),
    (str(SPEC_ROOT / "THIRD_PARTY_NOTICES.txt"), "."),
    (str(SPEC_ROOT / "LICENSES"), "LICENSES"),
]
binaries = []
hiddenimports = ["pyqtgraph", "numpy"]
excludes = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtDesigner",
    "pyqtgraph.examples",
]

a = Analysis(
    [str(SPEC_ROOT / "launch_hplc_sim.py")],
    pathex=[str(SPEC_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Shindei_labgotory",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Shindei_labgotory",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Shindei labgotory.app",
        icon=None,
        bundle_identifier="com.shindei.labgotory",
    )
