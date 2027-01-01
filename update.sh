#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
DEST="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$DEST/.nexora_update_$$"
BACKUP="$DEST/backups/update_$(date +%Y%m%d_%H%M%S)"
FILES="nexora.py worker_entry.py license_manager.py enemy_feature.py love_messages.json requirements.txt start.sh update.sh worker.sh"

[ -d "$DEST" ] || { echo "❌ پوشه نصب NEXORA پیدا نشد."; exit 1; }
cd "$DEST"

# Stop the managed worker automatically so customers need only run update.sh.
if [ -x "$DEST/worker.sh" ]; then
  bash "$DEST/worker.sh" off || true
  sleep 1
fi

if pgrep -af '[p]ython.*(nexora.py|worker_entry.py)' >/dev/null 2>&1; then
  echo "❌ هنوز پردازش سلف فعال است."
  echo "اول اجرا کن: bash worker.sh off"
  echo "بعد دوباره اجرا کن: bash update.sh"
  exit 1
fi

mkdir -p "$TMP" "$BACKUP"
cleanup() { rm -rf "$TMP"; }
trap cleanup EXIT

echo "⬇️ دریافت نسخه جدید..."
for file in $FILES; do
  curl --retry 3 --connect-timeout 20 -fLsS "$BASE_URL/$file?v=$(date +%s)" -o "$TMP/$file"
  test -s "$TMP/$file" || { echo "❌ فایل خالی یا ناقص است: $file"; exit 1; }
done

echo "🔎 بررسی سلامت فایل‌های پایتون..."
python -m py_compile "$TMP/nexora.py" "$TMP/worker_entry.py" "$TMP/license_manager.py" "$TMP/enemy_feature.py"

echo "💾 تهیه نسخه پشتیبان..."
for file in $FILES config.json enemy_data.json license.json device_id.json; do
  [ ! -f "$DEST/$file" ] || cp -p "$DEST/$file" "$BACKUP/$file"
done
for file in "$DEST"/*.session "$DEST"/*.spluspy; do
  [ ! -f "$file" ] || cp -p "$file" "$BACKUP/"
done

echo "📦 جایگزینی فایل‌ها..."
for file in $FILES; do
  mv -f "$TMP/$file" "$DEST/$file"
done
chmod +x "$DEST/start.sh" "$DEST/update.sh" "$DEST/worker.sh"
trap - EXIT
rm -rf "$TMP"

echo "✅ آپدیت و بررسی نحوی با موفقیت انجام شد."
echo "📁 نسخه پشتیبان: $BACKUP"
echo "🚀 در حال روشن‌کردن Worker..."
exec bash "$DEST/worker.sh" on
