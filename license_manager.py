import json
import base64
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

BASE = Path(__file__).resolve().parent
LICENSE_FILE = BASE / "license.json"

# کلید عمومی هنگام ساخت کلید فروشنده در این قسمت قرار می‌گیرد.
PUBLIC_KEY_B64 = "PzndcsXiL9kvrM6NFa8ZswzIfXh0GodOyB0MAE+GvjU="

DURATIONS = {
    "1m": 30,
    "2m": 60,
    "3m": 90,
    "4m": 120,
    "5m": 150,
    "6m": 180,
    "1y": 365,
}

def now_utc():
    return datetime.now(timezone.utc)

def b64decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

def canonical(payload):
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")

def verify_code(code):
    try:
        parts = str(code).strip().split(".")
        if len(parts) != 3 or parts[0] != "NX1":
            return None

        payload_bytes = b64decode(parts[1])
        signature = b64decode(parts[2])
        payload = json.loads(payload_bytes.decode("utf-8"))

        if canonical(payload) != payload_bytes:
            return None

        if PUBLIC_KEY_B64 == "PUBLIC_KEY_NOT_SET":
            return None

        public_bytes = base64.b64decode(PUBLIC_KEY_B64)
        public_key = Ed25519PublicKey.from_public_bytes(public_bytes)
        public_key.verify(signature, payload_bytes)

        if payload.get("v") != 1:
            return None

        plan = payload.get("plan")
        days = payload.get("days")

        if plan == "custom":
            if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 365:
                return None
        elif plan == "lifetime":
            if days != 0 or payload.get("perpetual") is not True:
                return None
        elif plan in DURATIONS:
            if days != DURATIONS[plan]:
                return None
        else:
            return None

        if not payload.get("id") or not payload.get("nonce"):
            return None

        return payload
    except Exception:
        return None

def load_license():
    try:
        data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None

def save_license(data):
    temp = LICENSE_FILE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temp.replace(LICENSE_FILE)

def activate(code):
    payload = verify_code(code)
    if not payload:
        return False, "کد اشتراک نامعتبر است یا امضای آن تأیید نشد."

    old = load_license() or {}
    if old.get("payload"):
        return False, "این دستگاه قبلاً با یک کد فعال شده است."

    now = now_utc()
    expiry = now + timedelta(days=payload["days"])

    signature = code.strip().split(".")[2]

    data = {
        "payload": payload,
        "signature": signature,
        "activated_at": now.isoformat(),
        "expires_at": expiry.isoformat(),
        "revoked": False,
    }

    try:
        save_license(data)
    except OSError:
        return False, "ذخیره وضعیت اشتراک ناموفق بود."

    return True, (
        "اشتراک با موفقیت فعال شد؛ تاریخ انقضا: "
        + expiry.strftime("%Y-%m-%d %H:%M UTC")
    )

def status():
    data = load_license()

    if not data:
        return {"active": False, "message": "اشتراک هنوز فعال نشده است."}

    if data.get("revoked"):
        return {"active": False, "message": "اشتراک لغو شده است."}

    payload = data.get("payload")
    if not isinstance(payload, dict):
        return {"active": False, "message": "کد اشتراک هنوز وارد نشده است."}

    # امضای دیجیتال لایسنس ذخیره‌شده را دوباره بررسی می‌کنیم.
    try:
        public_bytes = base64.b64decode(PUBLIC_KEY_B64)
        public_key = Ed25519PublicKey.from_public_bytes(public_bytes)
        signature = b64decode(data["signature"])
        public_key.verify(signature, canonical(payload))

        if payload.get("v") != 1:
            raise ValueError()
        if payload.get("plan") not in DURATIONS:
            raise ValueError()
        if payload.get("days") != DURATIONS[payload["plan"]]:
            raise ValueError()

        issued_at = payload.get("issued")
        if not isinstance(issued_at, str):
            raise ValueError()

        start = datetime.fromisoformat(data["activated_at"])
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)

        # مدت از زمان اولین فعال‌سازی محاسبه می‌شود.
        expiry = start + timedelta(days=payload["days"])
        now = now_utc()
    except Exception:
        return {"active": False, "message": "اطلاعات اشتراک نامعتبر است."}

    if now >= expiry:
        return {
            "active": False,
            "message": "مدت اشتراک به پایان رسیده است.",
            "expires_at": expiry.strftime("%Y-%m-%d %H:%M UTC"),
            "days_left": 0,
        }

    remaining = expiry - now
    return {
        "active": True,
        "message": "اشتراک فعال است.",
        "plan": payload["plan"],
        "expires_at": expiry.strftime("%Y-%m-%d %H:%M UTC"),
        "days_left": remaining.days,
    }

def is_active():
    return status()["active"]

if __name__ == "__main__":
    print("مدیریت اشتراک آفلاین NEXORA")
    print(status()["message"])
