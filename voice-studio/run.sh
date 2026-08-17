#!/usr/bin/env bash
# Script launcher untuk Voice Studio

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Jika ada virtualenv, aktifkan terlebih dahulu
if [ -d ".venv" ] && [ -f ".venv/bin/activate" ]; then
    source .venv/bin/activate
fi

# Jalankan aplikasi dengan argumen yang diberikan (default GUI)
python3 main.py "$@"
