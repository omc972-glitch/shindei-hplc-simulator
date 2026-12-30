@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "RUNNER_PY=.venv\Scripts\python.exe"
    set "RUNNER_PYW=.venv\Scripts\pythonw.exe"
    goto :ensure_deps
)
if exist "..\..\..\.venv\Scripts\python.exe" (
    "..\..\..\.venv\Scripts\python.exe" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1
    if not errorlevel 1 (
        set "RUNNER_PY=..\..\..\.venv\Scripts\python.exe"
        set "RUNNER_PYW=..\..\..\.venv\Scripts\pythonw.exe"
        goto :launch
    )
)
if exist "..\..\.venv\Scripts\python.exe" (
    "..\..\.venv\Scripts\python.exe" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1
    if not errorlevel 1 (
        set "RUNNER_PY=..\..\.venv\Scripts\python.exe"
        set "RUNNER_PYW=..\..\.venv\Scripts\pythonw.exe"
        goto :launch
    )
)
goto :find_python

:find_python
set "PYTHON_EXE="
set "PYTHON_ARGS="

for /f "delims=" %%P in ('where python 2^>nul') do call :try_python "%%P" ""
if defined PYTHON_EXE goto :create_venv

for /f "delims=" %%P in ('where py 2^>nul') do call :try_python "%%P" "-3"
if defined PYTHON_EXE goto :create_venv

if exist "%LOCALAPPDATA%\Python\bin\python.exe" call :try_python "%LOCALAPPDATA%\Python\bin\python.exe" ""
if defined PYTHON_EXE goto :create_venv

for /d %%D in ("%LOCALAPPDATA%\Python\pythoncore-*") do call :try_python "%%D\python.exe" ""
if defined PYTHON_EXE goto :create_venv

for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do call :try_python "%%D\python.exe" ""
if defined PYTHON_EXE goto :create_venv

for /d %%D in ("%ProgramFiles%\Python*") do call :try_python "%%D\python.exe" ""
if defined PYTHON_EXE goto :create_venv

if exist "..\..\.venv\Scripts\python.exe" (
    for /f "delims=" %%B in ('"..\..\.venv\Scripts\python.exe" -c "import os, sys; print(os.path.join(sys.base_prefix, 'python.exe'))" 2^>nul') do call :try_python "%%B" ""
)
if defined PYTHON_EXE goto :create_venv
goto :bootstrap_uv

:bootstrap_uv
echo [Shindei labgotory] Sistemde Python bulunamadi; bagimsiz Python 3.12 otomatik kuruluyor...
set "UV_PYTHON_INSTALL_DIR=%CD%\.runtime\python"
set "UV_CACHE_DIR=%CD%\.runtime\cache"
set "UV_EXE=%CD%\.runtime\bin\uv.exe"
for /f "delims=" %%U in ('where uv 2^>nul') do set "UV_EXE=%%U"
if not exist "%UV_EXE%" if /i not "%UV_EXE%"=="uv" (
    if not exist ".runtime\bin" mkdir ".runtime\bin" >nul 2>&1
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$env:UV_UNMANAGED_INSTALL='%CD%\.runtime\bin'; irm https://astral.sh/uv/install.ps1 | iex"
    if errorlevel 1 goto :python_fail
)
"%UV_EXE%" venv --python 3.12 .venv
if errorlevel 1 goto :python_fail
"%UV_EXE%" pip install --python ".venv\Scripts\python.exe" -r requirements.txt
if errorlevel 1 goto :python_fail
type nul > ".venv\.deps_installed"
set "RUNNER_PY=.venv\Scripts\python.exe"
set "RUNNER_PYW=.venv\Scripts\pythonw.exe"
goto :launch

:python_fail
echo [HATA] Python 3.10+ kurulumu veya otomatik ortam indirmesi basarisiz oldu.
echo Ilk acilista internet baglantisi gerekir veya https://www.python.org/downloads/ uzerinden kurabilirsiniz.
pause
exit /b 1

:create_venv
echo [Shindei labgotory] Bulunan Python: "%PYTHON_EXE%"
echo [Shindei labgotory] Sanal ortam olusturuluyor (.venv)...
"%PYTHON_EXE%" %PYTHON_ARGS% -m venv .venv
if errorlevel 1 (
    echo [HATA] Sanal ortam olusturululamadi.
    pause
    exit /b 1
)
set "RUNNER_PY=.venv\Scripts\python.exe"
set "RUNNER_PYW=.venv\Scripts\pythonw.exe"

:ensure_deps
if exist ".venv\.deps_installed" goto :verify_imports
"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1
if not errorlevel 1 (
    type nul > ".venv\.deps_installed"
    goto :launch
)
echo [Shindei labgotory] Gerekli kutuphaneler kuruluyor (PySide6, pyqtgraph, numpy)...
"%RUNNER_PY%" -m pip install --upgrade pip
"%RUNNER_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [HATA] Bagimliliklar kurulamadi. Internet baglantinizi kontrol edin.
    pause
    exit /b 1
)
type nul > ".venv\.deps_installed"
goto :launch

:verify_imports
"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1
if not errorlevel 1 goto :launch
del /q ".venv\.deps_installed" >nul 2>&1
goto :ensure_deps

:launch
if not "%~1"=="" (
    "%RUNNER_PY%" launch_hplc_sim.py %*
    exit /b %ERRORLEVEL%
)
"%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy" >nul 2>&1
if errorlevel 1 (
    echo [HATA] PySide6 / pyqtgraph / numpy yuklenemedi:
    "%RUNNER_PY%" -c "import PySide6, pyqtgraph, numpy"
    pause
    exit /b 1
)
if exist "%RUNNER_PYW%" (
    start "" "%RUNNER_PYW%" launch_hplc_sim.py
    if not errorlevel 1 exit /b 0
)
"%RUNNER_PY%" launch_hplc_sim.py
if errorlevel 1 (
    echo [HATA] Uygulama beklenmedik sekilde kapandi.
    pause
    exit /b 1
)
exit /b 0

:try_python
if defined PYTHON_EXE goto :eof
set "CAND=%~1"
if "%CAND%"=="" goto :eof
echo %CAND% | findstr /i "WindowsApps" >nul
if not errorlevel 1 goto :eof
if not exist "%CAND%" goto :eof
"%CAND%" %~2 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_EXE=%CAND%"
    set "PYTHON_ARGS=%~2"
)
goto :eof
