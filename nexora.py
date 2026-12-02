import asyncio
import json
import logging
import os
import random
import time
from pathlib import Path
from datetime import datetime

import spluspy
import enemy_feature
import license_manager as lm
import sales_manager
from spluspy import events

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"

DEFAULT_CONFIG = {
    "prefix": ".",
    "self_enabled": True,
    "monshi_enabled": True,
    "monshi_text": "الان در دسترس نیستم؛ بعداً جواب می‌دم.",
    "smart_monshi": False,
    "smart_text": "پیامت رو دیدم؛ در اولین فرصت جواب می‌دم.",
    "reply_once_per_chat": True,
    "blocked_users": [],
    "profile_clock_enabled": False,
    "profile_clock_original_first_name": "",
    "profile_clock_original_last_name": "",
    "profile_clock_last_written_first_name": "",
    "banner_enabled": False,
    "banner_text": "",
    "banner_interval_minutes": 60,
    "banner_groups": [],
    "private_banner_users": [],
    "love_enabled": False,
    "love_target_id": ""
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

def load_config():
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return {**DEFAULT_CONFIG, **data}
        except (json.JSONDecodeError, OSError):
            logging.warning("تنظیمات خراب بود؛ تنظیمات پیش‌فرض بارگذاری شد.")
    return DEFAULT_CONFIG.copy()

def save_config():
    CONFIG_FILE.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

config = load_config()

# LOVE_FEATURE_V1
LOVE_MESSAGES_FILE = BASE / "love_messages.json"
love_last_reply = {}

def load_love_messages():
    try:
        data = json.loads(LOVE_MESSAGES_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item.strip() for item in data
                    if isinstance(item, str) and item.strip()]
    except (OSError, json.JSONDecodeError):
        logging.exception("خواندن فایل پیام‌های عشق ناموفق بود.")
    return []

os.chdir(Path(__file__).resolve().parent)
client = spluspy.Client("nexora_session")
answered_chats = set()

clock_task = None
clock_lock = asyncio.Lock()

banner_task = None
banner_lock = asyncio.Lock()


async def banner_loop():
    """ارسال بنر فقط به گروه‌هایی که کاربر صریحاً مجاز کرده است."""
    while config.get("banner_enabled", False):
        message = str(config.get("banner_text", "")).strip()
        groups = list(config.get("banner_groups", []))

        if message and groups:
            for group_id in groups:
                if not config.get("banner_enabled", False):
                    break
                try:
                    await client.send_message(int(group_id), message)
                    logging.info("بنر به گروه %s ارسال شد.", group_id)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logging.exception(
                        "ارسال بنر به گروه %s ناموفق بود.", group_id
                    )

        minutes = config.get("banner_interval_minutes", 60)
        try:
            minutes = max(1, min(10080, int(minutes)))
        except (TypeError, ValueError):
            minutes = 60

        await asyncio.sleep(minutes * 60)


async def start_banner_loop():
    global banner_task

    async with banner_lock:
        if not config.get("banner_enabled", False):
            return False
        if not str(config.get("banner_text", "")).strip():
            return False
        if not config.get("banner_groups", []):
            return False

        if banner_task is None or banner_task.done():
            banner_task = asyncio.create_task(banner_loop())
        return True


async def stop_banner_loop():
    global banner_task

    config["banner_enabled"] = False
    save_config()

    async with banner_lock:
        task = banner_task
        banner_task = None

    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass



def bold_clock(value):
    return value.translate(str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"))


def remove_clock_prefix(name):
    name = name or ""
    digits = "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"
    if (
        len(name) >= 6
        and all(ch in digits for ch in name[:2])
        and name[2] == ":"
        and all(ch in digits for ch in name[3:5])
        and name[5] == " "
    ):
        return name[6:].lstrip()
    return name


async def update_profile_clock():
    while config.get("profile_clock_enabled", False):
        try:
            now = datetime.now().astimezone()
            clock = bold_clock(now.strftime("%H:%M"))

            async with clock_lock:
                me = await client.get_me()
                if me is None:
                    raise RuntimeError("اطلاعات حساب دریافت نشد.")

                current_first = getattr(me, "first_name", None) or ""
                current_last = getattr(me, "last_name", None) or ""
                last_written = config.get(
                    "profile_clock_last_written_first_name", ""
                )

                # اگر نام را خودت عوض کرده باشی، نام جدید را مبنا قرار بده.
                if not last_written or current_first != last_written:
                    new_base = remove_clock_prefix(current_first)
                    if new_base:
                        config["profile_clock_original_first_name"] = new_base
                    config["profile_clock_original_last_name"] = current_last
                    save_config()

                base_first = config.get("profile_clock_original_first_name", "")
                if not base_first or base_first == "..":
                    raise RuntimeError(
                        "نام پایه معتبر نیست؛ برای جلوگیری از تغییر اشتباه نام، ساعت متوقف نشد."
                    )

                display_name = f"{clock} {base_first}"
                await client.update_profile(
                    first_name=display_name,
                    last_name=config.get("profile_clock_original_last_name", "")
                )

                config["profile_clock_last_written_first_name"] = display_name
                save_config()

            await asyncio.sleep(max(5, 60 - now.second + 1))

        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("به‌روزرسانی ساعت پروفایل ناموفق بود.")
            await asyncio.sleep(60)


async def start_profile_clock():
    global clock_task
    if clock_task is None or clock_task.done():
        clock_task = asyncio.create_task(update_profile_clock())


async def stop_profile_clock(restore=True):
    global clock_task

    config["profile_clock_enabled"] = False
    save_config()

    task = clock_task
    clock_task = None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    if not restore:
        return

    try:
        async with clock_lock:
            me = await client.get_me()
            if me is None:
                raise RuntimeError("اطلاعات حساب دریافت نشد.")

            current_first = getattr(me, "first_name", None) or ""
            current_last = getattr(me, "last_name", None) or ""
            last_written = config.get(
                "profile_clock_last_written_first_name", ""
            )

            if last_written and current_first == last_written:
                # نام تغییر نکرده؛ فقط پیشوند ساعت را حذف کن.
                final_first = remove_clock_prefix(current_first)
            else:
                # نام هنگام روشن‌بودن ساعت تغییر کرده؛ نام جدید را نگه دار.
                final_first = remove_clock_prefix(current_first)

            if not final_first:
                final_first = config.get("profile_clock_original_first_name", "")

            if not final_first or final_first == "..":
                raise RuntimeError(
                    "نام نهایی معتبر نیست؛ برای جلوگیری از بازنویسی اشتباه، نام تغییر نکرد."
                )

            await client.update_profile(
                first_name=final_first,
                last_name=current_last
            )

            config["profile_clock_original_first_name"] = final_first
            config["profile_clock_original_last_name"] = current_last
            config["profile_clock_last_written_first_name"] = ""
            save_config()

    except Exception:
        logging.exception("خاموش‌کردن ساعت یا حفظ نام پروفایل ناموفق بود.")


HELP = """𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅
━━━━━━━━━━━━━━━━━━━━
✦ پنل مدیریت متنی

【 عمومی 】
.help                 راهنما
.پنل                  نمایش پنل
.پینگ                 بررسی فعال بودن
.ساعت                 ساعت و تاریخ
.وضعیت                نمایش وضعیت
.ساعت‌اسم روشن         ساعت جلوی نام روشن
.ساعت‌اسم خاموش        بازگردانی نام اصلی
.مسدود شناسه           مسدودکردن کاربر
.رفع شناسه             رفع مسدودی کاربر
.مسدودها                نمایش فهرست مسدودها
.اطلاعات                اطلاعات کاربر با ریپلای
.اطلاعات آیدی           اطلاعات کاربر با آیدی عددی

【 مدیریت حساب 】
.دستیار روشن          فعال‌سازی دستیار
.دستیار خاموش         غیرفعال‌سازی دستیار
.پیشوند !             تغییر پیشوند

【 ابزارهای جدید 】
.اسپم تعداد متن          ارسال پیام با فاصله تنظیم‌شده
.توقف اسپم               توقف ارسال پیام
.اسم نام جدید          تغییر نام حساب
.بیو متن جدید          تغییر بیو
.پاسخ خودکار روشن      روشن‌کردن پاسخ خودکار
.پاسخ خودکار خاموش     خاموش‌کردن پاسخ خودکار
.سین خودکار روشن       فعال‌کردن سین خودکار
.سین خودکار خاموش      غیرفعال‌کردن سین خودکار
.آهنگ مسیر فایل        ارسال فایل صوتی
.ویدیو مسیر فایل       ارسال ویدیو گرد

【 منشی خودکار 】
.منشی روشن            روشن کردن منشی
.منشی خاموش           خاموش کردن منشی
.متن‌منشی متن         تغییر متن منشی
.هوشمند روشن          فعال‌سازی پاسخ آزمایشی
.هوشمند خاموش         غیرفعال‌سازی پاسخ آزمایشی
.متن‌هوشمند متن       تغییر متن پاسخ آزمایشی

━━━━━━━━━━━━━━━━━━━━
【 بنر خودکار 】
.بنر تنظیم             تنظیم متن با ریپلای
.بنر فاصله ۳۰          فاصله ارسال برحسب دقیقه
.بنر گروه افزودن       مجازکردن گروه فعلی
.بنر گروه حذف          حذف گروه فعلی از فهرست مجاز
.بنر گروه‌ها            نمایش گروه‌های مجاز
.بنر روشن              روشن‌کردن ارسال
.بنر خاموش             توقف ارسال
.بنر وضعیت             نمایش وضعیت
.بنر پیوی ارسال        ارسال پیام ریپلای‌شده به اعضای مجاز
.بنر پیوی افزودن    افزودن پیوی فعلی به فهرست
.بنر پیوی حذف       حذف پیوی فعلی از فهرست
.بنر پیوی لیست      نمایش تعداد پیوی‌های ثبت‌شده
.بنر پیوی پاکسازی   پاک‌کردن فهرست پیوی‌ها
.بنر پیوی وضعیت        نمایش تعداد اعضای پیوی

【 عضویت بنر پیوی 】
.پیوی عضویت            فعال‌کردن دریافت بنر
.پیوی لغو              لغو دریافت بنر

【 پاسخ عاشقانه 】
.تنظیم عشق             افزودن فرد با ریپلای روی پیام او
.عشق افراد             نمایش فهرست افراد انتخاب‌شده
.عشق حذف               حذف فرد با ریپلای روی پیام او
.عشق روشن              فعال‌کردن پاسخ عاشقانه
.عشق خاموش             غیرفعال‌کردن پاسخ عاشقانه
.عشق وضعیت             نمایش وضعیت و تعداد افراد
.عشق متن               نمایش نمونه پیام‌های عاشقانه
.عشق پاکسازی           حذف همه افراد و خاموش‌کردن قابلیت

【 مدیریت دشمن‌ها 】
.تنظیم دشمن (با ریپلای)
.حذف دشمن (با ریپلای)
.لیست دشمن
.افزودن فحش متن دلخواه
.حذف فحش متن دلخواه
.لیست فحش
.پاکسازی فحش
.فحش روشن
.فحش خاموش
.وضعیت دشمن


"""

spam_tasks = {}


@client.on_message()
async def on_message(client, event):
    try:
        if not lm.is_active():
            logging.error("اشتراک معتبر نیست؛ ربات متوقف می‌شود.")
            try:
                client.disconnect()
            except Exception:
                logging.exception("قطع اتصال ناموفق بود.")
            return

        text = (getattr(event, "raw_text", None) or "").strip()

        chat_id = getattr(event, "chat_id", None)

        prefix = config["prefix"]
        is_outgoing = bool(getattr(event, "out", False))

        # Commands are handled only for messages sent by this account.
        if is_outgoing and text.startswith(prefix):
            if not config["self_enabled"]:
                return

            command_text = text[len(prefix):].strip()

            if command_text == "اطلاعات" or command_text.startswith("اطلاعات "):
                parts = command_text.split(maxsplit=1)
                target_id = None

                if len(parts) == 2:
                    raw_id = parts[1].strip()
                    if raw_id.isdigit():
                        target_id = int(raw_id)
                    else:
                        await event.reply(
                            "آیدی باید عددی باشد. نمونه: .اطلاعات 123456789"
                        )
                        return
                else:
                    reply_message = None
                    get_reply = getattr(event, "get_reply_message", None)

                    if callable(get_reply):
                        try:
                            reply_message = await get_reply()
                        except Exception:
                            logging.exception("خواندن پیام ریپلای ناموفق بود.")

                    if reply_message is not None:
                        candidates = [
                            getattr(reply_message, "sender_id", None),
                            getattr(
                                getattr(reply_message, "message", None),
                                "sender_id", None
                            ),
                        ]

                        for candidate in candidates:
                            if isinstance(candidate, int):
                                target_id = candidate
                                break
                            if isinstance(candidate, str) and candidate.isdigit():
                                target_id = int(candidate)
                                break

                    if target_id is None:
                        await event.reply(
                            "روی پیام کاربر ریپلای کن و .اطلاعات بزن، "
                            "یا از .اطلاعات آیدی_عددی استفاده کن."
                        )
                        return

                try:
                    user = await client.get_user(target_id)

                    if user is None:
                        await event.reply(
                            "اطلاعات این کاربر دریافت نشد؛ آیدی یا دسترسی را بررسی کن."
                        )
                        return

                    first_name = (
                        getattr(user, "first_name", None)
                        or getattr(user, "name", None)
                        or getattr(user, "title", None)
                        or "نامشخص"
                    )
                    last_name = getattr(user, "last_name", None)
                    username = getattr(user, "username", None)
                    actual_id = getattr(user, "id", target_id)
                    is_bot = getattr(user, "bot", None)
                    verified = getattr(user, "verified", None)

                    lines = [
                        "𝐍𝐄𝐗𝐎𝐑𝐀 | اطلاعات کاربر",
                        f"نام: {first_name}",
                    ]

                    if last_name:
                        lines.append(f"نام خانوادگی: {last_name}")

                    lines.append(f"آیدی: {actual_id}")

                    if username:
                        lines.append(f"نام کاربری: @{str(username).lstrip('@')}")

                    if is_bot is not None:
                        lines.append(
                            f"ربات: {'بله' if is_bot else 'خیر'}"
                        )

                    if verified is not None:
                        lines.append(
                            f"تأییدشده: {'بله' if verified else 'خیر'}"
                        )

                    await event.reply("\n".join(lines))

                except Exception:
                    logging.exception("دریافت اطلاعات کاربر ناموفق بود.")
                    await event.reply(
                        "دریافت اطلاعات ناموفق بود. ممکن است آیدی در دسترس "
                        "نباشد یا API اجازهٔ دریافت اطلاعات را ندهد."
                    )

                return

            # دستورات بنر خودکار
            if command_text == "بنر" or command_text.startswith("بنر "):
                banner_command = command_text[len("بنر"):].strip()
                group_id = getattr(event, "chat_id", None)

                is_group = getattr(event, "is_group", False)
                if callable(is_group):
                    try:
                        is_group = is_group()
                    except Exception:
                        is_group = False

                if banner_command in (
                    "پیوی افزودن",
                    "پیوی حذف",
                    "پیوی لیست",
                    "پیوی پاکسازی",
                ):
                    is_private = getattr(event, "is_private", False)
                    if callable(is_private):
                        try:
                            is_private = is_private()
                        except Exception:
                            is_private = False

                    if not is_private or group_id is None:
                        await event.reply(
                            "این دستور را داخل پیوی مخاطب اجرا کن، نه گروه."
                        )
                        return

                    users = config.setdefault("private_banner_users", [])
                    current_id = str(group_id)
                    users = [str(uid) for uid in users]

                    if banner_command == "پیوی افزودن":
                        if current_id in users:
                            await event.reply(
                                "این پیوی از قبل در فهرست وجود دارد."
                            )
                        else:
                            users.append(current_id)
                            config["private_banner_users"] = users
                            save_config()
                            await event.reply(
                                "این پیوی به فهرست ارسال بنر اضافه شد."
                            )

                    elif banner_command == "پیوی حذف":
                        if current_id not in users:
                            await event.reply(
                                "این پیوی در فهرست وجود ندارد."
                            )
                        else:
                            config["private_banner_users"] = [
                                uid for uid in users if uid != current_id
                            ]
                            save_config()
                            await event.reply(
                                "این پیوی از فهرست ارسال بنر حذف شد."
                            )

                    elif banner_command == "پیوی لیست":
                        await event.reply(
                            f"تعداد پیوی‌های ثبت‌شده: {len(users)}"
                        )

                    elif banner_command == "پیوی پاکسازی":
                        config["private_banner_users"] = []
                        save_config()
                        await event.reply(
                            "فهرست پیوی‌های ثبت‌شده پاک شد."
                        )

                    return

                if banner_command == "پیوی ارسال":
                    users = list(config.get("private_banner_users", []))
                    reply_message = None
                    get_reply = getattr(event, "get_reply_message", None)

                    if callable(get_reply):
                        try:
                            reply_message = await get_reply()
                        except Exception:
                            logging.exception("خواندن پیام ریپلای‌شده ناموفق بود.")

                    message = ""
                    if reply_message is not None:
                        message = (
                            getattr(reply_message, "raw_text", None)
                            or getattr(reply_message, "message", None)
                            or ""
                        ).strip()

                    if not message:
                        await event.reply(
                            "روی یک پیام متنی ریپلای کن و بنویس: .بنر پیوی ارسال"
                        )
                    elif not users:
                        await event.reply(
                            "فهرست گیرنده‌ها خالی است؛ کاربران باید ابتدا "
                            ".پیوی عضویت را در پیوی حساب بفرستند."
                        )
                    else:
                        sent = 0
                        failed = 0
                        await event.reply(
                            f"ارسال به {len(users)} عضو شروع شد؛ لطفاً صبر کن."
                        )

                        for uid in users:
                            try:
                                await client.send_message(int(uid), message)
                                sent += 1
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                failed += 1
                                logging.warning(
                                    "ارسال بنر پیوی به شناسه %s ناموفق بود.",
                                    uid
                                )
                            await asyncio.sleep(1)

                        await event.reply(
                            "گزارش ارسال بنر پیوی\n"
                            f"موفق: {sent}\n"
                            f"ناموفق: {failed}"
                        )

                elif banner_command == "پیوی وضعیت":
                    users = config.get("private_banner_users", [])
                    await event.reply(
                        "وضعیت بنر پیوی\\n"
                        f"تعداد اعضای مجاز: {len(users)}"
                    )

                elif banner_command == "تنظیم":
                    reply_message = None
                    get_reply = getattr(event, "get_reply_message", None)

                    if callable(get_reply):
                        try:
                            reply_message = await get_reply()
                        except Exception:
                            logging.exception("دریافت پیام ریپلای‌شده ناموفق بود.")

                    banner_text = ""
                    if reply_message is not None:
                        banner_text = (
                            getattr(reply_message, "raw_text", None)
                            or getattr(reply_message, "message", None)
                            or ""
                        ).strip()

                    if not banner_text:
                        await event.reply(
                            "روی یک پیام متنی ریپلای کن و بنویس: .بنر تنظیم"
                        )
                    else:
                        config["banner_text"] = banner_text
                        save_config()
                        await event.reply("متن بنر ذخیره شد.")

                elif banner_command.startswith("فاصله "):
                    value = banner_command[len("فاصله "):].strip()
                    try:
                        minutes = int(value)
                        if not 1 <= minutes <= 10080:
                            raise ValueError
                        config["banner_interval_minutes"] = minutes
                        save_config()
                        await event.reply(
                            f"فاصله ارسال بنر روی {minutes} دقیقه تنظیم شد."
                        )
                    except ValueError:
                        await event.reply(
                            "فاصله باید عددی بین ۱ تا ۱۰۰۸۰ دقیقه باشد."
                        )

                elif banner_command == "گروه افزودن":
                    if not is_group or group_id is None:
                        await event.reply(
                            "برای افزودن گروه، این دستور را داخل همان گروه اجرا کن."
                        )
                    else:
                        groups = config.setdefault("banner_groups", [])
                        group_id = str(group_id)
                        if group_id in [str(item) for item in groups]:
                            await event.reply("این گروه از قبل مجاز است.")
                        else:
                            groups.append(group_id)
                            save_config()
                            await event.reply(
                                "این گروه به فهرست مجاز بنر اضافه شد."
                            )

                elif banner_command == "گروه حذف":
                    if not is_group or group_id is None:
                        await event.reply(
                            "برای حذف گروه، این دستور را داخل همان گروه اجرا کن."
                        )
                    else:
                        group_id = str(group_id)
                        groups = config.setdefault("banner_groups", [])
                        updated = [
                            item for item in groups if str(item) != group_id
                        ]
                        if len(updated) == len(groups):
                            await event.reply("این گروه در فهرست مجاز نیست.")
                        else:
                            config["banner_groups"] = updated
                            save_config()
                            await event.reply(
                                "این گروه از فهرست مجاز بنر حذف شد."
                            )

                elif banner_command == "گروه‌ها":
                    groups = config.get("banner_groups", [])
                    listing = "\n".join(f"• {item}" for item in groups)
                    await event.reply(
                        "گروه‌های مجاز بنر:\n"
                        + (listing or "هنوز گروهی مجاز نشده است.")
                    )

                elif banner_command == "روشن":
                    if not str(config.get("banner_text", "")).strip():
                        await event.reply(
                            "ابتدا متن را با ریپلای و دستور .بنر تنظیم مشخص کن."
                        )
                    elif not config.get("banner_groups", []):
                        await event.reply(
                            "ابتدا داخل گروه موردنظر دستور .بنر گروه افزودن را اجرا کن."
                        )
                    else:
                        config["banner_enabled"] = True
                        save_config()
                        started = await start_banner_loop()
                        if started:
                            await event.reply(
                                "ارسال خودکار بنر روشن شد. فقط گروه‌های مجاز هدف هستند."
                            )
                        else:
                            config["banner_enabled"] = False
                            save_config()
                            await event.reply("چرخه بنر شروع نشد؛ تنظیمات را بررسی کن.")

                elif banner_command == "خاموش":
                    await stop_banner_loop()
                    await event.reply("ارسال خودکار بنر خاموش شد.")

                elif banner_command == "وضعیت":
                    await event.reply(
                        "وضعیت بنر خودکار\n"
                        f"وضعیت: {'روشن' if config.get('banner_enabled') else 'خاموش'}\n"
                        f"فاصله: {config.get('banner_interval_minutes', 60)} دقیقه\n"
                        f"تعداد گروه‌های مجاز: {len(config.get('banner_groups', []))}\n"
                        f"متن تنظیم شده: {'بله' if config.get('banner_text') else 'خیر'}"
                    )

                else:
                    await event.reply(
                        "دستورهای بنر:\n"
                        ".بنر تنظیم (با ریپلای به پیام متنی)\n"
                        ".بنر فاصله ۳۰\n"
                        ".بنر گروه افزودن (داخل گروه)\n"
                        ".بنر گروه حذف (داخل گروه)\n"
                        ".بنر گروه‌ها\n"
                        ".بنر روشن\n"
                        ".بنر خاموش\n"
                        ".بنر وضعیت"
                    )
                return

            # LOVE_FEATURE_V1: تنظیمات عشق
            if command_text == "تنظیم عشق":
                get_reply = getattr(event, "get_reply_message", None)
                reply_message = None
                if callable(get_reply):
                    try:
                        reply_message = await get_reply()
                    except Exception:
                        logging.exception("خواندن پیام برای تنظیم عشق ناموفق بود.")

                if reply_message is None:
                    await event.reply(
                        "برای تنظیم عشق، روی پیام شخص موردنظر ریپلای کن و بنویس: "
                        ".تنظیم عشق"
                    )
                    return

                sender = getattr(reply_message, "sender", None)
                uid = getattr(sender, "id", None)
                if uid is None:
                    uid = getattr(reply_message, "sender_id", None)

                if uid is None:
                    await event.reply("شناسه فرستنده پیام ریپلای‌شده پیدا نشد.")
                    return

                my_id = None
                try:
                    me = await client.get_me()
                    my_id = getattr(me, "id", None)
                except Exception:
                    logging.exception("بررسی شناسه حساب ناموفق بود.")

                if my_id is not None and str(uid) == str(my_id):
                    await event.reply("نمی‌توانی حساب خودت را هدف عشق انتخاب کنی.")
                    return

                targets = config.get("love_target_ids", [])
                if not isinstance(targets, list):
                    targets = []
                targets = [str(x) for x in targets if str(x).strip()]

                old_id = str(config.get("love_target_id", "")).strip()
                if old_id and old_id not in targets:
                    targets.append(old_id)

                if str(uid) not in targets:
                    targets.append(str(uid))

                config["love_target_ids"] = list(dict.fromkeys(targets))
                config["love_target_id"] = (
                    config["love_target_ids"][0]
                    if config["love_target_ids"] else ""
                )
                save_config()

                first_name = getattr(sender, "first_name", None)
                last_name = getattr(sender, "last_name", None)
                username = getattr(sender, "username", None)

                display_name = "عزیزِ ناشناس"
                if first_name:
                    display_name = str(first_name).strip()
                    if last_name:
                        display_name += " " + str(last_name).strip()
                elif username:
                    display_name = "@" + str(username).strip()

                welcome_text = (
                    "╭━━━━━━━ ♡ ━━━━━━━╮\n"
                    "       💌 عشق جدید ثبت شد 💌\n"
                    "╰━━━━━━━ ♡ ━━━━━━━╯\n\n"
                    f"🌹 اسم عزیز دلم: {display_name}\n"
                    "💖 از امروز، یک نفر ویژه انتخاب شده!\n"
                    "🦋 پیام‌های عاشقانه آماده‌ی ارسال‌اند.\n\n"
                    "╭━━━━━━━ ♡ ━━━━━━━╮\n"
                    "💌 فعال‌سازی: .عشق روشن\n"
                    "💗 وضعیت: .عشق وضعیت\n"
                    "╰━━━━━━━ ♡ ━━━━━━━╯"
                )

                await event.reply(welcome_text)
                return

            elif command_text == "عشق افراد":
                targets = config.get("love_target_ids", [])
                if not isinstance(targets, list):
                    targets = []
                old_id = str(config.get("love_target_id", "")).strip()
                if old_id and old_id not in [str(x) for x in targets]:
                    targets.append(old_id)
                targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))

                if not targets:
                    await event.reply("فهرست عشق خالی است. روی پیام فرد ریپلای کن و .تنظیم عشق را بزن.")
                else:
                    lines = ["💗 فهرست افراد انتخاب‌شده:"]
                    lines.extend(f"{i}. {uid}" for i, uid in enumerate(targets, 1))
                    await event.reply("\\n".join(lines))
                return

            elif command_text == "عشق حذف":
                get_reply = getattr(event, "get_reply_message", None)
                reply_message = None
                if callable(get_reply):
                    try:
                        reply_message = await get_reply()
                    except Exception:
                        logging.exception("خواندن پیام برای حذف فرد ناموفق بود.")

                sender = getattr(reply_message, "sender", None) if reply_message else None
                uid = getattr(sender, "id", None) if sender else None
                if uid is None and reply_message is not None:
                    uid = getattr(reply_message, "sender_id", None)

                if uid is None:
                    await event.reply("برای حذف، روی پیام فرد موردنظر ریپلای کن و .عشق حذف را بزن.")
                else:
                    targets = config.get("love_target_ids", [])
                    if not isinstance(targets, list):
                        targets = []
                    old_id = str(config.get("love_target_id", "")).strip()
                    if old_id and old_id not in [str(x) for x in targets]:
                        targets.append(old_id)
                    targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))

                    if str(uid) not in targets:
                        await event.reply("این فرد در فهرست عشق نیست.")
                    else:
                        targets.remove(str(uid))
                        config["love_target_ids"] = targets
                        config["love_target_id"] = targets[0] if targets else ""
                        if not targets:
                            config["love_enabled"] = False
                        save_config()
                        await event.reply(f"فرد حذف شد. افراد باقی‌مانده: {len(targets)}")
                return

            elif command_text == "عشق روشن":
                targets = config.get("love_target_ids", [])
                if not isinstance(targets, list):
                    targets = []
                old_id = str(config.get("love_target_id", "")).strip()
                if old_id and old_id not in [str(x) for x in targets]:
                    targets.append(old_id)
                targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))

                if not targets:
                    await event.reply("اول روی پیام فرد موردنظر ریپلای کن و .تنظیم عشق را بزن.")
                elif not LOVE_MESSAGES_FILE.exists():
                    await event.reply("فایل love_messages.json پیدا نشد.")
                else:
                    messages = load_love_messages()
                    if not messages:
                        await event.reply("فایل پیام‌ها خالی یا ناخواناست.")
                    else:
                        config["love_enabled"] = True
                        save_config()
                        await event.reply(
                            f"پاسخ عاشقانه برای {len(targets)} نفر روشن شد. "
                            f"تعداد پیام‌های در دسترس: {len(messages)}\n"
                            "با پیام جدید هر فرد انتخاب‌شده، یک پاسخ تصادفی ارسال می‌شود."
                        )
                return

            elif command_text == "عشق خاموش":
                config["love_enabled"] = False
                save_config()
                await event.reply("پاسخ عاشقانه خاموش شد.")
                return

            elif command_text == "عشق وضعیت":
                targets = config.get("love_target_ids", [])
                if not isinstance(targets, list):
                    targets = []
                old_id = str(config.get("love_target_id", "")).strip()
                if old_id and old_id not in [str(x) for x in targets]:
                    targets.append(old_id)
                targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))
                await event.reply(
                    "وضعیت قابلیت عشق\\n"
                    f"فعال: {'بله' if config.get('love_enabled') else 'خیر'}\\n"
                    f"تعداد افراد انتخاب‌شده: {len(targets)}\\n"
                    f"شناسه‌ها: {', '.join(targets) if targets else 'انتخاب نشده'}\\n"
                    f"تعداد پیام‌ها: {len(load_love_messages())}"
                )
                return

            elif command_text == "عشق متن":
                messages = load_love_messages()
                if not messages:
                    await event.reply("پیامی برای نمایش پیدا نشد.")
                else:
                    samples = random.sample(messages, min(3, len(messages)))
                    await event.reply("نمونه پیام‌های عاشقانه:\n\n" + "\n\n".join(samples))
                return

            elif command_text == "عشق پاکسازی":
                config["love_enabled"] = False
                config["love_target_id"] = ""
                config["love_target_ids"] = []
                save_config()
                love_last_reply.clear()
                await event.reply("فهرست افراد انتخاب‌شده پاک شد و قابلیت عشق خاموش شد.")
                return

            enemy_data = enemy_feature.data

            if command_text in ("تنظیم دشمن", "حذف دشمن"):
                reply_message = None
                get_reply = getattr(event, "get_reply_message", None)

                if callable(get_reply):
                    try:
                        reply_message = await get_reply()
                    except Exception:
                        logging.exception("دریافت پیام ریپلای‌شده ناموفق بود.")


                if reply_message is None:
                    await event.reply(
                        "برای این دستور باید روی پیام کاربر ریپلای کنی."
                    )
                    return

                uid = getattr(reply_message, "sender_id", None)

                if uid is None:
                    sender = getattr(reply_message, "sender", None)
                    uid = getattr(sender, "id", None)

                if uid is None:
                    await event.reply(
                        "شناسه فرستنده از پیام ریپلای‌شده قابل تشخیص نیست."
                    )
                    return

                uid = str(uid)

                if command_text == "تنظیم دشمن":
                    if enemy_feature.add_enemy(uid):
                        await event.reply(f"کاربر {uid} به فهرست دشمن‌ها اضافه شد.")
                    else:
                        await event.reply("این کاربر قبلاً ثبت شده است.")
                else:
                    if enemy_feature.remove_enemy(uid):
                        await event.reply(f"کاربر {uid} از فهرست دشمن‌ها حذف شد.")
                    else:
                        await event.reply("این کاربر در فهرست دشمن‌ها نیست.")
                return

            elif command_text == "لیست دشمن":
                enemies = enemy_data["enemies"]
                listing = "\n".join(f"• {uid}" for uid in enemies)
                await event.reply("فهرست دشمن‌ها:\n" + (listing or "لیست خالی است."))
                return

            elif command_text.startswith("افزودن فحش "):
                phrase = command_text[len("افزودن فحش "):].strip()
                if enemy_feature.add_phrase(phrase):
                    await event.reply("متن به فهرست پاسخ‌ها اضافه شد.")
                else:
                    await event.reply("متن خالی است یا قبلاً ثبت شده.")
                return

            elif command_text.startswith("حذف فحش "):
                phrase = command_text[len("حذف فحش "):].strip()
                if enemy_feature.remove_phrase(phrase):
                    await event.reply("متن از فهرست پاسخ‌ها حذف شد.")
                else:
                    await event.reply("این متن در فهرست وجود ندارد.")
                return

            elif command_text == "لیست فحش":
                phrases = enemy_data["phrases"]
                listing = "\n".join(
                    f"{i}. {phrase}" for i, phrase in enumerate(phrases, 1)
                )
                await event.reply(
                    "فهرست متن‌ها:\n" + (listing or "هنوز متنی اضافه نشده است.")
                )
                return

            elif command_text == "پاکسازی فحش":
                enemy_feature.clear_phrases()
                await event.reply("تمام متن‌های پاسخ پاک شدند.")
                return

            elif command_text == "فحش روشن":
                enemy_feature.set_enabled(True)
                await event.reply("پاسخ خودکار دشمن‌ها روشن شد.")
                return

            elif command_text == "فحش خاموش":
                enemy_feature.set_enabled(False)
                await event.reply("پاسخ خودکار دشمن‌ها خاموش شد.")
                return

            elif command_text == "وضعیت دشمن":
                await event.reply(
                    "وضعیت دشمن‌ها\n"
                    f"پاسخ خودکار: {'روشن' if enemy_data['enabled'] else 'خاموش'}\n"
                    f"تعداد دشمن‌ها: {len(enemy_data['enemies'])}\n"
                    f"تعداد متن‌ها: {len(enemy_data['phrases'])}"
                )
                return

            # SAVE_MESSAGE_HANDLER
            if command_text.strip() == "سیو":
                reply_msg = await event.get_reply_message()

                if not reply_msg:
                    await event.reply("برای ذخیره، روی پیام موردنظر ریپلای کن.")
                    return

                try:
                    me = await client.get_me()
                    if reply_msg.text:
                        await client.send_message(me.id, reply_msg.text)
                        await event.reply("متن پیام در پیام‌های ذخیره‌شده ارسال شد.")
                    else:
                        await event.reply("این پیام متنی نیست؛ ذخیره فایل نیازمند بررسی جداگانه است.")
                except Exception:
                    logging.exception("Save message failed")
                    await event.reply("ذخیره پیام ناموفق بود؛ خطا در ترموکس ثبت شد.")
                return

            # UNIFIED_SPAM_HANDLER
            if command_text.startswith("توقف اسپم"):
                task = spam_tasks.get(chat_id)
                if task and not task.done():
                    task.cancel()
                    await event.reply("ارسال متوقف شد.")
                else:
                    await event.reply("ارسال فعالی وجود ندارد.")
                return

            if command_text.startswith("اسپم"):
                spam_parts = command_text.split(maxsplit=2)

                if len(spam_parts) < 2 or not spam_parts[1].isdigit():
                    await event.reply("فرمت: روی پیام ریپلای کن و بنویس .اسپم 10")
                    return

                count = int(spam_parts[1])
                if not 1 <= count <= 1100000:
                    await event.reply("تعداد باید بین ۱ تا ۱۰ باشد.")
                    return

                if chat_id in spam_tasks and not spam_tasks[chat_id].done():
                    await event.reply("یک ارسال در حال اجراست.")
                    return

                reply_msg = await event.get_reply_message()

                # اگر روی پیام ریپلای شده باشد، همان پیام ارسال می‌شود.
                if reply_msg:
                    media_path = None
                    try:
                        if getattr(reply_msg, "media", None):
                            media_path = await reply_msg.download_media()
                            if not media_path:
                                await event.reply("دانلود فایل پیام ناموفق بود.")
                                return

                        async def run_reply_spam():
                            try:
                                for _ in range(count):
                                    if media_path:
                                        await client.send_file(chat_id, media_path)
                                    else:
                                        message_text = getattr(reply_msg, "message", "") or ""
                                        if not message_text:
                                            await client.forward_messages(chat_id, reply_msg)
                                        else:
                                            await client.send_message(chat_id, message_text)

                                    await asyncio.sleep(0.05)
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                logging.exception("Reply spam failed")
                            finally:
                                if media_path:
                                    import os
                                    try:
                                        if os.path.isfile(media_path):
                                            os.remove(media_path)
                                    except Exception:
                                        logging.exception("Spam file cleanup failed")
                                spam_tasks.pop(chat_id, None)

                        spam_tasks[chat_id] = asyncio.create_task(run_reply_spam())
                        await event.reply(f"ارسال مجدد پیام {count} بار شروع شد.")
                        return

                    except Exception:
                        logging.exception("Reply spam setup failed")
                        await event.reply("آماده‌سازی پیام برای ارسال ناموفق بود.")
                        return

                # سازگاری با دستور قدیمی .اسپم 5 متن
                if len(spam_parts) == 3:
                    spam_text = spam_parts[2]

                    async def run_text_spam():
                        try:
                            for _ in range(count):
                                await client.send_message(chat_id, spam_text)
                                await asyncio.sleep(0.05)
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            logging.exception("Text spam failed")
                        finally:
                            spam_tasks.pop(chat_id, None)

                    spam_tasks[chat_id] = asyncio.create_task(run_text_spam())
                    await event.reply(f"ارسال {count} پیام شروع شد.")
                    return

                await event.reply("ابتدا روی یک پیام ریپلای کن و سپس .اسپم 10 بفرست.")
                return

            parts = text.split(maxsplit=1)
            command = parts[0][len(prefix):].lower()
            argument = parts[1].strip() if len(parts) > 1 else ""

            aliases = {
                "پنل": "help",
                "راهنما": "help",
                "پینگ": "ping",
                "ساعت": "time",
                "وضعیت": "status",
                "دستیار": "self",
                "منشی": "monshi",
                "متن‌منشی": "setmonshi",
                "متن-منشی": "setmonshi",
                "هوشمند": "smart",
                "متن‌هوشمند": "setsmart",
                "متنهوشمند": "setsmart",
                "پیشوند": "prefix",
                "مسدود": "block",
                "رفع": "unblock",
                "مسدودها": "blocked",
                "ساعت‌اسم": "clockname",
                "ساعت-اسم": "clockname",
                "اسم": "name",
                "بیو": "bio",
                "سین": "seen",
                "پاسخ": "autoreply",
                "اکشن": "action",
                "فیلتر": "filter",
                "آهنگ": "audio",
                "ویدیو": "video",

            }
            command = aliases.get(command, command)

            if command == "صدور":
                plan = argument.strip().lower()

                if plan not in sales_manager.DURATIONS:
                    await event.reply(
                        "فرمت دستور: .صدور 1m\\n"
                        "مدت‌ها: 1m, 2m, 3m, 4m, 5m, 6m, 1y"
                    )
                    return

                try:
                    code, days = sales_manager.issue_code(plan)
                    me = await client.get_me()
                    my_id = getattr(me, "id", None) if me else None

                    if not my_id:
                        raise RuntimeError("شناسه حساب دریافت نشد.")

                    await client.send_message(
                        my_id,
                        "𝐍𝐄𝐗𝐎𝐑𝐀 | کد اشتراک جدید\\n"
                        f"مدت: {days} روز\\n"
                        f"کد فعال‌سازی: {code}\\n"
                        "این کد یک‌بارمصرف است."
                    )
                    await event.reply(
                        f"کد اشتراک {plan} ساخته شد و به پیوی خودت ارسال شد."
                    )
                except Exception as exc:
                    logging.exception("خطا در صدور کد آنلاین")
                    await event.reply(f"صدور کد ناموفق بود: {exc}")
                return

            elif command == "help":
                await event.reply(HELP)
            elif command == "ping":
                await event.reply("𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅 | فعال است ✅")
            elif command == "time":
                now = datetime.now().astimezone()
                clock = now.strftime("%H:%M").translate(
                    str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗")
                )
                await event.reply("\n".join([
                    "𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅",
                    f"ساعت: {clock}",
                    f"تاریخ: {now.strftime('%Y-%m-%d')}"
                ]))
            elif command == "self":
                if argument.lower() in ("on", "روشن"):
                    config["self_enabled"] = True
                    save_config()
                    await event.reply("دستیار روشن شد ✅")
                elif argument.lower() in ("off", "خاموش"):
                    config["self_enabled"] = False
                    save_config()
                    await event.reply("دستیار خاموش شد.")
                else:
                    await event.reply("استفاده: .self on یا .self off")
            elif command == "monshi":
                if argument.lower() in ("on", "روشن"):
                    config["monshi_enabled"] = True
                    save_config()
                    answered_chats.clear()
                    await event.reply("پاسخ‌گوی خودکار روشن شد.")
                elif argument.lower() in ("off", "خاموش"):
                    config["monshi_enabled"] = False
                    save_config()
                    await event.reply("پاسخ‌گوی خودکار خاموش شد.")
                else:
                    await event.reply("استفاده: .monshi on یا .monshi off")
            elif command == "setmonshi":
                if argument:
                    config["monshi_text"] = argument
                    save_config()
                    await event.reply("متن پاسخ‌گوی خودکار ذخیره شد.")
                else:
                    await event.reply("استفاده: .setmonshi متن دلخواه")
            elif command == "smart":
                config["smart_monshi"] = argument.lower() in ("on", "روشن")
                save_config()
                await event.reply(
                    "پاسخ‌گوی آزمایشی روشن شد."
                    if config["smart_monshi"]
                    else "پاسخ‌گوی آزمایشی خاموش شد."
                )
            elif command == "setsmart":
                if argument:
                    config["smart_text"] = argument
                    save_config()
                    await event.reply("متن پاسخ‌گوی آزمایشی ذخیره شد.")
                else:
                    await event.reply("استفاده: .setsmart متن دلخواه")
            elif command == "prefix":
                if argument and len(argument) <= 3 and not argument.isspace():
                    config["prefix"] = argument
                    save_config()
                    await event.reply(f"پیشوند جدید: {argument}")
                else:
                    await event.reply("یک پیشوند کوتاه وارد کن.")
            elif command == "clockname":
                if argument.lower() in ("on", "روشن"):
                    try:
                        me = await client.get_me()
                        if me is None:
                            await event.reply("اطلاعات حساب دریافت نشد؛ ساعت روشن نشد.")
                            return

                        current_first = getattr(me, "first_name", None) or ""
                        current_last = getattr(me, "last_name", None) or ""

                        if not current_first:
                            await event.reply("نام حساب خالی است؛ ساعت روشن نشد.")
                            return

                        if not config.get("profile_clock_enabled", False):
                            config["profile_clock_original_first_name"] = (
                                remove_clock_prefix(current_first)
                            )
                            config["profile_clock_original_last_name"] = current_last
                            config["profile_clock_last_written_first_name"] = ""

                        config["profile_clock_enabled"] = True
                        save_config()
                        await start_profile_clock()
                        await event.reply("ساعت پروفایل روشن شد.")

                    except Exception:
                        logging.exception("روشن‌کردن ساعت پروفایل ناموفق بود.")
                        await event.reply("روشن‌کردن ساعت ناموفق بود؛ گزارش خطا ثبت شد.")

                elif argument.lower() in ("off", "خاموش"):
                    await stop_profile_clock(restore=True)
                    await event.reply("ساعت خاموش شد؛ نام فعلی حساب حفظ شد.")

                else:
                    await event.reply("استفاده: .ساعت‌اسم روشن یا .ساعت‌اسم خاموش")
            elif command == "status":
                await event.reply(
                    "𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅\n"
                    f"دستیار: {'روشن' if config['self_enabled'] else 'خاموش'}\n"
                    f"پاسخ‌گو: {'روشن' if config['monshi_enabled'] else 'خاموش'}\n"
                    f"پاسخ‌گوی آزمایشی: "
                    f"{'روشن' if config['smart_monshi'] else 'خاموش'}\n"
                    f"پیشوند: {config['prefix']}"
                )
            elif command == "blocked":
                users = config.get("blocked_users", [])
                if users:
                    listing = "\n".join(f"• {uid}" for uid in users)
                    await event.reply("فهرست مسدودشده‌ها:\n" + listing)
                else:
                    await event.reply("فهرست مسدودشده‌ها خالی است.")

            elif command in ("block", "unblock"):
                if not argument:
                    await event.reply(
                        "شناسه یا نام کاربری را وارد کن.\n"
                        "مثال: .مسدود 123456"
                    )
                else:
                    try:
                        target = int(argument) if argument.isdigit() else argument
                        entity = await client.get_entity(target)
                        user_id = str(getattr(entity, "id", target))
                        blocked = config.setdefault("blocked_users", [])

                        if command == "block":
                            if user_id not in blocked:
                                await client.block_user(entity)
                                blocked.append(user_id)
                                save_config()
                            await event.reply(f"کاربر {user_id} مسدود شد.")
                        else:
                            await client.unblock_user(entity)
                            if user_id in blocked:
                                blocked.remove(user_id)
                                save_config()
                            await event.reply(f"مسدودی کاربر {user_id} رفع شد.")
                    except Exception as e:
                        logging.warning("عملیات کاربر ناموفق بود: %s", e)
                        await event.reply(
                            "عملیات انجام نشد؛ شناسه یا نام کاربری را بررسی کن."
                        )


            elif command == "name":
                if not argument:
                    await event.reply("استفاده: .اسم نام جدید")
                    return
                me = await client.get_me()
                await client.update_profile(
                    first_name=argument[:64],
                    last_name=getattr(me, "last_name", None) or ""
                )
                await event.reply("نام حساب تغییر کرد.")
                return

            elif command == "bio":
                if not argument:
                    await event.reply("استفاده: .بیو متن جدید")
                    return
                await client.update_profile(about=argument[:250])
                await event.reply("بیو به‌روزرسانی شد.")
                return

            elif command == "seen":
                if argument.strip() in ("خودکار روشن", "روشن"):
                    config["auto_seen_enabled"] = True
                    save_config()
                    await event.reply("سین خودکار روشن شد.")
                elif argument.strip() in ("خودکار خاموش", "خاموش"):
                    config["auto_seen_enabled"] = False
                    save_config()
                    await event.reply("سین خودکار خاموش شد.")
                else:
                    try:
                        await client.read_chat_history(chat_id)
                        await event.reply("درخواست سین چت انجام شد.")
                    except Exception as exc:
                        await event.reply(f"سین انجام نشد: {exc}")
                return

            elif command == "autoreply":
                mode = argument.replace("خودکار", "").strip()
                if mode in ("روشن", "on"):
                    config["monshi_enabled"] = True
                    answered_chats.clear()
                    save_config()
                    await event.reply("پاسخ خودکار روشن شد.")
                elif mode in ("خاموش", "off"):
                    config["monshi_enabled"] = False
                    save_config()
                    await event.reply("پاسخ خودکار خاموش شد.")
                else:
                    await event.reply("استفاده: .پاسخ خودکار روشن یا .پاسخ خودکار خاموش")
                return

            elif command == "filter":
                words = config.setdefault("blocked_words", [])
                parts_filter = argument.split(maxsplit=1)
                if len(parts_filter) == 2 and parts_filter[0] in ("افزودن", "حذف"):
                    word = parts_filter[1].strip()
                    if not word:
                        await event.reply("کلمه را وارد کن.")
                    elif parts_filter[0] == "افزودن":
                        if word not in words:
                            words.append(word)
                            save_config()
                        await event.reply(f"کلمه «{word}» به فیلتر اضافه شد.")
                    else:
                        config["blocked_words"] = [w for w in words if w != word]
                        save_config()
                        await event.reply(f"کلمه «{word}» از فیلتر حذف شد.")
                else:
                    await event.reply(
                        "استفاده:\n.فیلتر افزودن کلمه\n.فیلتر حذف کلمه"
                    )
                return

            elif command == "audio":
                if not argument:
                    await event.reply("استفاده: .آهنگ مسیر_فایل")
                    return
                media_path = Path(argument).expanduser()
                if not media_path.is_file():
                    await event.reply("فایل پیدا نشد؛ مسیر فایل را بررسی کن.")
                    return
                await client.send_audio(chat_id, str(media_path))
                await event.reply("درخواست ارسال آهنگ انجام شد.")
                return

            elif command == "video":
                video_args = argument.split(maxsplit=1)
                if len(video_args) != 2 or video_args[0] != "گرد":
                    await event.reply("استفاده: .ویدیو گرد مسیر_فایل")
                    return
                media_path = Path(video_args[1]).expanduser()
                if not media_path.is_file():
                    await event.reply("فایل پیدا نشد؛ مسیر فایل را بررسی کن.")
                    return
                await client.send_file(chat_id, str(media_path), video_note=True)
                await event.reply("درخواست ارسال ویدیوی گرد انجام شد.")
                return

            elif command == "action":
                await event.reply(
                    "برای اکشن باید نوع فعالیت و پشتیبانی حساب بررسی شود؛ "
                    "این دستور فعلاً تغییری در حساب ایجاد نمی‌کند."
                )
                return

            return

        # پردازش پیام‌های ورودی
        if is_outgoing:
            return

        if config.get("auto_seen_enabled") and chat_id is not None:
            try:
                await client.read_chat_history(chat_id)
            except Exception:
                logging.debug("سین خودکار این چت ناموفق بود.", exc_info=True)

        # عضویت و لغو عضویت بنر پیوی؛ فقط در چت خصوصی
        incoming_private = getattr(event, "is_private", False)
        if callable(incoming_private):
            try:
                incoming_private = incoming_private()
            except Exception:
                incoming_private = False

        if incoming_private and chat_id is not None:
            normalized_text = text.strip()
            sender_id = getattr(event, "sender_id", None)

            if sender_id is None:
                sender = getattr(event, "sender", None)
                sender_id = getattr(sender, "id", None) if sender else None

            if sender_id is not None and normalized_text in (
                f"{prefix}پیوی عضویت",
                f"{prefix}پیوی لغو",
            ):
                users = config.setdefault("private_banner_users", [])
                sender_id = str(sender_id)

                if normalized_text == f"{prefix}پیوی عضویت":
                    if sender_id in [str(uid) for uid in users]:
                        await event.reply("عضویت بنر پیوی از قبل فعال است.")
                    else:
                        users.append(sender_id)
                        save_config()
                        await event.reply(
                            "عضویت بنر پیوی فعال شد. هر زمان بخواهی با "
                            ".پیوی لغو می‌توانی دریافت پیام را متوقف کنی."
                        )
                else:
                    updated = [uid for uid in users if str(uid) != sender_id]
                    if len(updated) == len(users):
                        await event.reply("عضویت فعالی برای لغو وجود ندارد.")
                    else:
                        config["private_banner_users"] = updated
                        save_config()
                        await event.reply("عضویت بنر پیوی لغو شد.")
                return

        # LOVE_FEATURE_V1: پاسخ به تمام افراد انتخاب‌شده
        if config.get("love_enabled") and chat_id is not None:
            sender_id = getattr(event, "sender_id", None)
            if sender_id is None:
                sender = getattr(event, "sender", None)
                sender_id = getattr(sender, "id", None) if sender is not None else None

            targets = config.get("love_target_ids", [])
            if not isinstance(targets, list):
                targets = []

            old_id = str(config.get("love_target_id", "")).strip()
            target_ids = {str(x).strip() for x in targets if str(x).strip()}
            if old_id:
                target_ids.add(old_id)

            if sender_id is not None and str(sender_id) in target_ids:
                blocked_users = {
                    str(x) for x in config.get("blocked_users", [])
                }
                if str(chat_id) not in blocked_users:
                    messages = load_love_messages()
                    if messages:
                        try:
                            await event.reply(random.choice(messages))
                        except Exception:
                            logging.exception("ارسال پاسخ عاشقانه ناموفق بود.")
                return

        # پیام‌های بدون متنِ سایر کاربران وارد پردازش‌های عادی نشوند.
        if not text:
            return

        # پاسخ خودکار دشمن در پیوی و گروه، فقط به پیام دریافتی
        is_enemy_outgoing = bool(getattr(event, "out", False))

        if (
            enemy_feature.data.get("enabled", False)
            and not is_enemy_outgoing
        ):
            sender_id = getattr(event, "sender_id", None)
            if sender_id is None:
                sender = getattr(event, "sender", None)
                sender_id = getattr(sender, "id", None) if sender is not None else None

            enemies = enemy_feature.data.get("enemies", [])
            if (
                sender_id is not None
                and str(sender_id) in {str(x) for x in enemies}
            ):
                phrase = enemy_feature.random_phrase()
                if phrase:
                    await event.reply(phrase)
                return

        # تنظیمات منشی فقط روی پاسخ‌گویی عادی اثر می‌گذارند
        if not config["monshi_enabled"] or not chat_id:
            return

        if str(chat_id) in config.get("blocked_users", []):
            return

        is_private = getattr(event, "is_private", False)
        if callable(is_private):
            is_private = is_private()

        if not is_private:
            return

        if config["reply_once_per_chat"] and chat_id in answered_chats:
            return

        try:
            await event.reply(config["monshi_text"])
            answered_chats.add(chat_id)
        except Exception as e:
            logging.warning(
                "پاسخ خودکار ارسال نشد؛ احتمالاً ارسال در این چت مجاز نیست: %s",
                e
            )

    except Exception:
        logging.exception("خطا هنگام پردازش پیام")

def ensure_license():
    result = lm.status()

    if result.get("active"):
        print("اشتراک معتبر است.")
        print("تاریخ انقضا:", result.get("expires_at", "نامشخص"))
        return True

    data = lm.load_license()
    if not data:
        print("خطا:", result.get("message", "فایل لایسنس معتبر نیست."))
        return False

    if data.get("activated_at"):
        print("اجازه اجرا داده نشد:", result.get("message", "اشتراک معتبر نیست."))
        return False

    try:
        code = input("کد فعال‌سازی را وارد کن: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nفعال‌سازی لغو شد.")
        return False

    if not code:
        print("کد فعال‌سازی وارد نشده است.")
        return False

    ok, message = lm.activate(code)
    print(message)
    if not ok:
        return False

    result = lm.status()
    if not result.get("active"):
        print("اشتراک فعال نیست:", result.get("message", ""))
        return False

    print("اشتراک معتبر است.")
    print("تاریخ انقضا:", result.get("expires_at", "نامشخص"))
    return True


async def license_monitor():
    while True:
        await asyncio.sleep(60)
        if not lm.is_active():
            print("اشتراک منقضی یا نامعتبر شده است؛ ربات متوقف می‌شود.")
            try:
                client.disconnect()
            except Exception:
                logging.exception("قطع اتصال پس از انقضا ناموفق بود.")
            return


def main():
    if not ensure_license():
        print("برنامه اجرا نشد؛ وضعیت اشتراک را بررسی کن.")
        return
    print("𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅")
    print("در حال اتصال به سروش‌پلاس...")
    print("اطلاعات ورود را فقط در همین ترموکس وارد کن.")
    try:
        client.start()
        print("ورود انجام شد؛ منتظر پیام‌ها هستیم.")
        asyncio.get_event_loop().create_task(license_monitor())
        if config.get("profile_clock_enabled", False):
            if config.get("profile_clock_original_first_name"):
                asyncio.get_event_loop().create_task(start_profile_clock())
            else:
                logging.warning("ساعت روشن ذخیره شده اما نام اصلی تنظیم نشده؛ اجرا نشد.")
        if (
            config.get("banner_enabled", False)
            and config.get("banner_text")
            and config.get("banner_groups")
        ):
            asyncio.get_event_loop().create_task(start_banner_loop())

        client.run_until_disconnected()
    except KeyboardInterrupt:
        print("\nبرنامه متوقف شد.")
    except Exception:
        logging.exception("اجرای برنامه با خطا مواجه شد.")
    finally:
        try:
            if client.is_connected():
                client.disconnect()
        except Exception:
            pass

if __name__ == "__main__":
    main()
