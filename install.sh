#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
DEST="$HOME/NEXORA_Customer"
export DEBIAN_FRONTEND=noninteractive

echo "===== آماده‌سازی Termux ====="
pkg update -y
dpkg --configure -a
apt-get -f install -y
pkg upgrade -y
pkg install -y python python-cryptography gdbm libcrypt curl libcurl openssl

echo "===== ترمیم کتابخانه‌های دانلود ====="
apt-get install --reinstall -y curl libcurl openssl

download_file() {
    local url="$1"
    local output="$2"
    local temp="${output}.part"
    rm -f "$temp"

    if curl -fLsS --retry 2 --connect-timeout 20 "$url" -o "$temp"; then
        mv "$temp" "$output"
        return 0
    fi

    rm -f "$temp"
    if command -v wget >/dev/null 2>&1 && wget -q "$url" -O "$temp"; then
        mv "$temp" "$output"
        return 0
    fi

    if python -c 'import urllib.request' >/dev/null 2>&1; then
        python - "$url" "$temp" <<'PY'
import sys
import urllib.request
urllib.request.urlretrieve(sys.argv[1], sys.argv[2])
PY
        mv "$temp" "$output"
        return 0
    fi

    echo "خطا: هیچ روش دانلودی کار نکرد: $url"
    rm -f "$temp"
    return 1
}

echo "===== دریافت فایل‌های NEXORA ====="
mkdir -p "$DEST"
cd "$DEST"

FILES="nexora.py license_manager.py enemy_feature.py love_messages.json config.json enemy_data.json license.json requirements.txt start.sh update.sh"

for file in $FILES; do
    case "$file" in
        license.json|config.json|enemy_data.json)
            if [ -f "$file" ]; then
                echo "حفظ اطلاعات قبلی: $file"
                continue
            fi
            ;;
    esac
    echo "دریافت $file ..."
    download_file "$BASE_URL/$file" "$file"
done

chmod +x start.sh update.sh
python -m py_compile nexora.py license_manager.py enemy_feature.py
echo "نصب فایل‌ها کامل شد."
exec bash start.sh
