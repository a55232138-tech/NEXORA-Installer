#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
DEST="$HOME/NEXORA_Customer"
export DEBIAN_FRONTEND=noninteractive
pkg update -y; dpkg --configure -a; apt-get -f install -y; pkg upgrade -y
pkg install -y python python-cryptography gdbm libcrypt curl libcurl openssl ffmpeg
# FFmpeg is required for video-to-video-note conversion.
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "در حال نصب FFmpeg برای تبدیل ویدیو مسیج..."
  pkg install -y ffmpeg
fi
command -v ffmpeg >/dev/null 2>&1 || { echo "نصب FFmpeg ناموفق بود؛ مخازن Termux را بررسی کن."; exit 1; }
ffmpeg -version >/dev/null 2>&1 || { echo "FFmpeg نصب شده اما اجرا نمی‌شود."; exit 1; }
apt-get install --reinstall -y curl libcurl openssl
fetch(){ local url="$1" output="$2"
 local tmp="${output}.part"; rm -f "$tmp"; if curl -fLsS --retry 2 --connect-timeout 20 "$url" -o "$tmp"; then mv "$tmp" "$output"; return 0; fi; if command -v wget >/dev/null 2>&1 && wget -q "$url" -O "$tmp"; then mv "$tmp" "$output"; return 0; fi; echo "دانلود ناموفق: $url"; rm -f "$tmp"; return 1; }
mkdir -p "$DEST"; cd "$DEST"
FILES="nexora.py worker_entry.py license_manager.py enemy_feature.py love_messages.json config.json enemy_data.json license.json requirements.txt start.sh update.sh worker.sh"
for file in $FILES; do case "$file" in license.json|config.json|enemy_data.json|device_id.json) [ -f "$file" ] && { echo "حفظ اطلاعات قبلی: $file"; continue; };; esac; echo "دریافت $file ..."; fetch "$BASE_URL/$file" "$file"; done
chmod +x start.sh update.sh worker.sh
python -m py_compile nexora.py worker_entry.py license_manager.py enemy_feature.py
echo "نصب فایل‌ها کامل شد."; exec bash start.sh
