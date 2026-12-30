#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:${PATH}"

if [ ! -x ".venv-mac/bin/python" ]; then
    echo "[Shindei labgotory] Sanal ortam hazirlaniyor (Baslat_macOS.command --check)..."
    ./Baslat_macOS.command --check
fi

if [ -x ".runtime/bin/uv" ]; then
    ".runtime/bin/uv" pip install --python ".venv-mac/bin/python" pyinstaller
else
    ".venv-mac/bin/python" -m pip install pyinstaller
fi
".venv-mac/bin/pyinstaller" --noconfirm --clean build_tools/shindei_labgotory.spec
echo "[TAMAM] macOS uygulamasi olusturuldu: dist/Shindei labgotory.app"
