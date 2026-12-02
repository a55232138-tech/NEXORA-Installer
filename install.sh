#!/data/data/com.termux/files/usr/bin/bash
set -e

BASE_URL="https://raw.githubusercontent.com/a55232138-tech/NEXORA-Installer/main"
DEST="$HOME/NEXORA_Customer"

pkg install -y curl python
mkdir -p "$DEST"
cd "$DEST"

FILES="nexora.py license_manager.py enemy_feature.py love_messages.json config.json enemy_data.json license.json requirements.txt start.sh"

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
    curl -fLsS "$BASE_URL/$file" -o "$file"
done

chmod +x start.sh
echo "نصب فایل‌ها کامل شد."
exec bash start.sh
