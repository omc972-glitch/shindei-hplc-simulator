"""Windows ve macOS için taşınabilir Shindei labgotory kopyası ve ZIP paketi üreticisi."""

from __future__ import annotations

import shutil
import stat
import sys
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT_DIR / "release"
PORTABLE_NAME = "Shindei_labgotory"
PORTABLE_DIR = RELEASE_DIR / PORTABLE_NAME
ZIP_PATH = RELEASE_DIR / "Shindei_labgotory_Win_macOS.zip"

_IGNORE_PATTERNS = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", "*.egg-info")


def _bat_launcher() -> str:
    lines = [
        "@echo off",
        "setlocal EnableExtensions",
        "chcp 65001 >nul",
        'cd /d "%~dp0"',
        "",
        'if exist ".venv\\Scripts\\python.exe" (',
        '    set "RUNNER_PY=.venv\\Scripts\\python.exe"',
        '    set "RUNNER_PYW=.venv\\Scripts\\pythonw.exe"',
        "    goto :ensure_deps",
        ")",
        'if exist "..\\..\\..\\.venv\\Scripts\\python.exe" (',
        '    "..\\..\\..\\.venv\\Scripts\\python.exe" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1',
        "    if not errorlevel 1 (",
        '        set "RUNNER_PY=..\\..\\..\\.venv\\Scripts\\python.exe"',
        '        set "RUNNER_PYW=..\\..\\..\\.venv\\Scripts\\pythonw.exe"',
        "        goto :launch",
        "    )",
        ")",
        'if exist "..\\..\\.venv\\Scripts\\python.exe" (',
        '    "..\\..\\.venv\\Scripts\\python.exe" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1',
        "    if not errorlevel 1 (",
        '        set "RUNNER_PY=..\\..\\.venv\\Scripts\\python.exe"',
        '        set "RUNNER_PYW=..\\..\\.venv\\Scripts\\pythonw.exe"',
        "        goto :launch",
        "    )",
        ")",
        "goto :find_python",
        "",
        ":find_python",
        'set "PYTHON_EXE="',
        'set "PYTHON_ARGS="',
        "",
        'for /f "delims=" %%P in (\'where python 2^>nul\') do call :try_python "%%P" ""',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'for /f "delims=" %%P in (\'where py 2^>nul\') do call :try_python "%%P" "-3"',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'if exist "%LOCALAPPDATA%\\Python\\bin\\python.exe" call :try_python "%LOCALAPPDATA%\\Python\\bin\\python.exe" ""',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'for /d %%D in ("%LOCALAPPDATA%\\Python\\pythoncore-*") do call :try_python "%%D\\python.exe" ""',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'for /d %%D in ("%LOCALAPPDATA%\\Programs\\Python\\Python*") do call :try_python "%%D\\python.exe" ""',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'for /d %%D in ("%ProgramFiles%\\Python*") do call :try_python "%%D\\python.exe" ""',
        'if defined PYTHON_EXE goto :create_venv',
        "",
        'if exist "..\\..\\.venv\\Scripts\\python.exe" (',
        '    for /f "delims=" %%B in (\'"..\\..\\.venv\\Scripts\\python.exe" -c "import os, sys; print(os.path.join(sys.base_prefix, \'python.exe\'))" 2^>nul\') do call :try_python "%%B" ""',
        ")",
        'if defined PYTHON_EXE goto :create_venv',
        'goto :bootstrap_uv',
        "",
        ":bootstrap_uv",
        "echo [Shindei labgotory] Sistemde Python bulunamadi; bagimsiz Python 3.12 otomatik kuruluyor...",
        'set "UV_PYTHON_INSTALL_DIR=%CD%\\.runtime\\python"',
        'set "UV_CACHE_DIR=%CD%\\.runtime\\cache"',
        'set "UV_EXE=%CD%\\.runtime\\bin\\uv.exe"',
        'for /f "delims=" %%U in (\'where uv 2^>nul\') do set "UV_EXE=%%U"',
        'if not exist "%UV_EXE%" if /i not "%UV_EXE%"=="uv" (',
        '    if not exist ".runtime\\bin" mkdir ".runtime\\bin" >nul 2>&1',
        '    powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:UV_UNMANAGED_INSTALL=\'%CD%\\.runtime\\bin\'; irm https://astral.sh/uv/install.ps1 | iex"',
        "    if errorlevel 1 goto :python_fail",
        ")",
        '"%UV_EXE%" venv --python 3.12 .venv',
        "if errorlevel 1 goto :python_fail",
        '"%UV_EXE%" pip install --python ".venv\\Scripts\\python.exe" -r requirements.txt',
        "if errorlevel 1 goto :python_fail",
        'type nul > ".venv\\.deps_installed"',
        'set "RUNNER_PY=.venv\\Scripts\\python.exe"',
        'set "RUNNER_PYW=.venv\\Scripts\\pythonw.exe"',
        "goto :launch",
        "",
        ":python_fail",
        "echo [HATA] Python 3.10+ kurulumu veya otomatik ortam indirmesi basarisiz oldu.",
        "echo Ilk acilista internet baglantisi gerekir veya https://www.python.org/downloads/ uzerinden kurabilirsiniz.",
        "pause",
        "exit /b 1",
        "",
        ":create_venv",
        'echo [Shindei labgotory] Bulunan Python: "%PYTHON_EXE%"',
        "echo [Shindei labgotory] Sanal ortam olusturuluyor (.venv)...",
        '"%PYTHON_EXE%" %PYTHON_ARGS% -m venv .venv',
        "if errorlevel 1 (",
        "    echo [HATA] Sanal ortam olusturululamadi.",
        "    pause",
        "    exit /b 1",
        ")",
        'set "RUNNER_PY=.venv\\Scripts\\python.exe"',
        'set "RUNNER_PYW=.venv\\Scripts\\pythonw.exe"',
        "",
        ":ensure_deps",
        'if exist ".venv\\.deps_installed" goto :verify_imports',
        '"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1',
        "if not errorlevel 1 (",
        '    type nul > ".venv\\.deps_installed"',
        "    goto :launch",
        ")",
        "echo [Shindei labgotory] Gerekli kutuphaneler kuruluyor (PySide6, pyqtgraph, numpy)...",
        '"%RUNNER_PY%" -m pip install --upgrade pip',
        '"%RUNNER_PY%" -m pip install -r requirements.txt',
        "if errorlevel 1 (",
        "    echo [HATA] Bagimliliklar kurulamadi. Internet baglantinizi kontrol edin.",
        "    pause",
        "    exit /b 1",
        ")",
        'type nul > ".venv\\.deps_installed"',
        "goto :launch",
        "",
        ":verify_imports",
        '"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1',
        "if not errorlevel 1 goto :launch",
        'del /q ".venv\\.deps_installed" >nul 2>&1',
        "goto :ensure_deps",
        "",
        ":launch",
        'if not "%~1"=="" (',
        '    "%RUNNER_PY%" launch_hplc_sim.py %*',
        "    exit /b %ERRORLEVEL%",
        ")",
        '"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1',
        "if errorlevel 1 (",
        "    echo [HATA] PySide6 / pyqtgraph / numpy yuklenemedi:",
        '    "%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy"',
        "    pause",
        "    exit /b 1",
        ")",
        'if exist "%RUNNER_PYW%" (',
        '    start "" "%RUNNER_PYW%" launch_hplc_sim.py',
        "    if not errorlevel 1 exit /b 0",
        ")",
        '"%RUNNER_PY%" launch_hplc_sim.py',
        "if errorlevel 1 (",
        "    echo [HATA] Uygulama beklenmedik sekilde kapandi.",
        "    pause",
        "    exit /b 1",
        ")",
        "exit /b 0",
        "",
        ":try_python",
        "if defined PYTHON_EXE goto :eof",
        'set "CAND=%~1"',
        'if "%CAND%"=="" goto :eof',
        'echo %CAND% | findstr /i "WindowsApps" >nul',
        "if not errorlevel 1 goto :eof",
        'if not exist "%CAND%" goto :eof',
        '"%CAND%" %~2 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1',
        "if not errorlevel 1 (",
        '    set "PYTHON_EXE=%CAND%"',
        '    set "PYTHON_ARGS=%~2"',
        ")",
        "goto :eof",
    ]
    return "\r\n".join(lines) + "\r\n"


def _macos_launcher() -> str:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        'on_exit() {',
        '    local ec=$?',
        '    if [ "$ec" -ne 0 ]; then',
        '        echo ""',
        '        echo "[HATA] Shindei labgotory baslatilamadi (cikis kodu: $ec)."',
        '        if [ -t 0 ]; then',
        '            read -r -p "Kapatmak icin Enter tusuna basin..."',
        '        fi',
        '    fi',
        '}',
        'trap on_exit EXIT',
        "",
        'APP_DIR="$(cd "$(dirname "$0")" && pwd)"',
        'cd "$APP_DIR"',
        'export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/Library/Frameworks/Python.framework/Versions/3.11/bin:/Library/Frameworks/Python.framework/Versions/3.10/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:${PATH}"',
        'export UV_PYTHON_INSTALL_DIR="$APP_DIR/.runtime/python"',
        'export UV_CACHE_DIR="$APP_DIR/.runtime/cache"',
        "",
        '# Hazir sanal ortam varsa aninda baslat (cevrimdisi calisir)',
        'if [ -x "$APP_DIR/.venv-mac/bin/python" ] && [ -f "$APP_DIR/.venv-mac/.deps_installed" ]; then',
        '    if "$APP_DIR/.venv-mac/bin/python" -c "import PySide6, pyqtgraph, numpy" >/dev/null 2>&1; then',
        '        trap - EXIT',
        '        exec "$APP_DIR/.venv-mac/bin/python" launch_hplc_sim.py "$@"',
        '    fi',
        'fi',
        "",
        'is_usable_python() {',
        '    local py_path="$1"',
        '    [ -n "$py_path" ] && [ -x "$py_path" ] || return 1',
        '    case "$py_path" in',
        '        /usr/bin/*)',
        '            xcode-select -p >/dev/null 2>&1 || return 1',
        '            ;;',
        '    esac',
        '    "$py_path" -c "import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) else 1)" >/dev/null 2>&1',
        '}',
        "",
        'ensure_uv() {',
        '    if command -v uv >/dev/null 2>&1; then',
        '        command -v uv',
        '        return 0',
        '    fi',
        '    if [ -x "$APP_DIR/.runtime/bin/uv" ]; then',
        '        echo "$APP_DIR/.runtime/bin/uv"',
        '        return 0',
        '    fi',
        '    echo "[Shindei labgotory] Bilgisayarda Python bulunamadi; bagimsiz Python ortami indiriliyor..." >&2',
        '    mkdir -p "$APP_DIR/.runtime/bin"',
        '    if ! command -v curl >/dev/null 2>&1; then',
        '        echo "[HATA] Otomatik kurulum icin curl bulunamadi." >&2',
        '        return 1',
        '    fi',
        '    curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$APP_DIR/.runtime/bin" sh',
        '    if [ ! -x "$APP_DIR/.runtime/bin/uv" ]; then',
        '        echo "[HATA] uv araci kurulamadi. Ilk acilis icin internet baglantisi gerekir." >&2',
        '        return 1',
        '    fi',
        '    echo "$APP_DIR/.runtime/bin/uv"',
        '}',
        "",
        'bootstrap_with_uv() {',
        '    local uv_bin',
        '    uv_bin="$(ensure_uv)"',
        '    echo "[Shindei labgotory] Bagimsiz Python 3.12 ortami olusturuluyor (.venv-mac)..."',
        '    rm -rf "$APP_DIR/.venv-mac"',
        '    "$uv_bin" venv --python 3.12 "$APP_DIR/.venv-mac"',
        '    echo "[Shindei labgotory] Arayuz kutuphaneleri kuruluyor (PySide6, pyqtgraph, numpy)..."',
        '    "$uv_bin" pip install --python "$APP_DIR/.venv-mac/bin/python" -r requirements.txt',
        '    touch "$APP_DIR/.venv-mac/.deps_installed"',
        '}',
        "",
        'PYTHON_BIN=""',
        'for cand in \\',
        '    /opt/homebrew/bin/python3.12 \\',
        '    /opt/homebrew/bin/python3.13 \\',
        '    /opt/homebrew/bin/python3.11 \\',
        '    /opt/homebrew/bin/python3 \\',
        '    /usr/local/bin/python3.12 \\',
        '    /usr/local/bin/python3 \\',
        '    python3.12 python3.13 python3.11 python3.10 python3; do',
        '    resolved=""',
        '    if [[ "$cand" == /* ]]; then',
        '        resolved="$cand"',
        '    elif command -v "$cand" >/dev/null 2>&1; then',
        '        resolved="$(command -v "$cand")"',
        '    fi',
        '    if [ -n "$resolved" ] && is_usable_python "$resolved"; then',
        '        PYTHON_BIN="$resolved"',
        '        break',
        '    fi',
        'done',
        "",
        'if [ -n "$PYTHON_BIN" ]; then',
        '    if [ ! -x "$APP_DIR/.venv-mac/bin/python" ]; then',
        '        echo "[Shindei labgotory] Sistem Python bulundu: $PYTHON_BIN"',
        '        if ! "$PYTHON_BIN" -m venv "$APP_DIR/.venv-mac" >/dev/null 2>&1; then',
        '            bootstrap_with_uv',
        '        fi',
        '    fi',
        '    if [ ! -f "$APP_DIR/.venv-mac/.deps_installed" ]; then',
        '        echo "[Shindei labgotory] Gerekli kutuphaneler kuruluyor (PySide6, pyqtgraph, numpy)..."',
        '        if "$APP_DIR/.venv-mac/bin/python" -m pip install --upgrade pip && "$APP_DIR/.venv-mac/bin/python" -m pip install -r requirements.txt; then',
        '            touch "$APP_DIR/.venv-mac/.deps_installed"',
        '        else',
        '            bootstrap_with_uv',
        '        fi',
        '    fi',
        'else',
        '    bootstrap_with_uv',
        'fi',
        "",
        '"$APP_DIR/.venv-mac/bin/python" -c "import PySide6, pyqtgraph, numpy"',
        'trap - EXIT',
        'exec "$APP_DIR/.venv-mac/bin/python" launch_hplc_sim.py "$@"',
    ]
    return "\n".join(lines) + "\n"


def _pyinstaller_spec() -> str:
    return """# -*- mode: python ; coding: utf-8 -*-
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
"""


def _build_windows_bat() -> str:
    lines = [
        "@echo off",
        "setlocal",
        "chcp 65001 >nul",
        'cd /d "%~dp0\\.."',
        "",
        "if not exist \".venv\\Scripts\\python.exe\" (",
        "    echo Once ana klasordeki Baslat_Windows.bat ile ortami hazirlayin.",
        "    pause",
        "    exit /b 1",
        ")",
        "\".venv\\Scripts\\python.exe\" -m pip install pyinstaller",
        "if errorlevel 1 (",
        "    pause",
        "    exit /b 1",
        ")",
        "\".venv\\Scripts\\pyinstaller.exe\" --noconfirm --clean build_tools\\shindei_labgotory.spec",
        "if errorlevel 1 (",
        "    echo [HATA] Windows .exe derlenemedi.",
        "    pause",
        "    exit /b 1",
        ")",
        "echo [TAMAM] Derlenen klasor: dist\\Shindei_labgotory\\Shindei_labgotory.exe",
        "pause",
    ]
    return "\r\n".join(lines) + "\r\n"


def _build_macos_command() -> str:
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        'cd "$(dirname "$0")/.."',
        'export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:${PATH}"',
        "",
        "if [ ! -x \".venv-mac/bin/python\" ]; then",
        "    echo \"[Shindei labgotory] Sanal ortam hazirlaniyor (Baslat_macOS.command --check)...\"",
        "    ./Baslat_macOS.command --check",
        "fi",
        "",
        "if [ -x \".runtime/bin/uv\" ]; then",
        "    \".runtime/bin/uv\" pip install --python \".venv-mac/bin/python\" pyinstaller",
        "else",
        "    \".venv-mac/bin/python\" -m pip install pyinstaller",
        "fi",
        "\".venv-mac/bin/pyinstaller\" --noconfirm --clean build_tools/shindei_labgotory.spec",
        "echo \"[TAMAM] macOS uygulamasi olusturuldu: dist/Shindei labgotory.app\"",
    ]
    return "\n".join(lines) + "\n"


def _readme_tr() -> str:
    return """# Shindei labgotory — Windows ve macOS Taşınabilir Kurulum Kılavuzu

Bu klasör **Shindei labgotory (Shindei labgotory HPLC Simülatörü)** uygulamasının Windows ve macOS üzerinde — **hedef bilgisayarda Python kurulu olmasa bile** — çalışabilen taşınabilir kopyasıdır.

## 1. Windows'ta Çalıştırma
1. `Shindei_labgotory_Win_macOS.zip` dosyasını açın (**Sağ Tık → Tümünü Ayıkla**).
2. `Baslat_Windows.bat` dosyasına çift tıklayın.
3. Bilgisayarda Python 3.10+ kuruluysa onu kullanır; **Python kurulu değilse** ilk seferde `.runtime\\` içine bağımsız Python 3.12 ve gerekli kütüphaneleri (`PySide6`, `pyqtgraph`, `numpy`) otomatik indirip açar *(ilk kurulum sonrası çevrimdışı çalışır)*.

## 2. macOS'ta Çalıştırma (Apple Silicon M1–M4 ve Intel — Python Gerektirmez)
1. `Shindei_labgotory_Win_macOS.zip` dosyasını Finder'da çift tıklayarak çıkarın.
2. Çıkan `Shindei_labgotory` klasöründeki **`Baslat_macOS.command`** dosyasına **ilk seferde Sağ Tık (Control + Tık) → Aç** yapın.
   - macOS Ventura/Sonoma/Sequoia uyarısında **"Aç"** deyin; "Aç" çıkmazsa **Sistem Ayarları → Gizlilik ve Güvenlik** altında **"Yine de Aç"** butonuna tıklayın.
   - Terminal üzerinden açmak isterseniz:
     ```bash
     cd /klasor/yolu/Shindei_labgotory
     xattr -dr com.apple.quarantine . 2>/dev/null || true
     ./Baslat_macOS.command
     ```
3. Mac'te Python yüklü olmasa bile ilk çalıştırmada Xcode/Homebrew gerektirmeden `.runtime/` + `.venv-mac/` içine bağımsız Python 3.12 (`arm64` veya `x86_64`) ve arayüz kütüphaneleri kurulup program otomatik açılır.
4. **Sunum / Hoca Bilgisayarı İpucu:** İlk açılışı internet olan bir yerde bir kez yapıp programı kapatırsanız `.runtime` ve `.venv-mac` klasörün içinde kalır; USB/klasör ile gittiğiniz interneti olmayan ortamda bile anında açılır.

## 3. İsteğe Bağlı: Tek Uygulama (`.exe` / `.app`) Derleme
Doğrudan tıklanabilir uygulama paketi üretmek için o işletim sisteminde:
- **Windows:** `build_tools\\build_windows_exe.bat` → `dist\\Shindei_labgotory\\Shindei_labgotory.exe`
- **macOS:** `build_tools/build_macos_app.command` → `dist/Shindei labgotory.app`

## 4. İsteğe Bağlı Gelişmiş Bilimsel Paketler
Uygulama temel 3 paketle (`PySide6`, `pyqtgraph`, `numpy`) tam işlevli çalışır. İsterseniz gelişmiş backend hızlandırıcılarını ekleyebilirsiniz:
```bash
pip install scipy pybaselines molmass pyMCR pyteomics lmfit
```
"""


def _write_text_exact(path: Path, text: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    if executable:
        try:
            mode = path.stat().st_mode
            path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except OSError:
            pass


def build_portable_release(
    source_root: Path = ROOT_DIR,
    portable_dir: Path = PORTABLE_DIR,
    zip_path: Path = ZIP_PATH,
) -> tuple[Path, Path]:
    """Taşınabilir Windows/macOS kopyasını ve çapraz platform ZIP arşivini üretir."""
    if portable_dir.exists():
        shutil.rmtree(portable_dir)
    portable_dir.mkdir(parents=True, exist_ok=True)

    # 1) Paket ve referans görseller
    src_pkg = source_root / "hplc_sim"
    dst_pkg = portable_dir / "hplc_sim"
    shutil.copytree(src_pkg, dst_pkg, ignore=_IGNORE_PATTERNS)

    # Harici marka görselleri yerine kod içi özgün vektör şemalar kullanılır

    # 2) Giriş ve paketleme dosyaları
    for fname in ("launch_hplc_sim.py", "requirements.txt", "pyproject.toml", "LICENSE", "THIRD_PARTY_NOTICES.txt"):
        src_f = source_root / fname
        if src_f.is_file():
            shutil.copy2(src_f, portable_dir / fname)
    src_lic_dir = source_root / "LICENSES"
    if src_lic_dir.is_dir():
        shutil.copytree(src_lic_dir, portable_dir / "LICENSES", dirs_exist_ok=True)

    # 3) Başlatıcılar ve build_tools
    _write_text_exact(portable_dir / "Baslat_Windows.bat", _bat_launcher(), executable=False)
    _write_text_exact(portable_dir / "Baslat_macOS.command", _macos_launcher(), executable=True)
    _write_text_exact(portable_dir / "build_tools" / "shindei_labgotory.spec", _pyinstaller_spec(), executable=False)
    _write_text_exact(portable_dir / "build_tools" / "build_windows_exe.bat", _build_windows_bat(), executable=False)
    _write_text_exact(portable_dir / "build_tools" / "build_macos_app.command", _build_macos_command(), executable=True)
    _write_text_exact(portable_dir / "KURULUM_VE_KULLANIM.md", _readme_tr(), executable=False)

    # 4) POSIX +x izinlerini koruyarak ZIP üret
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(portable_dir.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(portable_dir.parent).as_posix()
            raw_bytes = file_path.read_bytes()
            zi = zipfile.ZipInfo(rel)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3  # Unix POSIX
            if file_path.suffix == ".command":
                zi.external_attr = (0o100755 & 0xFFFF) << 16
            else:
                zi.external_attr = (0o100644 & 0xFFFF) << 16
            zf.writestr(zi, raw_bytes)

    return portable_dir, zip_path


if __name__ == "__main__":
    p_dir, z_file = build_portable_release()
    print(f"PORTABLE_DIR={p_dir}")
    print(f"ZIP_PATH={z_file} ({z_file.stat().st_size} bytes)")
