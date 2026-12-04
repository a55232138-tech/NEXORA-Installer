#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
DEST="$HOME/NEXORA_Customer"
TMP="$DEST/.nexora_update_$$"
BACKUP="$DEST/backups/update_$(date +%Y%m%d_%H%M%S)"

if [ ! -d "$DEST" ]; then
    echo "پوشه نصب NEXORA پیدا نشد."
    exit 1
fi

if pgrep -af '[p]ython.*nexora.py'; then
    echo "ابتدا ربات را با CTRL+C متوقف کن."
    exit 1
fi

mkdir -p "$TMP" "$BACKUP"
cd "$DEST"

FILES="nexora.py license_manager.py enemy_feature.py love_messages.json requirements.txt start.sh update.sh"

echo "===== دریافت نسخه جدید ====="
for file in $FILES; do
    echo "دریافت $file ..."
    curl --retry 3 -fLsS "$BASE_URL/$file?v=$(date +%s)" -o "$TMP/$file"
    test -s "$TMP/$file"
done

echo "===== بررسی فایل‌های Python ====="
python -m py_compile "$TMP/nexora.py" "$TMP/license_manager.py" "$TMP/enemy_feature.py"

echo "===== پشتیبان‌گیری ====="
for file in $FILES; do
    [ ! -f "$DEST/$file" ] || cp -p "$DEST/$file" "$BACKUP/$file"
done

echo "===== جایگزینی فایل‌ها ====="
for file in $FILES; do
    mv -f "$TMP/$file" "$DEST/$file"
done

rm -rf "$TMP"
chmod +x "$DEST/start.sh" "$DEST/update.sh"

echo "آپدیت با موفقیت انجام شد."
echo "پشتیبان فایل‌های قبلی: $BACKUP"
echo "===== اجرای نسخه جدید ====="
exec bash "$DEST/start.sh"
