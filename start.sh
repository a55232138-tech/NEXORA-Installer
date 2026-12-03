#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"
export DEBIAN_FRONTEND=noninteractive

echo "===== بررسی بسته‌های Termux ====="
pkg install -y python python-cryptography gdbm libcrypt

echo "===== بررسی Python ====="
python --version
python -c 'import sqlite3, ssl, cryptography; print("Python, SQLite, SSL و cryptography سالم هستند.")'

echo "===== نصب وابستگی‌ها ====="
python -m pip install "pydantic==2.12.5" --extra-index-url https://termux-user-repository.github.io/pypi/
python -m pip install -r requirements.txt

echo "===== بررسی نهایی ====="
python -c 'import spluspy, pydantic, cryptography; print("تمام وابستگی‌های NEXORA آماده‌اند.")'
python -m py_compile nexora.py license_manager.py enemy_feature.py

echo "===== اجرای NEXORA ====="
exec python -u nexora.py
