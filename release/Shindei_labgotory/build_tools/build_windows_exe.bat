@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0\.."

if not exist ".venv\Scripts\python.exe" (
    echo Once ana klasordeki Baslat_Windows.bat ile ortami hazirlayin.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 (
    pause
    exit /b 1
)
".venv\Scripts\pyinstaller.exe" --noconfirm --clean build_tools\shindei_labgotory.spec
if errorlevel 1 (
    echo [HATA] Windows .exe derlenemedi.
    pause
    exit /b 1
)
echo [TAMAM] Derlenen klasor: dist\Shindei_labgotory\Shindei_labgotory.exe
pause
