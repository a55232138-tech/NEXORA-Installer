#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail
BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"; DEST="$HOME/NEXORA_Customer"; TMP="$DEST/.nexora_update_$$"; BACKUP="$DEST/backups/update_$(date +%Y%m%d_%H%M%S)"
[ -d "$DEST" ] || { echo "پوشه نصب NEXORA پیدا نشد."; exit 1; }
if pgrep -af '[p]ython.*(nexora.py|worker_entry.py)'; then echo "ابتدا Worker را متوقف کن: bash worker.sh off"; exit 1; fi
mkdir -p "$TMP" "$BACKUP"; cd "$DEST"
# FFmpeg is required for video-to-video-note conversion.
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "در حال نصب FFmpeg برای تبدیل ویدیو مسیج..."
  pkg install -y ffmpeg
fi
command -v ffmpeg >/dev/null 2>&1 || { echo "نصب FFmpeg ناموفق بود؛ مخازن Termux را بررسی کن."; exit 1; }
ffmpeg -version >/dev/null 2>&1 || { echo "FFmpeg نصب شده اما اجرا نمی‌شود."; exit 1; }
FILES="nexora.py worker_entry.py license_manager.py enemy_feature.py love_messages.json requirements.txt start.sh update.sh worker.sh"
for file in $FILES; do curl --retry 3 -fLsS "$BASE_URL/$file?v=$(date +%s)" -o "$TMP/$file"; test -s "$TMP/$file"; done
python -m py_compile "$TMP/nexora.py" "$TMP/worker_entry.py" "$TMP/license_manager.py" "$TMP/enemy_feature.py"
for file in $FILES config.json enemy_data.json license.json device_id.json nexora_session.session; do [ ! -f "$DEST/$file" ] || cp -p "$DEST/$file" "$BACKUP/$file"; done
for file in $FILES; do mv -f "$TMP/$file" "$DEST/$file"; done
rm -rf "$TMP"; chmod +x "$DEST/start.sh" "$DEST/update.sh" "$DEST/worker.sh"
echo "آپدیت انجام شد. پشتیبان: $BACKUP"; exec bash "$DEST/start.sh"
