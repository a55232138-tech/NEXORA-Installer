#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
cd "$(dirname "$0")"
export DEBIAN_FRONTEND=noninteractive
pkg install -y python python-cryptography gdbm libcrypt
# FFmpeg is required for video-to-video-note conversion.
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "در حال نصب FFmpeg برای تبدیل ویدیو مسیج..."
  pkg install -y ffmpeg
fi
command -v ffmpeg >/dev/null 2>&1 || { echo "نصب FFmpeg ناموفق بود؛ مخازن Termux را بررسی کن."; exit 1; }
ffmpeg -version >/dev/null 2>&1 || { echo "FFmpeg نصب شده اما اجرا نمی‌شود."; exit 1; }
python -c 'import sqlite3, ssl, cryptography; print("Python, SQLite, SSL و cryptography سالم هستند.")'
python -m pip install "pydantic==2.12.5" --extra-index-url https://termux-user-repository.github.io/pypi/
python -m pip install -r requirements.txt
python -c 'import spluspy, pydantic, cryptography; print("تمام وابستگی‌های NEXORA آماده‌اند.")'
python -m py_compile nexora.py worker_entry.py license_manager.py enemy_feature.py
exec python -u nexora.py
