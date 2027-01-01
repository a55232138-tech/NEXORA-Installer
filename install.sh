#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
# نصب مجدد به‌صورت پیش‌فرض همان پوشه را به‌روزرسانی می‌کند تا لایسنس قبلی حفظ شود.
# فقط با NEXORA_NEW_ACCOUNT=1 پوشه مستقل اکانت دوم/بعدی ساخته می‌شود.
PRIMARY_DEST="$HOME/NEXORA_Customer"
if [ -n "${NEXORA_INSTALL_DIR:-}" ]; then
  DEST="${NEXORA_INSTALL_DIR/#\~/$HOME}"
elif [ "${NEXORA_NEW_ACCOUNT:-0}" = "1" ]; then
  INDEX=2
  while [ -e "$HOME/NEXORA_Customer_$INDEX" ]; do INDEX=$((INDEX + 1)); done
  DEST="$HOME/NEXORA_Customer_$INDEX"
else
  DEST="$PRIMARY_DEST"
fi
export DEBIAN_FRONTEND=noninteractive
echo "مسیر نصب این اکانت: $DEST"
echo "در حال آماده‌سازی محیط Termux..."
if ! pkg update -y; then echo "خطا در به‌روزرسانی مخازن Termux؛ اینترنت و مخازن را بررسی کن."; exit 1; fi
dpkg --configure -a || true
pkg install -y python python-pip python-cryptography gdbm libcrypt curl libcurl openssl
# FFmpeg is optional; its absence must not prevent the bot from starting.
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "در حال تلاش برای نصب اختیاری FFmpeg..."
  pkg install -y ffmpeg || echo "⚠️ FFmpeg نصب نشد؛ ربات بدون قابلیت‌های وابسته به FFmpeg ادامه می‌دهد."
fi
command -v python >/dev/null 2>&1 || { echo "❌ پایتون نصب نشد."; exit 1; }
python -m pip --version >/dev/null 2>&1 || { echo "❌ pip در پایتون موجود نیست؛ بسته python-pip را نصب کن."; exit 1; }
fetch(){ local url="$1" output="$2"
 local tmp="${output}.part"; rm -f "$tmp"; if curl -fLsS --retry 2 --connect-timeout 20 "$url" -o "$tmp"; then mv "$tmp" "$output"; return 0; fi; if command -v wget >/dev/null 2>&1 && wget -q "$url" -O "$tmp"; then mv "$tmp" "$output"; return 0; fi; echo "دانلود ناموفق: $url"; rm -f "$tmp"; return 1; }
mkdir -p "$DEST"; cd "$DEST"
# حساب‌های جداگانه روی یک دستگاه از مجوز همان دستگاه استفاده می‌کنند؛ نشست‌ها جدا می‌مانند.
if [ "$DEST" != "$PRIMARY_DEST" ] && [ -d "$PRIMARY_DEST" ]; then
  for entitlement in license.json device_id.json; do
    if [ ! -s "$DEST/$entitlement" ] && [ -s "$PRIMARY_DEST/$entitlement" ]; then
      cp -p "$PRIMARY_DEST/$entitlement" "$DEST/$entitlement"
      echo "مجوز دستگاه از نصب اصلی حفظ شد: $entitlement"
    fi
  done
fi
FILES="nexora.py worker_entry.py license_manager.py enemy_feature.py love_messages.json config.json enemy_data.json license.json requirements.txt start.sh update.sh worker.sh"
for file in $FILES; do case "$file" in license.json|config.json|enemy_data.json|device_id.json) [ -f "$file" ] && { echo "حفظ اطلاعات قبلی: $file"; continue; };; esac; echo "دریافت $file ..."; fetch "$BASE_URL/$file" "$file"; done
chmod +x start.sh update.sh worker.sh
python -m py_compile nexora.py worker_entry.py license_manager.py enemy_feature.py
echo "نصب فایل‌ها کامل شد؛ بررسی وابستگی‌ها و راه‌اندازی..."; exec bash start.sh
