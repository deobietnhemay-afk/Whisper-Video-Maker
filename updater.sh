#!/usr/bin/env bash
set -Eeuo pipefail

DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"

# Bootstrap only the system Python needed to run the standard-library updater.
if ! command -v python3 >/dev/null 2>&1; then
    for arg in "$@"; do
        if [[ "$arg" == "--check" || "$arg" == "--quick-check" ]]; then
            echo "[MISSING] Python 3 chưa có. Chạy ./updater.sh (không kèm --check) để cài phần bootstrap." >&2
            exit 2
        fi
    done
    echo "[UPDATER] Python 3 is missing. Trying to install the minimum bootstrap packages..."
    if ! command -v apt-get >/dev/null 2>&1; then
        echo "[ERROR] This first Linux updater currently supports Ubuntu/Debian (APT) only." >&2
        exit 2
    fi
    if (( EUID == 0 )); then
        SUDO=()
    elif command -v sudo >/dev/null 2>&1; then
        SUDO=(sudo)
        "${SUDO[@]}" -v
    else
        echo "[ERROR] Need sudo/root to install python3. No package has been changed." >&2
        exit 2
    fi
    "${SUDO[@]}" apt-get update
    "${SUDO[@]}" apt-get install -y python3
fi

exec python3 "$DIR/setup/updater.py" "$@"
