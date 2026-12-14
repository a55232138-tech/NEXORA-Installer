#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"
export DEBIAN_FRONTEND=noninteractive
pkg install -y python python-cryptography gdbm libcrypt
python -c 'import sqlite3, ssl, cryptography; print("Python, SQLite, SSL و cryptography سالم هستند.")'
python -m pip install "pydantic==2.12.5" --extra-index-url https://termux-user-repository.github.io/pypi/
python -m pip install -r requirements.txt
python -c 'import spluspy, pydantic, cryptography; print("تمام وابستگی‌های NEXORA آماده‌اند.")'
python -m py_compile nexora.py worker_entry.py license_manager.py enemy_feature.py
exec python -u nexora.py
