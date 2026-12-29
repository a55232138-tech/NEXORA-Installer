import hashlib, json, os, secrets, time, urllib.error, urllib.request, uuid
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
LICENSE_FILE = BASE / "license.json"
DEVICE_FILE = BASE / "device_id.json"
SUPABASE_URL = "https://iqiindejenmaiofadxtz.supabase.co"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_3Uw0rjL_zw6DDyEPD512Ww_FkVBhkMn"
TIMEOUT_SECONDS = 30


def _atomic_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _device_hash():
    try:
        data = json.loads(DEVICE_FILE.read_text(encoding="utf-8"))
        device_id = data.get("device_id")
        if not isinstance(device_id, str) or len(device_id) < 20:
            raise ValueError()
    except Exception:
        device_id = str(uuid.uuid4()) + secrets.token_hex(16)
        _atomic_json(DEVICE_FILE, {
            "device_id": device_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    return hashlib.sha256(device_id.encode()).hexdigest()


def _rpc(name, payload):
    req = urllib.request.Request(
        SUPABASE_URL + "/rest/v1/rpc/" + name,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "apikey": SUPABASE_PUBLISHABLE_KEY,
            "Authorization": "Bearer " + SUPABASE_PUBLISHABLE_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )

    last_error = None
    # Retry transient TLS/network interruptions with bounded backoff.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
                result = json.loads(response.read(65536).decode())
            if not isinstance(result, dict):
                raise ValueError("پاسخ سرور لایسنس نامعتبر است.")
            return result
        except urllib.error.HTTPError:
            # Authentication/permission/business errors must not be retried.
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < 2:
                print(f"ارتباط امن با سرور ناپایدار است؛ تلاش مجدد {attempt + 1}/2...")
                time.sleep(2 * (attempt + 1))

    raise last_error


def _load():
    try:
        data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data):
    _atomic_json(LICENSE_FILE, data)


def _activate_interactive(device_hash):
    print("برای فعال‌سازی NEXORA، کد لایسنس اختصاصی را وارد کن.")
    try:
        code = input("کد لایسنس: ").strip().upper()
    except (EOFError, KeyboardInterrupt):
        print("\nفعال‌سازی لغو شد.")
        return False
    if not code:
        print("کد لایسنس وارد نشد.")
        return False
    try:
        result = _rpc("redeem_nexora_license", {
            "p_code": code,
            "p_device_hash": device_hash,
        })
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
        print("ارتباط با سرور لایسنس برقرار نشد: " + str(exc))
        return False

    if result.get("ok") is not True:
        errors = {
            "invalid_input": "فرمت کد لایسنس معتبر نیست.",
            "invalid_or_used": "کد لایسنس نامعتبر است یا قبلاً فعال شده است.",
        }
        print(errors.get(result.get("error"), "فعال‌سازی لایسنس ناموفق بود."))
        return False

    data = {
        "code_hash": hashlib.sha256(code.encode()).hexdigest(),
        "device_hash": device_hash,
        "plan": result.get("plan"),
        "expires_at": result.get("expires_at"),
        "is_lifetime": result.get("is_lifetime") is True,
        "activated_at": datetime.now(timezone.utc).isoformat(),
    }
    try:
        _save(data)
    except OSError as exc:
        print("ذخیره وضعیت لایسنس ناموفق بود: " + str(exc))
        return False

    print(
        "لایسنس مادام‌العمر با موفقیت فعال شد."
        if data["is_lifetime"]
        else "اشتراک با موفقیت فعال شد؛ انقضا: " + str(data.get("expires_at"))
    )
    return True


def ensure_license():
    device_hash = _device_hash()
    data = _load()
    code_hash = data.get("code_hash")

    if not isinstance(code_hash, str) or len(code_hash) != 64 or data.get("device_hash") != device_hash:
        return _activate_interactive(device_hash)

    try:
        result = _rpc("check_nexora_device", {
            "p_code_hash": code_hash,
            "p_device_hash": device_hash,
        })
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as exc:
        print("برای بررسی اعتبار اشتراک به اینترنت نیاز است: " + str(exc))
        return False

    if result.get("ok") is not True:
        print("اعتبار لایسنس تأیید نشد: " + str(result.get("error", "unknown")))
        return False

    print(
        "لایسنس مادام‌العمر فعال است."
        if result.get("is_lifetime") is True
        else "اشتراک فعال است؛ انقضا: " + str(result.get("expires_at"))
    )
    return True


def status():
    data = _load()
    if not data.get("code_hash"):
        return {"active": False, "message": "اشتراک هنوز فعال نشده است."}
    return {
        "active": True,
        "plan": data.get("plan"),
        "is_lifetime": data.get("is_lifetime", False),
        "expires_at": data.get("expires_at"),
    }


def is_active():
    return ensure_license()


if __name__ == "__main__":
    print(status())
