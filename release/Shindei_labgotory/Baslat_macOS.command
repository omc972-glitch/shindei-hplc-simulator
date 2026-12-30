#!/usr/bin/env bash
set -euo pipefail

on_exit() {
    local ec=$?
    if [ "$ec" -ne 0 ]; then
        echo ""
        echo "[HATA] Shindei labgotory baslatilamadi (cikis kodu: $ec)."
        if [ -t 0 ]; then
            read -r -p "Kapatmak icin Enter tusuna basin..."
        fi
    fi
}
trap on_exit EXIT

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/Library/Frameworks/Python.framework/Versions/3.11/bin:/Library/Frameworks/Python.framework/Versions/3.10/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:${PATH}"
export UV_PYTHON_INSTALL_DIR="$APP_DIR/.runtime/python"
export UV_CACHE_DIR="$APP_DIR/.runtime/cache"

# Hazir sanal ortam varsa aninda baslat (cevrimdisi calisir)
if [ -x "$APP_DIR/.venv-mac/bin/python" ] && [ -f "$APP_DIR/.venv-mac/.deps_installed" ]; then
    if "$APP_DIR/.venv-mac/bin/python" -c "import PySide6, pyqtgraph, numpy" >/dev/null 2>&1; then
        trap - EXIT
        exec "$APP_DIR/.venv-mac/bin/python" launch_hplc_sim.py "$@"
    fi
fi

is_usable_python() {
    local py_path="$1"
    [ -n "$py_path" ] && [ -x "$py_path" ] || return 1
    case "$py_path" in
        /usr/bin/*)
            xcode-select -p >/dev/null 2>&1 || return 1
            ;;
    esac
    "$py_path" -c "import sys; raise SystemExit(0 if (3, 10) <= sys.version_info[:2] <= (3, 13) else 1)" >/dev/null 2>&1
}

ensure_uv() {
    if command -v uv >/dev/null 2>&1; then
        command -v uv
        return 0
    fi
    if [ -x "$APP_DIR/.runtime/bin/uv" ]; then
        echo "$APP_DIR/.runtime/bin/uv"
        return 0
    fi
    echo "[Shindei labgotory] Bilgisayarda Python bulunamadi; bagimsiz Python ortami indiriliyor..." >&2
    mkdir -p "$APP_DIR/.runtime/bin"
    if ! command -v curl >/dev/null 2>&1; then
        echo "[HATA] Otomatik kurulum icin curl bulunamadi." >&2
        return 1
    fi
    curl -LsSf https://astral.sh/uv/install.sh | env UV_UNMANAGED_INSTALL="$APP_DIR/.runtime/bin" sh
    if [ ! -x "$APP_DIR/.runtime/bin/uv" ]; then
        echo "[HATA] uv araci kurulamadi. Ilk acilis icin internet baglantisi gerekir." >&2
        return 1
    fi
    echo "$APP_DIR/.runtime/bin/uv"
}

bootstrap_with_uv() {
    local uv_bin
    uv_bin="$(ensure_uv)"
    echo "[Shindei labgotory] Bagimsiz Python 3.12 ortami olusturuluyor (.venv-mac)..."
    rm -rf "$APP_DIR/.venv-mac"
    "$uv_bin" venv --python 3.12 "$APP_DIR/.venv-mac"
    echo "[Shindei labgotory] Arayuz kutuphaneleri kuruluyor (PySide6, pyqtgraph, numpy)..."
    "$uv_bin" pip install --python "$APP_DIR/.venv-mac/bin/python" -r requirements.txt
    touch "$APP_DIR/.venv-mac/.deps_installed"
}

PYTHON_BIN=""
for cand in \
    /opt/homebrew/bin/python3.12 \
    /opt/homebrew/bin/python3.13 \
    /opt/homebrew/bin/python3.11 \
    /opt/homebrew/bin/python3 \
    /usr/local/bin/python3.12 \
    /usr/local/bin/python3 \
    python3.12 python3.13 python3.11 python3.10 python3; do
    resolved=""
    if [[ "$cand" == /* ]]; then
        resolved="$cand"
    elif command -v "$cand" >/dev/null 2>&1; then
        resolved="$(command -v "$cand")"
    fi
    if [ -n "$resolved" ] && is_usable_python "$resolved"; then
        PYTHON_BIN="$resolved"
        break
    fi
done

if [ -n "$PYTHON_BIN" ]; then
    if [ ! -x "$APP_DIR/.venv-mac/bin/python" ]; then
        echo "[Shindei labgotory] Sistem Python bulundu: $PYTHON_BIN"
        if ! "$PYTHON_BIN" -m venv "$APP_DIR/.venv-mac" >/dev/null 2>&1; then
            bootstrap_with_uv
        fi
    fi
    if [ ! -f "$APP_DIR/.venv-mac/.deps_installed" ]; then
        echo "[Shindei labgotory] Gerekli kutuphaneler kuruluyor (PySide6, pyqtgraph, numpy)..."
        if "$APP_DIR/.venv-mac/bin/python" -m pip install --upgrade pip && "$APP_DIR/.venv-mac/bin/python" -m pip install -r requirements.txt; then
            touch "$APP_DIR/.venv-mac/.deps_installed"
        else
            bootstrap_with_uv
        fi
    fi
else
    bootstrap_with_uv
fi

"$APP_DIR/.venv-mac/bin/python" -c "import PySide6, pyqtgraph, numpy"
trap - EXIT
exec "$APP_DIR/.venv-mac/bin/python" launch_hplc_sim.py "$@"
