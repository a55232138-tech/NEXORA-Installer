#!/data/data/com.termux/files/usr/bin/bash
set -e
cd "$(dirname "$0")"
pkg install -y python python-cryptography
python -m pip install "pydantic==2.12.5" --extra-index-url https://termux-user-repository.github.io/pypi/
python -m pip install -r requirements.txt
exec python -u nexora.py
