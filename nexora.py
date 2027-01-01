# NEXORA SELF V16 - normal-to-media DC authorization, GIF reactions, Persian uptime
import asyncio
import json
import os
import logging
import inspect
import importlib
import random
import re
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    TEHRAN_TZ = ZoneInfo("Asia/Tehran")
except ZoneInfoNotFoundError:
    # Iran currently uses UTC+03:30 year-round; fallback keeps clocks usable on minimal servers.
    TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30), name="IRST")

def iran_now():
    """Return timezone-aware current time in Iran, independent of server TZ."""
    return datetime.now(TEHRAN_TZ)

async def _typewriter_edit(message_obj, full_text):
    """Reveal an already-sent message in short word-sized edits."""
    edit_method = getattr(message_obj, "edit", None)
    if not callable(edit_method) or not isinstance(full_text, str) or len(full_text) <= 1:
        return False

    # Soroush Plus may throttle rapid edits. Use word boundaries and a
    # conservative interval instead of issuing one request per character.
    boundaries = []
    for match in re.finditer(r"\S+\s*|\s+", full_text):
        boundaries.append(match.end())
    if not boundaries or boundaries[-1] != len(full_text):
        boundaries.append(len(full_text))

    # Keep the feature practical and avoid long edit storms.
    if len(full_text) > 700:
        boundaries = [b for b in boundaries if b <= 700]
        if not boundaries or boundaries[-1] != len(full_text):
            boundaries.append(len(full_text))

    last_ok = False
    try:
        for end in boundaries:
            try:
                await edit_method(full_text[:end])
                last_ok = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.warning("Typewriter edit stopped at %s/%s: %s", end, len(full_text), exc)
                break
            if end < len(full_text):
                await asyncio.sleep(0.45)
    finally:
        # Always restore the complete original message if incremental edits
        # were rejected or interrupted.
        try:
            await edit_method(full_text)
            last_ok = True
        except Exception as exc:
            logging.error("Final typewriter edit failed: %s", exc)

    return last_ok

def _event_is_private(event):
    """Detect private chats across SPlusPy event variants."""
    value = getattr(event, "is_private", None)
    if callable(value):
        try:
            value = value()
        except Exception:
            value = None
    if value is True:
        return True
    chat = getattr(event, "chat", None)
    chat_type = str(getattr(chat, "type", "") or getattr(chat, "chat_type", "")).lower()
    chat_class = chat.__class__.__name__.lower() if chat is not None else ""
    if getattr(chat, "is_user", False) is True or "user" in chat_class:
        return True
    if any(token in chat_type or token in chat_class for token in ("private", "personal")):
        return True
    if any(token in chat_type or token in chat_class for token in ("group", "channel", "supergroup")):
        return False
    for attr in ("is_group", "is_channel"):
        flag = getattr(event, attr, None)
        if callable(flag):
            try:
                flag = flag()
            except Exception:
                flag = None
        if flag is True:
            return False
    chat_id = getattr(event, "chat_id", None)
    sender_id = getattr(event, "sender_id", None)
    if sender_id is None:
        sender = getattr(event, "sender", None)
        sender_id = getattr(sender, "id", None) if sender is not None else None
    return chat_id is not None and sender_id is not None and str(chat_id) == str(sender_id)

import spluspy
import enemy_feature
import license_manager as lm

# Cache IDs once; update this immutable set only when the owner changes the list.
ENEMY_IDS = frozenset(str(uid) for uid in enemy_feature.data.get("enemies", []))
from spluspy import events
from spluspy import helpers as splus_helpers
from spluspy.tl import functions as splus_functions
from spluspy.tl import types as splus_types

# Fix missing functions global in SPlusPy send_file module.
_splus_send_file_module = importlib.import_module("spluspy.methods.uploads.send_file")
_splus_send_file_module.functions = splus_functions
_splus_upload_file_module = importlib.import_module("spluspy.methods.uploads.upload_file")
_splus_upload_file_module.functions = splus_functions

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"

DEFAULT_CONFIG = {
    "prefix": ".",
    "offline_mode": True,
    "offline_text": "الان در دسترس نیستم؛ بعداً جواب می‌دم.",
    "reply_once_per_chat": True,
    "blocked_users": [],
    "bulk_blocked_users": [],
    "nicknames": {},
    "scheduled_messages": [],
    "repeating_messages": {},
    "format_mode": "off",
    "format_modes": [],
    "typewriter_enabled": False,
    "message_clock_emoji": "🕒",
    "message_clock_enabled": False,
    "message_clock_emoji_enabled": False,
    "profile_clock_enabled": False,
    "profile_clock_original_first_name": "",
    "profile_clock_original_last_name": "",
    "profile_clock_last_written_first_name": "",
    "profile_clock_last_written_last_name": "",
    "profile_clock_emoji_enabled": False,
    "profile_clock_random_emoji": False,
    "profile_clock_emoji": "🕒",
    "banner_enabled": False,
    "banner_text": "",
    "banner_interval_seconds": 3600,
    "love_enabled": False,
    "love_target_id": "",
    "forward_source_chat_id": "",
    "forward_destination_chat_id": "",
    "forward_loop_enabled": False,
    "forward_delay_seconds": 0.0,
    "invitation_consent_user_ids": [],
    "private_invite_link": "",
    "private_invite_group_id": "",
    "private_invite_message": "🌟 سلام رفیق!\n\nیه جمع جذاب منتظرته! ❤️\n\nاگه دوست داری کنارمون باشی، خوشحال می‌شیم بهمون ملحق بشی.\n\nمنتظرت هستیم! 🚀",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

def load_config():
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            data.pop("blocked_words", None)
            data.pop("private_silence_enabled", None)
            data.pop("monshi_enabled", None)
            data.pop("monshi_text", None)
            data.pop("smart_monshi", None)
            data.pop("smart_text", None)
            data.pop("private_banner_users", None)
            data.pop("banner_groups", None)
            data.pop("banner_interval_minutes", None)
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
config.setdefault("message_font_style", 0)
config.setdefault("message_frame_style", 0)
config.setdefault("font_choice_pending", False)
config.setdefault("frame_choice_pending", False)

# 500 distinct frame combinations: 25 opening ornaments x 20 closing ornaments.
_FRAME_LEFT = [
    "ꨄ", "♡", "ღ", "୨୧", "༺", "『", "「", "【", "〔", "〘",
    "《", "⟡", "✦", "✧", "❀", "❥", "⋆", "❦", "⸙", "❁",
    "☾", "༄", "𓆩", "⦗", "⌜"
]
_FRAME_RIGHT = [
    "ꨄ", "♡", "ღ", "୨୧", "༻", "』", "」", "】", "〕", "〙",
    "》", "⟡", "✦", "✧", "❀", "❥", "⋆", "❦", "⸙", "❁"
]

# Unicode Arabic presentation forms provide an actual Persian/Arabic glyph
# shaping alternative. This is not a Latin-font conversion or decoration.
_PERSIAN_GLYPHS = {
    "ء": ("\uFE80", "", "", ""), "آ": ("\uFE81", "\uFE82", "", ""),
    "أ": ("\uFE83", "\uFE84", "", ""), "ؤ": ("\uFE85", "\uFE86", "", ""),
    "إ": ("\uFE87", "\uFE88", "", ""), "ئ": ("\uFE89", "\uFE8A", "\uFE8B", "\uFE8C"),
    "ا": ("\uFE8D", "\uFE8E", "", ""), "ب": ("\uFE8F", "\uFE90", "\uFE91", "\uFE92"),
    "ة": ("\uFE93", "\uFE94", "", ""), "ت": ("\uFE95", "\uFE96", "\uFE97", "\uFE98"),
    "ث": ("\uFE99", "\uFE9A", "\uFE9B", "\uFE9C"), "ج": ("\uFE9D", "\uFE9E", "\uFE9F", "\uFEA0"),
    "ح": ("\uFEA1", "\uFEA2", "\uFEA3", "\uFEA4"), "خ": ("\uFEA5", "\uFEA6", "\uFEA7", "\uFEA8"),
    "د": ("\uFEA9", "\uFEAA", "", ""), "ذ": ("\uFEAB", "\uFEAC", "", ""),
    "ر": ("\uFEAD", "\uFEAE", "", ""), "ز": ("\uFEAF", "\uFEB0", "", ""),
    "س": ("\uFEB1", "\uFEB2", "\uFEB3", "\uFEB4"), "ش": ("\uFEB5", "\uFEB6", "\uFEB7", "\uFEB8"),
    "ص": ("\uFEB9", "\uFEBA", "\uFEBB", "\uFEBC"), "ض": ("\uFEBD", "\uFEBE", "\uFEBF", "\uFEC0"),
    "ط": ("\uFEC1", "\uFEC2", "\uFEC3", "\uFEC4"), "ظ": ("\uFEC5", "\uFEC6", "\uFEC7", "\uFEC8"),
    "ع": ("\uFEC9", "\uFECA", "\uFECB", "\uFECC"), "غ": ("\uFECD", "\uFECE", "\uFECF", "\uFED0"),
    "ف": ("\uFED1", "\uFED2", "\uFED3", "\uFED4"), "ق": ("\uFED5", "\uFED6", "\uFED7", "\uFED8"),
    "ك": ("\uFED9", "\uFEDA", "\uFEDB", "\uFEDC"), "ل": ("\uFEDD", "\uFEDE", "\uFEDF", "\uFEE0"),
    "م": ("\uFEE1", "\uFEE2", "\uFEE3", "\uFEE4"), "ن": ("\uFEE5", "\uFEE6", "\uFEE7", "\uFEE8"),
    "ه": ("\uFEE9", "\uFEEA", "\uFEEB", "\uFEEC"), "و": ("\uFEED", "\uFEEE", "", ""),
    "ى": ("\uFEEF", "\uFEF0", "\uFBE8", "\uFBE9"), "ي": ("\uFEF1", "\uFEF2", "\uFEF3", "\uFEF4"),
    "پ": ("\uFB56", "\uFB57", "\uFB58", "\uFB59"), "چ": ("\uFB7A", "\uFB7B", "\uFB7C", "\uFB7D"),
    "ژ": ("\uFB8A", "\uFB8B", "", ""), "ک": ("\uFB8E", "\uFB8F", "\uFB90", "\uFB91"),
    "گ": ("\uFB92", "\uFB93", "\uFB94", "\uFB95"), "ی": ("\uFBFC", "\uFBFD", "\uFBFE", "\uFBFF"),
}

def _frame_for_number(number):
    n = max(1, min(500, int(number))) - 1
    left = _FRAME_LEFT[n // 20]
    right = _FRAME_RIGHT[n % 20]
    return left + " ", " " + right

def _font_for_number(number, value):
    raw = str(value)
    chars = list(raw)
    result = []
    for i, ch in enumerate(chars):
        forms = _PERSIAN_GLYPHS.get(ch)
        if not forms:
            result.append(ch)
            continue
        prev_forms = _PERSIAN_GLYPHS.get(chars[i - 1]) if i else None
        next_forms = _PERSIAN_GLYPHS.get(chars[i + 1]) if i + 1 < len(chars) else None
        joins_prev = bool(prev_forms and prev_forms[2] and forms[1])
        joins_next = bool(next_forms and forms[2] and next_forms[1])
        form_index = 3 if joins_prev and joins_next else 1 if joins_prev else 2 if joins_next else 0
        result.append(forms[form_index] or forms[0])
    return "".join(result)
async def _edit_or_reply(event,message_text):
    method=getattr(event,"edit",None)
    if callable(method):
        try:
            await method(message_text)
            return True
        except Exception:
            logging.debug("Edit failed; falling back to reply.",exc_info=True)
    try:
        await event.reply(message_text)
    except Exception:
        logging.exception("Command response failed.")
    return False

# NEXORA commands use a fixed dot prefix to avoid treating ordinary text as commands.
config["prefix"] = "."
# Migrate old single-format settings to independent simultaneous toggles.
if not isinstance(config.get("format_modes"), list):
    config["format_modes"] = []
legacy_format = config.get("format_mode", "off")
if legacy_format in ("bold", "mono", "quote") and legacy_format not in config["format_modes"]:
    config["format_modes"].append(legacy_format)
config["format_modes"] = [m for m in config["format_modes"] if m in ("bold", "mono", "quote")]
config["format_mode"] = "off" if not config["format_modes"] else ",".join(config["format_modes"])
if "message_clock_emoji" not in config:
    config["message_clock_emoji"] = "🕒"
if "banner_interval_seconds" not in config:
    try:
        config["banner_interval_seconds"] = int(config.get("banner_interval_minutes", 60)) * 60
    except (TypeError, ValueError):
        config["banner_interval_seconds"] = 3600
if "offline_mode" not in config:
    config["offline_mode"] = True
if "offline_text" not in config:
    config["offline_text"] = "الان در دسترس نیستم؛ بعداً جواب می‌دم."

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

SESSION_PATH = os.environ.get("NEXORA_SESSION_PATH", str(BASE / "nexora_session"))
client = spluspy.Client(SESSION_PATH)
PROCESS_STARTED_AT = datetime.now(timezone.utc)
MEDIA_DOWNLOAD_LOCK = asyncio.Lock()


answered_chats = set()
action_tasks = {}
background_tasks = set()
game_sessions = {}

def _spawn_task(coro):
    """Create a tracked background task so global stop can cancel it."""
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task

clock_task = None
clock_lock = asyncio.Lock()
banner_task = None
banner_lock = asyncio.Lock()

# FORWARD_LOOP_V2 — preserve peer type using SPlusPy marked chat IDs.
forward_loop_task = None
private_invite_task = None
private_invite_link_pending_chat = None
private_invite_pending_url = None
private_invite_stats = {"running": False, "checked": 0, "added": 0, "links_sent": 0, "failed": 0}


async def _forward_marked_chat_id(event):
    """Return SPlusPy's marked chat_id, preserving user/group/channel peer type."""
    # ChatGetter.chat_id is the canonical marked ID. For incoming private
    # messages it identifies the other user, unlike the raw message peer.
    chat_id = getattr(event, "chat_id", None)
    if chat_id is not None:
        try:
            return int(chat_id)
        except (TypeError, ValueError):
            pass

    # Fallback to the InputPeer exposed by ChatGetter; this retains peer type.
    get_input_chat = getattr(event, "get_input_chat", None)
    if callable(get_input_chat):
        try:
            input_chat = await _maybe_await(get_input_chat())
            if input_chat is not None:
                return int(await _maybe_await(client.get_peer_id(input_chat)))
        except Exception:
            logging.debug("Could not resolve marked ID from event input_chat", exc_info=True)

    chat = getattr(event, "chat", None)
    if chat is None:
        get_chat = getattr(event, "get_chat", None)
        if callable(get_chat):
            try:
                chat = await _maybe_await(get_chat())
            except Exception:
                logging.debug("Could not resolve event chat", exc_info=True)
    if chat is not None:
        try:
            return int(await _maybe_await(client.get_peer_id(chat)))
        except Exception:
            logging.debug("Could not resolve marked ID from event chat", exc_info=True)
    return None


async def _forward_find_dialog(marked_id):
    """Find an open dialog by its marked SPlusPy dialog ID."""
    wanted = int(marked_id)
    async for dialog in client.iter_dialogs():
        try:
            if int(getattr(dialog, "id", 0)) == wanted:
                return dialog
        except (TypeError, ValueError):
            continue
    raise ValueError(f"گفتگوی {wanted} در فهرست گفتگوهای حساب پیدا نشد؛ ابتدا آن را باز کن.")


async def forward_history_loop():
    """Forward source history in batches of ten until explicitly stopped."""
    while config.get("forward_loop_enabled", False):
        source_id = config.get("forward_source_chat_id")
        destination_id = config.get("forward_destination_chat_id")
        if not source_id or not destination_id:
            logging.warning("فوروارد حلقه‌ای متوقف شد: مبدأ یا مقصد تنظیم نشده است.")
            config["forward_loop_enabled"] = False
            save_config()
            return
        try:
            # Resolve actual dialog peers so private users, groups and channels
            # keep their correct SPlusPy peer types.
            source_dialog = await _forward_find_dialog(source_id)
            destination_dialog = await _forward_find_dialog(destination_id)
            sent_count = 0
            failed_count = 0
            batch = []

            async def send_forward_batch(messages, pause_after=True):
                nonlocal sent_count, failed_count
                if not messages:
                    return
                if not config.get("forward_loop_enabled", False):
                    return
                try:
                    forwarded = await client.forward_messages(
                        destination_dialog.input_entity,
                        messages,
                        from_peer=source_dialog.input_entity
                    )
                    if not isinstance(forwarded, (list, tuple)):
                        forwarded = [forwarded]
                    succeeded = sum(1 for item in forwarded if item is not None)
                    sent_count += succeeded
                    failed_count += max(0, len(messages) - succeeded)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    failed_count += len(messages)
                    logging.exception(
                        "ارسال دسته %s تایی ناموفق بود؛ شناسه پیام‌ها: %s",
                        len(messages),
                        [getattr(item, "id", "?") for item in messages]
                    )
                # Keep the small safety pause only when another batch follows.
                if pause_after:
                    await asyncio.sleep(0.05)

            async for message in client.iter_messages(source_dialog.entity, reverse=True):
                if not config.get("forward_loop_enabled", False):
                    break
                if getattr(message, "id", None) is None:
                    continue
                if type(message).__name__ in {"MessageService", "MessageEmpty"}:
                    continue
                batch.append(message)
                if len(batch) > 10:
                    await send_forward_batch(batch[:10], pause_after=True)
                    batch = batch[10:]

            if batch and config.get("forward_loop_enabled", False):
                await send_forward_batch(batch, pause_after=False)

            if config.get("forward_loop_enabled", False):
                logging.info(
                    "چرخه فوروارد تمام شد؛ موفق: %s، ناموفق: %s. شروع دوباره از ابتدا.",
                    sent_count, failed_count
                )
                # چرخه بعدی بلافاصله پس از پایان چرخه قبلی آغاز می‌شود.
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.exception("خطا در فوروارد حلقه‌ای؛ ۱۵ ثانیه بعد دوباره تلاش می‌شود.")
            try:
                await client.send_message("me", f"❌ خطای فوروارد: {type(exc).__name__}: {exc}")
            except Exception:
                pass
            await asyncio.sleep(15)


def start_forward_history_loop():
    global forward_loop_task
    if forward_loop_task is not None and not forward_loop_task.done():
        return
    forward_loop_task = _spawn_task(forward_history_loop())


def stop_forward_history_loop():
    global forward_loop_task
    config["forward_loop_enabled"] = False
    save_config()
    if forward_loop_task is not None and not forward_loop_task.done():
        forward_loop_task.cancel()
    forward_loop_task = None



async def get_joined_group_ids():
    """Return groups/supergroups in the account's current dialog list."""
    result = []
    seen = set()
    async for dialog in client.iter_dialogs():
        entity = getattr(dialog, "entity", None)
        if entity is None:
            continue
        cls = entity.__class__.__name__.lower()
        is_group_entity = (
            cls == "chat"
            or bool(getattr(entity, "megagroup", False))
            or bool(getattr(entity, "is_group", False))
            or "supergroup" in cls
        )
        if not is_group_entity:
            continue
        group_id = getattr(dialog, "id", None) or getattr(entity, "id", None)
        if group_id is None or str(group_id) in seen:
            continue
        seen.add(str(group_id))
        result.append(group_id)
    return result


async def banner_loop():
    """Send the configured banner to every group currently joined by the account."""
    while config.get("banner_enabled", False):
        message = str(config.get("banner_text", "")).strip()
        if message:
            try:
                groups = await get_joined_group_ids()
                for group_id in groups:
                    if not config.get("banner_enabled", False):
                        break
                    try:
                        await client.send_message(group_id, message)
                        logging.info("Banner sent to joined group %s", group_id)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logging.exception("Banner send failed for group %s", group_id)
                    await asyncio.sleep(1.0)
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Could not enumerate joined groups for banner")

        try:
            interval = max(10, min(30 * 24 * 60 * 60, int(config.get("banner_interval_seconds", 3600))))
        except (TypeError, ValueError):
            interval = 3600
        await asyncio.sleep(interval)


async def start_banner_loop():
    global banner_task
    async with banner_lock:
        if not config.get("banner_enabled", False):
            return False
        if not str(config.get("banner_text", "")).strip():
            return False
        if banner_task is None or banner_task.done():
            banner_task = _spawn_task(banner_loop())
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



# GROUP_TITLE_CLOCK_V1
async def get_group_clock_entity(chat_id, event=None):
    target = int(chat_id)

    if event is not None:
        try:
            input_peer = await event.get_input_chat()
            if input_peer is not None:
                entity = await client.get_entity(input_peer)
                return entity, input_peer
        except Exception:
            logging.debug("دریافت گروه از پیام ناموفق بود.", exc_info=True)

    async for dialog in client.iter_dialogs(100):
        if int(dialog.id) == target:
            input_peer = getattr(dialog, "input_entity", None)
            entity = getattr(dialog, "entity", None)
            if input_peer is None:
                break
            if entity is None:
                entity = await client.get_entity(input_peer)
            return entity, input_peer

    raise ValueError(f"Group not found in recent dialogs: {target}")


async def set_group_clock_title(input_peer, title):
    entity = await client.get_input_entity(input_peer)

    if splus_helpers._entity_type(entity) == splus_helpers._EntityType.CHANNEL:
        request = splus_functions.channels.EditTitleRequest(entity, title)
    else:
        request = splus_functions.messages.EditChatTitleRequest(
            entity.chat_id, title
        )

    return await client(request)



async def stop_group_clock(restore=True):
    config.pop("group_clock_enabled", None)
    config.pop("blocked_words", None)
    config.pop("private_silence_enabled", None)

    if not restore:
        save_config()
        return

    chat_id = config.get("group_clock_chat_id")
    original = config.get("group_clock_original_title", "")
    last_written = config.get("group_clock_last_written_title", "")

    try:
        if chat_id and original and last_written:
            entity, input_peer = await get_group_clock_entity(chat_id)
            current_title = (
                getattr(entity, "title", None)
                or getattr(entity, "name", None)
                or ""
            )
            if current_title == last_written:
                await set_group_clock_title(input_peer, original)
            else:
                logging.warning("عنوان گروه تغییر کرده؛ عنوان فعلی حفظ شد.")
    except Exception:
        logging.exception("بازگرداندن عنوان اصلی گروه ناموفق بود.")
        return

    config["group_clock_chat_id"] = ""
    config["group_clock_original_title"] = ""
    config["group_clock_last_written_title"] = ""
    save_config()


CLOCK_FONT_SETS = (
    "0123456789",
    "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡",
    "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗",
    "𝟢𝟣𝟤𝟥𝟦𝟧𝟨𝟩𝟪𝟫",
    "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵",
    "𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿",
)

def bold_clock(value):
    return value.translate(str.maketrans("0123456789", "𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡"))

def rotating_clock(value, now=None):
    """Use one fixed bold digit font for the Iran profile clock."""
    return value.translate(str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"))


def remove_clock_prefix(name):
    """Remove a leading clock in either the previous or current font, with optional emoji."""
    name = name or ""
    digit_set = "0123456789𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗𝟘𝟙𝟚𝟛𝟜𝟝𝟞𝟟𝟠𝟡"
    pattern = rf"^(?:[^\s]+\s+)?[{digit_set}]{{2}}:[{digit_set}]{{2}}\s*"
    return re.sub(pattern, "", name, count=1)


async def update_profile_clock():
    while config.get("profile_clock_enabled", False):
        try:
            now = iran_now()
            clock = rotating_clock(now.strftime("%H:%M"), now)
            clock_label = clock

            async with clock_lock:
                me = await client.get_me()
                if me is None:
                    raise RuntimeError("اطلاعات حساب دریافت نشد.")

                current_first = getattr(me, "first_name", None) or ""
                current_last = getattr(me, "last_name", None) or ""
                last_written = config.get("profile_clock_last_written_last_name", "")

                # اگر نام خانوادگی را دستی تغییر داده باشی، همان را حفظ کن.
                if not last_written or current_last != last_written:
                    base_last = remove_clock_prefix(current_last)
                    config["profile_clock_original_last_name"] = base_last
                    config["profile_clock_original_first_name"] = current_first
                    save_config()

                # نام خانوادگی می‌تواند خالی باشد؛ در این حالت ساعت به‌تنهایی
                # در فیلد نام خانوادگی قرار می‌گیرد و نیازی به متن اولیه نیست.
                base_last = config.get("profile_clock_original_last_name", "") or ""
                display_last = f"{clock_label} {base_last}".strip()
                await client.update_profile(first_name=current_first, last_name=display_last)
                config["profile_clock_last_written_last_name"] = display_last
                save_config()

            now_after = iran_now()
            delay = 60 - now_after.second - now_after.microsecond / 1_000_000
            await asyncio.sleep(max(0.5, delay))

        except asyncio.CancelledError:
            raise
        except Exception:
            logging.exception("به‌روزرسانی ساعت پروفایل ناموفق بود.")
            now_after = iran_now()
            delay = 60 - now_after.second - now_after.microsecond / 1_000_000
            await asyncio.sleep(max(0.5, delay))


async def start_profile_clock():
    global clock_task
    if clock_task is None or clock_task.done():
        clock_task = _spawn_task(update_profile_clock())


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
            last_written = config.get("profile_clock_last_written_last_name", "")
            if last_written and current_last == last_written:
                final_last = config.get("profile_clock_original_last_name", "")
            else:
                final_last = remove_clock_prefix(current_last)
            if final_last is None:
                final_last = ""
            await client.update_profile(first_name=current_first, last_name=final_last)
            config["profile_clock_original_first_name"] = current_first
            config["profile_clock_original_last_name"] = final_last
            config["profile_clock_last_written_last_name"] = ""
            # کلید قدیمی فقط برای سازگاری با configهای قبلی پاک می‌شود.
            config["profile_clock_last_written_first_name"] = ""
            save_config()
    except Exception:
        logging.exception("خاموش‌کردن ساعت یا حفظ نام پروفایل ناموفق بود.")


def _format_outgoing_text(value, mode):
    """Unicode-only styles avoid relying on unsupported platform entities."""
    if mode == "bold":
        table = str.maketrans(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
            "𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞𝗟𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵"
        )
        return value.translate(table)
    if mode == "mono":
        table = str.maketrans(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
            "𝙰𝙱𝙲𝙳𝙴𝙵𝙶𝙷𝙸𝙹𝙺𝙻𝙼𝙽𝙾𝙿𝚀𝚁𝚂𝚃𝚄𝚅𝚆𝚇𝚈𝚉𝚊𝚋𝚌𝚍𝚎𝚏𝚐𝚑𝚒𝚓𝚔𝚕𝚖𝚗𝚘𝚙𝚚𝚛𝚜𝚝𝚞𝚟𝚠𝚡𝚢𝚣𝟶𝟷𝟸𝟹𝟺𝟻𝟼𝟽𝟾𝟿"
        )
        return value.translate(table)
    if mode == "quote":
        # Never imitate semantic formatting with decorative characters.
        raise RuntimeError(f"{mode} requires native message entities")
    return value


def _active_format_modes():
    modes = config.get("format_modes", [])
    if not isinstance(modes, list):
        modes = []
    legacy = config.get("format_mode", "off")
    if not modes and legacy in ("bold", "mono", "quote"):
        modes = [legacy]
    return [m for m in ("bold", "mono", "quote") if m in modes]


def _html_format_text(value, modes):
    """Build properly nested native HTML entities for all enabled styles."""
    import html
    if isinstance(modes, str):
        modes = [modes]
    safe = html.escape(str(value), quote=False)
    # Outer-to-inner nesting allows bold + monospace + quote together.
    if "bold" in modes:
        safe = f"<b>{safe}</b>"
    if "mono" in modes:
        safe = f"<code>{safe}</code>"
    if "quote" in modes:
        safe = f"<blockquote>{safe}</blockquote>"
    return safe


async def _edit_with_format(message_obj, original_text, modes):
    """Apply all enabled styles in one native edit."""
    if isinstance(modes, str):
        modes = [modes]
    modes = [m for m in ("bold", "mono", "quote") if m in modes]
    if not modes:
        return False
    try:
        await message_obj.edit(_html_format_text(original_text, modes), parse_mode="html")
        return True
    except Exception:
        logging.exception("Native combined message formatting failed for %s", modes)
        # Do not send decorative substitutes for quote or code formatting.
        if modes == ["bold"]:
            try:
                await message_obj.edit(_format_outgoing_text(original_text, "bold"))
                return True
            except Exception:
                logging.exception("Unicode bold fallback failed")
        return False


# ریشه‌های فرمان؛ متن عادی کاربر هیچ‌وقت فرمان تلقی نمی‌شود.
_COMMAND_ROOTS = {
    "پنل", "پنل2", "پینگ", "ساعت", "وضعیت", "حالت", "دستیار", "پاسخ", "پیشوند",
    "مسدود", "رفع", "مسدودها", "آرشیو", "بازگردانی", "آرشیوها", "انجام", "لغو", "ساعت‌اسم", "ساعت-اسم", "ساعت پیام", "اسم", "بیو", "سین", "فونت", "فونت‌ها", "قاب", "قاب‌ها",
    "اطلاعات", "مدیا", "آپتایم", "آیدی", "بنر", "سیو", "اسپم", "توقف", "تایپ", "فحش", "عشق", "تنظیم", "حذف", "پاکسازی",
    "لقب", "زمانبندی", "زمان‌بندی", "ویرایش", "کپی", "همگانی", "ارسال", "قالب", "پروفایل", "مخاطبین", "دعوت",
    "اکشن", "ری", "ری‌اکشن", "ریاکشن", "ساخت", "دشمن", "آهنگ", "ویدیو", "حالت", "قالب", "بولد", "تک‌فاصله", "نقل‌قول", "بازی", "ذخیره",
}

def _is_known_command(value):
    value = (value or "").strip()
    if not value:
        return False
    root = value.split(maxsplit=1)[0]
    return root in _COMMAND_ROOTS


PANEL_HOME = """▰ نکسورا ▰ | 𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅
━━━━━━━━━━━━━━━━━━━━
✦ پنل مدیریت متنی

【 فونت فارسی و قاب پیام 】
فونت‌ها               نمایش نمونه‌های فونت فارسی
فونت پیام روشن       انتخاب فونت با ارسال شماره
فونت پیام خاموش      غیرفعال‌کردن فونت
قاب‌ها                نمایش ۵ بخش قاب
قاب پیام روشن        انتخاب قاب با ارسال شماره
قاب پیام خاموش       غیرفعال‌کردن قاب

【 عمومی 】
پنل                  نمایش پنل
پینگ                 بررسی فعال بودن
ساعت                 ساعت و تاریخ
وضعیت                نمایش وضعیت
آپتایم               مدت روشن‌بودن برنامه
آیدی                 شناسه چت و پیام (با ریپلای: شناسه پیام هدف)
مدیا                 مشخصات فایل رسانه‌ای پیام ریپلای‌شده
ساعت پیام روشن       افزودن ساعت به پیام‌ها
ساعت پیام خاموش      حذف ساعت از پیام‌ها
ساعت‌اسم روشن        ساعت در نام خانوادگی؛ تغییر فونت هر ۱ دقیقه
ساعت‌اسم خاموش       بازگردانی نام اصلی
مسدود شناسه          مسدودکردن کاربر
رفع شناسه            رفع مسدودی کاربر
مسدودها               نمایش فهرست مسدودها
آرشیو                 آرشیو همین گفتگو
بازگردانی آرشیو       بازگردانی همین گفتگو
آرشیوها                نمایش گفتگوهای آرشیوشده
اطلاعات               اطلاعات کاربر با ریپلای

ساخت آرکد متن یا لینک    ساخت و ارسال کد QR (ساخت ار کد هم پذیرفته می‌شود)\n\n【 حالت آفلاین 】
حالت آفلاین روشن     فعال‌کردن پاسخ آفلاین
حالت آفلاین خاموش    غیرفعال‌کردن پاسخ آفلاین
تنظیم متن حالت آفلاین متن

【 ابزارها 】
ارسال همگانی         ریپلای به متن در پیام‌های ذخیره‌شده
تایپ روشن            فعال‌کردن تایپ تدریجی
تایپ خاموش           غیرفعال‌کردن تایپ تدریجی
اسم نام جدید         تغییر نام حساب
بیو متن جدید         تغییر بیو
سین خودکار روشن / خاموش
آهنگ مسیر فایل       ارسال فایل صوتی
ویدیو مسیر فایل      ارسال ویدیو
تبدیل ویدیو به ویدیو مسیج (با ریپلای)
سیو عکس (با ریپلای)
سیو فیلم یا سیو ویدیو (با ریپلای)
سیو ویدیو مسیج (با ریپلای)
سیو گیف (فرمان اصلی ذخیره GIF)
سیو متن (با ریپلای)
سیو فایل (با ریپلای)
سیو آهنگ (با ریپلای)
سیو (ذخیره کامل پیام ریپلای‌شده)

━━━━━━━━━━━━━━━━━━━━
🛍️ جهت خرید سلف: @OW_NEXOR"""

PANEL_PAGE2 = """▰ نکسورا ▰ | 𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅
━━━━━━━━━━━━━━━━━━━━
✦ پنل مدیریت — بخش دوم

【 سرگرمی 】
ری اکشن (با ریپلای)  واکنش فقط روی پیام ریپلای‌شده       ری اکشن گروه  واکنش خودکار همین گروه
حذف ری اکشن          توقف واکنش
قلب عشق              قلب رنگی فقط با حاشیه
ساخت عشق             ساخت قلب متنی
بازی حدس             حدس عدد ۱ تا ۱۰۰
بازی سنگ‌کاغذ‌قیچی سنگ/کاغذ/قیچی   بازی با ربات
بازی تاس             انداختن تاس
بازی سکه             شیر یا خط
توقف همگانی          لغو همه کارهای پس‌زمینه

【 دعوت خودکار پیوی‌ها 】
دعوت همه پیوی ها       شروع دریافت لینک دعوت گروه یا کانال
وضعیت دعوت             گزارش روند دعوت و ارسال پیام
لغو دعوت خودکار        لغو انتظار لینک یا توقف عملیات

✦ روش اجرا:
۱) دستور «دعوت همه پیوی ها» را در پیوی خودت با سلف بفرست.
۲) لینک دعوت گروه یا کانال خودت را ارسال کن.
۳) سلف تلاش می‌کند افراد دارای رضایت قبلی را مستقیم اضافه کند؛ اگر افزودن مستقیم ممکن نباشد، پیام دعوت زیر را همراه لینک برایشان می‌فرستد.

✦ متن آماده:
🌟 سلام رفیق!

یه جمع جذاب منتظرته! ❤️

اگه دوست داری کنارمون باشی، خوشحال می‌شیم بهمون ملحق بشی.

منتظرت هستیم! 🚀

✦ عملیات بر اساس تأیید صاحب حساب انجام می‌شود؛ افرادی که دعوت را لغو کرده‌اند مستثنا هستند.

【 مدیریت گفتگوها و عملیات گروهی 】
آرشیو                 آرشیو همین گفتگو
بازگردانی آرشیو       بازگردانی همین گفتگو
آرشیوها                نمایش گفتگوهای آرشیوشده
آرشیو همه پیوی         اجرای مستقیم آرشیو همه گفتگوهای خصوصی
بازگردانی همه آرشیو    اجرای مستقیم بازگردانی گفتگوهای آرشیوشده
حذف همه پیوی           اجرای مستقیم حذف گفتگوهای خصوصی (غیرقابل‌بازگشت)
ترک همه کانال          اجرای مستقیم خروج از کانال‌های پخشی
بلاک کاربران پیوی      اجرای مستقیم بلاک کاربران واقعی پیوی
آن‌بلاک همه کاربران    آزادسازی فقط کاربران بلاک‌شده توسط NEXORA
لغو عملیات             توقف عملیات گروهیِ در حال اجرا

【 مدیریت و ابزارهای بیشتر 】
پیشوند !              تغییر پیشوند فرمان‌ها
لقب شناسه نام         ثبت لقب برای کاربر
لقب‌ها                نمایش لقب‌های ذخیره‌شده
پاکسازی همه           پاکسازی پیام‌های خودت (در صورت پشتیبانی)
کپی پروفایل / پروفایل کپی   کپی پروفایل با ریپلای
تنظیم دشمن / حذف دشمن (با ریپلای)
لیست دشمن / وضعیت دشمن
افزودن فحش (با ریپلای) / حذف فحش متن
لیست فحش / پاکسازی فحش
فحش روشن / فحش خاموش / فحش ارسال (با ریپلای)
اکشن تایپ روشن/خاموش
اکشن ضبط صدا روشن/خاموش
اکشن ضبط ویدیو روشن/خاموش
تکرار پیام ۱۰ ثانیه (با ریپلای روی پیام) / توقف تکرار پیام / وضعیت تکرار پیام\n.زمان‌بندی تاریخ ساعت @کاربر متن پیام
زمان‌بندی پاکسازی

【 بنر گروه‌ها 】
بنر تنظیم            تنظیم متن با ریپلای
بنر روشن             ارسال به همه گروه‌های عضو‌شده
بنر فاصله ۳۰ ثانیه   تنظیم فاصله برحسب ثانیه یا دقیقه
بنر خاموش            توقف ارسال بنر

【 فونت پیام 】
فونت پیام روشن       فعال‌سازی و انتخاب شماره
فونت‌ها               راهنمای ۵ بخش فونت
فونت ۱ تا فونت ۵      نمایش بخش موردنظر
فونت پیام خاموش       غیرفعال‌کردن فونت

【 قاب و تزئین پیام 】
قاب پیام روشن        فعال‌سازی و انتخاب شماره
قاب‌ها                راهنمای ۵ بخش قاب
قاب ۱ تا قاب ۵       نمایش بخش موردنظر
قاب پیام خاموش       غیرفعال‌کردن قاب

【 قالب پیام؛ قابل ترکیب 】
بولد روشن / بولد خاموش
تک‌فاصله روشن / تک‌فاصله خاموش
نقل‌قول روشن / نقل‌قول خاموش
قالب خاموش           خاموش‌کردن همه قالب‌ها

━━━━━━━━━━━━━━━━━━━━
🛍️ جهت خرید سلف: @OW_NEXOR
"""

# زمان‌بندی پیام‌ها با ذخیره پایدار در config.json
_scheduler_task = None

async def scheduled_messages_loop():
    while True:
        jobs = config.setdefault("scheduled_messages", [])
        now = iran_now()
        due = [job for job in jobs if isinstance(job, dict) and job.get("send_at")]
        for job in due:
            try:
                send_at = datetime.fromisoformat(job["send_at"])
                if send_at.tzinfo is None:
                    send_at = send_at.replace(tzinfo=TEHRAN_TZ)
                else:
                    send_at = send_at.astimezone(TEHRAN_TZ)
                if send_at <= now:
                    await client.send_message(job["target"], job["message"])
                    jobs.remove(job)
                    save_config()
                    logging.info("Scheduled message delivered to %s", job.get("target"))
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Scheduled message delivery failed")

        # Recurring text messages are scoped to the chat where they were configured.
        repeating = config.setdefault("repeating_messages", {})
        if isinstance(repeating, dict):
            for chat_key, job in list(repeating.items()):
                if not isinstance(job, dict) or not job.get("enabled"):
                    continue
                try:
                    next_at = datetime.fromisoformat(job["next_send_at"])
                    if next_at.tzinfo is None:
                        next_at = next_at.replace(tzinfo=TEHRAN_TZ)
                    else:
                        next_at = next_at.astimezone(TEHRAN_TZ)
                    if next_at <= now:
                        await client.send_message(job["target"], job["message"])
                        job["next_send_at"] = (now + timedelta(seconds=int(job["interval_seconds"]))).isoformat()
                        job["last_sent_at"] = now.isoformat()
                        save_config()
                        logging.info("Repeating message delivered to %s", chat_key)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logging.exception("Repeating message delivery failed for %s", chat_key)
                    # Retry after one minute rather than hammering a failing chat.
                    job["next_send_at"] = (now + timedelta(minutes=1)).isoformat()
                    save_config()
        await asyncio.sleep(1)

def start_scheduler():
    global _scheduler_task
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = _spawn_task(scheduled_messages_loop())

async def _maybe_await(value):
    """Accept both synchronous and asynchronous wrapper methods."""
    if inspect.isawaitable(value):
        return await value
    return value


async def _reply_sender_id(event):
    """Resolve the message being replied to across SPlusPy event variants."""
    reply_msg = None
    owners = (event, getattr(event, "message", None))
    for owner in owners:
        if owner is None:
            continue
        getter = getattr(owner, "get_reply_message", None)
        if callable(getter):
            try:
                reply_msg = await _maybe_await(getter())
                if reply_msg is not None:
                    break
            except Exception:
                logging.debug("get_reply_message failed on %s", type(owner).__name__, exc_info=True)

    if reply_msg is None:
        for owner in owners:
            if owner is None:
                continue
            for attr in ("reply_to_message", "replied_message", "reply_message"):
                candidate = getattr(owner, attr, None)
                if candidate is not None:
                    reply_msg = candidate
                    break
            if reply_msg is not None:
                break

    if reply_msg is None:
        return None, None

    sender_id = getattr(reply_msg, "sender_id", None)
    if sender_id is None:
        sender = getattr(reply_msg, "sender", None)
        sender_id = getattr(sender, "id", None) if sender is not None else None
    if sender_id is None:
        for attr in ("from_id", "sender_peer", "peer_id"):
            peer = getattr(reply_msg, attr, None)
            if peer is None:
                continue
            sender_id = getattr(peer, "user_id", None) or getattr(peer, "id", None)
            if sender_id is not None:
                break
    return reply_msg, sender_id


spam_tasks = {}
# NEXORA_REACTIONS_AND_EMOJI_ART
reaction_tasks = {}  # chat key -> set of pending background reaction tasks
reaction_locks = {}
reaction_enabled_chats = set()
REACTION_PALETTE = tuple(dict.fromkeys((
    "❤️", "👍", "🤣", "🔥", "🙏", "😁", "👎", "👏",
    "💔", "😭", "👌", "😘", "😐", "🥰", "😱", "😍",
    "😡", "🤔", "🤩", "😢", "😎", "🎉", "🤯", "🤗",
    "🤪", "👀", "🤷‍♀️", "🤷‍♂️", "👻", "🙈", "🤬", "😴",
    "😇", "😨", "😈", "🤝", "🤮", "🗿", "💯", "💘",
    "🙉", "🙊", "🤓", "🌚", "🕊️", "🏆", "✍️", "👾",
    "🤡", "⚡"
)))
HEART_COLORS = ("❤️", "🧡", "💛", "💚", "🩵", "💙", "💜", "🤎", "🩶", "🤍", "🩷")
def _love_ascii_art():
    return "عشق من، این قلب برای تو 💗\n\n" + "\n".join([
        "⠀⠀⠀⣠⣶⣶⣦⠀⠀⠀⠀⣠⣶⣶⣦", "⠀⠀⢰⣿⣿⣿⣿⡆⠀⠀⢰⣿⣿⣿⣿⡆",
        "⠀⠀⠘⣿⣿⣿⣿⠃⠀⠀⠘⣿⣿⣿⣿⠃", "⠀⠀⠀⠈⠛⠛⠁⠀⠀⠀⠀⠈⠛⠛⠁",
        "⠀⠀⣠⣿⣿⣿⣿⣄⠀⠀⣠⣿⣿⣿⣿⣄", "⠀⣰⣿⣿⣿⣿⣿⣿⣦⣴⣿⣿⣿⣿⣿⣿⣆",
        "⠀⠀⠙⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⣿⠋", "⠀⠀⠀⠈⠻⣿⣿⣿⣿⣿⣿⣿⣿⠟⠁",
        "⠀⠀⠀⠀⠀⠈⠻⣿⣿⣿⣿⠟⠁", "⠀⠀⠀⠀⠀⠀⠀⠈⠛⠛⠁",
    ])


# Small, clean inverted-triangle heart: flat top, narrowing to one centered tip.
# Four rows keep the emoji art compact and avoid the oversized block seen before.
HEART_TRIANGLE_WIDTHS = (7, 5, 3, 1)


def _render_triangle_heart(color):
    """Render a compact, centered inverted triangle using plain heart emojis."""
    max_width = HEART_TRIANGLE_WIDTHS[0]
    rows = []
    for width in HEART_TRIANGLE_WIDTHS:
        left = (max_width - width) // 2
        rows.append(("　" * left) + (color * width))
    return "\n".join(rows)


def _heart_art(offset=0, double=False, fixed=False):
    """Render one triangle, or exactly four separate triangles in a 2-by-2 layout."""
    # Keep the final frame on the actual last animated color, not a different palette color.
    color = HEART_COLORS[offset % len(HEART_COLORS)]
    one = _render_triangle_heart(color)
    if not double:
        return one

    # Two hearts per row, with clear spacing; exactly two rows = four hearts total.
    lines = one.splitlines()
    pair = [line + "　　　" + line for line in lines]
    return "\n".join(pair + [""] + pair)


async def _animate_heart(message_obj, prefix_text="", four_at_end=False):
    """One triangle cycles for 30s; normal heart then shows four for 30s and freezes."""
    for frame in range(30):
        await message_obj.edit(prefix_text + _heart_art(frame))
        await asyncio.sleep(1)

    if four_at_end:
        for frame in range(30):
            await message_obj.edit(prefix_text + _heart_art(frame, double=True))
            await asyncio.sleep(1)
        await message_obj.edit(prefix_text + _heart_art(29, double=True, fixed=True))
    else:
        await message_obj.edit(prefix_text + _heart_art(29, fixed=True))

def _parse_reaction_emojis(command):
    """Use a built-in safe palette; the command intentionally takes no arguments."""
    return list(REACTION_PALETTE)


def _resolve_reaction_message(candidate):
    """Resolve SPlusPy event wrappers without mistaking message text for a Message."""
    if candidate is None:
        return None
    # In SPlusPy TL Message, .message is the TEXT string, not a nested Message.
    # Some event wrappers expose the actual message object through that field;
    # unwrap it only when it really looks like a message object.
    nested = getattr(candidate, "message", None)
    if nested is not None and not isinstance(nested, (str, bytes, int, float, bool)):
        if getattr(nested, "id", None) is not None and (
            callable(getattr(nested, "react", None)) or getattr(nested, "chat_id", None) is not None
        ):
            return nested
    if getattr(candidate, "id", None) is not None:
        return candidate
    if nested is not None and getattr(nested, "id", None) is not None:
        return nested
    return candidate


async def _apply_reaction(target_message, chat_id, emoji):
    """Apply a reaction to text, GIF, video, photo, or any supported message."""
    message = _resolve_reaction_message(target_message)
    message_id = getattr(message, "id", None)
    if message_id is None:
        raise RuntimeError("شناسه پیام برای ثبت ری‌اکشن پیدا نشد.")

    target_chat_id = getattr(message, "chat_id", None) or getattr(target_message, "chat_id", None) or chat_id
    if target_chat_id is None:
        raise RuntimeError("شناسه گفتگو برای ثبت ری‌اکشن پیدا نشد.")

    # TL Message.react uses the message's peer and ID and works independently
    # of whether its media is text, GIF, video, photo, or a document.
    react_method = getattr(message, "react", None)
    if callable(react_method):
        try:
            result = await react_method(emoji)
            if result is not False:
                return True
        except Exception as exc:
            logging.debug("Message.react failed; trying Client.send_reaction", exc_info=True)
            react_error = exc
        else:
            react_error = None
    else:
        react_error = None

    sender = getattr(client, "send_reaction", None)
    if callable(sender):
        try:
            result = await sender(target_chat_id, int(message_id), emoji)
            if result is not False:
                return True
        except Exception as exc:
            logging.warning("Client.send_reaction failed for chat=%s message=%s: %s", target_chat_id, message_id, exc, exc_info=True)
            raise RuntimeError(f"ثبت ری‌اکشن ناموفق بود: {exc}") from exc

    if react_error is not None:
        raise RuntimeError(f"ثبت ری‌اکشن ناموفق بود: {react_error}") from react_error
    raise RuntimeError("روش ثبت ری‌اکشن در نسخه فعلی پیام در دسترس نیست.")


def _schedule_reaction(target_message, chat_id, emoji=None):
    """Queue one reaction without holding up the message event handler."""
    key = str(chat_id)
    task_set = reaction_tasks.setdefault(key, set())
    lock = reaction_locks.setdefault(key, asyncio.Lock())
    async def runner():
        try:
            async with lock:
                await _apply_reaction(target_message, chat_id, emoji or random.choice(REACTION_PALETTE))
                await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.warning("Automatic reaction failed for chat %s", chat_id, exc_info=True)
        finally:
            current = reaction_tasks.get(key)
            if current is not None:
                current.discard(asyncio.current_task())
                if not current:
                    reaction_tasks.pop(key, None)
    task = _spawn_task(runner())
    task_set.add(task)
    return task


def _schedule_read_history(chat_id):
    """Mark a chat read in the background; never delay the reply path."""
    async def runner():
        try:
            await client.read_chat_history(chat_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.debug("سین خودکار این چت ناموفق بود.", exc_info=True)
    return _spawn_task(runner())



# NEXORA_BULK_DIALOG_TOOLS_V1
_bulk_operation_task = None


async def _bulk_collect_dialogs(operation):
    """Collect only the dialog types explicitly selected by each bulk command."""
    targets = []
    if operation == "unblock_users":
        # Only unblock accounts blocked by this NEXORA bulk-block command.
        # Manually/previously blocked users are deliberately excluded.
        tracked = config.get("bulk_blocked_users", [])
        if not isinstance(tracked, list):
            tracked = []
        seen = set()
        for raw_id in tracked:
            user_id = str(raw_id).strip()
            if not user_id or user_id in seen:
                continue
            seen.add(user_id)
            try:
                targets.append(await client.get_entity(int(user_id)))
            except (TypeError, ValueError):
                try:
                    targets.append(await client.get_entity(user_id))
                except Exception:
                    logging.warning("Tracked blocked user %s could not be resolved", user_id)
            except Exception:
                logging.warning("Tracked blocked user %s could not be resolved", user_id)
        return targets
    if operation == "restore_archived":
        # Enumerate dialogs and inspect their folder metadata. Some SPlusPy
        # builds return an empty result for iter_dialogs(folder=1).
        seen = set()
        async for dialog in client.iter_dialogs():
            entity = getattr(dialog, "entity", None)
            folder_id = getattr(dialog, "folder_id", None)
            if folder_id is None:
                folder_id = getattr(dialog, "folder", None)
                if hasattr(folder_id, "id"):
                    folder_id = getattr(folder_id, "id", None)
            entity_id = getattr(entity, "id", None) if entity is not None else None
            if entity is not None and folder_id == 1 and entity_id not in seen:
                seen.add(entity_id)
                targets.append(entity)
        return targets

    async for dialog in client.iter_dialogs():
        entity = getattr(dialog, "entity", None)
        if entity is None:
            continue
        name = entity.__class__.__name__.lower()
        is_user = name == "user" or bool(getattr(dialog, "is_user", False))
        is_channel = name == "channel" or bool(getattr(dialog, "is_channel", False))
        is_bot = bool(getattr(entity, "bot", False))
        is_me = bool(getattr(entity, "is_self", False))

        if operation in ("archive_private", "delete_private"):
            if is_user and not is_bot and not is_me:
                targets.append(entity)
        elif operation == "leave_channels":
            # Leave broadcast channels only; do not leave groups/supergroups.
            if is_channel and not bool(getattr(entity, "megagroup", False)):
                targets.append(entity)
        elif operation == "block_private_users":
            # Include every real private-user dialog. Do not filter by the
            # direction of its latest message: users may have messaged earlier.
            if is_user and not is_bot and not is_me:
                targets.append(entity)
    return targets


def _invite_destination_kind(entity, event=None):
    """Recognize group/channel from resolved entity and SPlusPy's typed event peer."""
    candidates = [entity]
    if event is not None:
        message = getattr(event, "message", None)
        candidates.extend([
            getattr(event, "chat", None),
            getattr(event, "_chat", None),
            getattr(event, "_chat_peer", None),
            getattr(event, "peer", None),
            getattr(event, "peer_id", None),
            getattr(message, "peer_id", None) if message is not None else None,
        ])

    for candidate in candidates:
        if candidate is None:
            continue
        name = candidate.__class__.__name__.lower()
        kind = str(
            getattr(candidate, "type", None)
            or getattr(candidate, "chat_type", None)
            or getattr(candidate, "peer_type", None)
            or ""
        ).lower()
        if name in ("chat", "chatforbidden", "peerchat") or "group" in kind or "supergroup" in kind:
            return "group"
        if name in ("channel", "channelforbidden"):
            if bool(getattr(candidate, "megagroup", False)):
                return "group"
            if bool(getattr(candidate, "broadcast", False)):
                return "channel"
        if name == "peerchannel":
            # Resolve the full Channel below when metadata is not already available.
            continue
        if bool(getattr(candidate, "is_group", False)) or bool(getattr(candidate, "megagroup", False)):
            return "group"
        if bool(getattr(candidate, "is_channel", False)) or bool(getattr(candidate, "broadcast", False)):
            return "channel"

    if event is not None:
        for attr, result in (("is_group", "group"), ("is_channel", "channel")):
            flag = getattr(event, attr, None)
            if callable(flag):
                try:
                    flag = flag()
                except Exception:
                    flag = None
            if flag is True:
                return result
        if getattr(event, "is_private", None) is False:
            return "group"
    return None


async def _create_private_invite_link(destination, event=None):
    """Resolve a complete entity first, then convert it to InputPeer for invite export."""
    request_type = getattr(splus_functions.messages, "ExportChatInviteRequest", None)
    if request_type is None:
        raise RuntimeError("API ساخت لینک دعوت در نسخه فعلی SPlusPy در دسترس نیست.")

    message = getattr(event, "message", None) if event is not None else None
    candidates = []
    if event is not None:
        # Prefer the event's already-resolved input chat/entity when available.
        for attr in ("input_chat", "_input_chat", "_chat_peer", "peer_id"):
            try:
                value = getattr(event, attr, None)
            except Exception:
                value = None
            if value is not None:
                candidates.append(value)
        if message is not None:
            for attr in ("input_chat", "peer_id"):
                try:
                    value = getattr(message, attr, None)
                except Exception:
                    value = None
                if value is not None:
                    candidates.append(value)
    if destination is not None:
        candidates.append(destination)
    if event is not None:
        chat_id = getattr(event, "chat_id", None)
        if chat_id is not None:
            candidates.append(chat_id)

    get_input_entity = getattr(client, "get_input_entity", None)
    get_entity = getattr(client, "get_entity", None)
    if not callable(get_input_entity):
        raise RuntimeError("متد get_input_entity در کلاینت SPlusPy موجود نیست.")

    input_peer = None
    resolution_errors = []
    seen = set()
    for candidate in candidates:
        if candidate is None:
            continue
        marker = (type(candidate).__name__, repr(candidate))
        if marker in seen:
            continue
        seen.add(marker)

        # First, accept an InputPeer or a complete entity directly.
        try:
            resolved = await _maybe_await(get_input_entity(candidate))
            if resolved is not None:
                input_peer = resolved
                logging.info("Invite peer resolved directly from %s", type(candidate).__name__)
                break
        except Exception as exc:
            resolution_errors.append(f"{type(candidate).__name__}/input: {exc}")

        # A Chat/Channel returned by get_chat may be partial or lack cached
        # access data. Force a full entity lookup, then convert that entity.
        if callable(get_entity):
            try:
                full_entity = await _maybe_await(get_entity(candidate))
                if full_entity is not None:
                    resolved = await _maybe_await(get_input_entity(full_entity))
                    if resolved is not None:
                        input_peer = resolved
                        logging.info(
                            "Invite peer resolved via full entity lookup: %s -> %s",
                            type(candidate).__name__, type(input_peer).__name__
                        )
                        break
            except Exception as exc:
                resolution_errors.append(f"{type(candidate).__name__}/entity: {exc}")

    if input_peer is None:
        detail = " | ".join(resolution_errors[-4:]) or "هیچ مقصد قابل‌تبدیلی در رویداد پیدا نشد."
        raise RuntimeError(f"تبدیل مقصد به InputPeer ناموفق بود: {detail}")

    try:
        request = request_type(peer=input_peer)
        result = await client(request)
    except Exception as exc:
        raise RuntimeError(f"ساخت لینک با مقصد resolve‌شده ({type(input_peer).__name__}) ناموفق بود: {exc}") from exc

    link = getattr(result, "link", None)
    if not isinstance(link, str) or not link.startswith(("https://", "http://")):
        raise RuntimeError("سرور لینک دعوت معتبری برنگرداند.")
    return link


async def _run_consented_private_invites(target_group, invite_url, destination_kind, invitation_message):
    """Join the destination, then process private dialogs except users who revoked invitations."""
    global private_invite_stats
    private_invite_stats = {"running": True, "checked": 0, "added": 0, "links_sent": 0, "failed": 0}
    try:
        # Join the destination using the signed-in self account before inviting anyone.
        if target_group is None:
            join_method = getattr(client, "join_chat", None)
            if not callable(join_method):
                raise RuntimeError("نسخه SPlusPy متد join_chat را ندارد.")
            try:
                target_group = await join_method(invite_url)
            except Exception as join_exc:
                # Already a member: ask Soroush for the chat attached to this invite.
                if "USER_ALREADY_JOINED" not in str(join_exc).upper():
                    raise
                match = re.search(r"/joingroup/([A-Za-z0-9_-]+)", invite_url)
                if not match:
                    raise RuntimeError(
                        "سلف از قبل عضو مقصد است، اما قالب لینک دعوت قابل شناسایی نیست."
                    ) from join_exc
                check_request = getattr(splus_functions.messages, "CheckChatInviteRequest", None)
                if not callable(check_request):
                    raise RuntimeError(
                        "نسخه SPlusPy امکان شناسایی مقصد لینکِ قبلاً عضو‌شده را ندارد؛ کتابخانه را به‌روزرسانی کن."
                    ) from join_exc
                invite_info = await client(check_request(hash=match.group(1)))
                target_group = getattr(invite_info, "chat", None)
                if target_group is None:
                    raise RuntimeError(
                        "سروش لینک را قبلاً عضو‌شده اعلام کرد، اما اطلاعات گروه/کانال را برنگرداند."
                    ) from join_exc

        # Owner-confirmed verbal consent; exclude explicit opt-outs.
        revoked_ids = {str(item) for item in config.get("invitation_revoked_user_ids", [])}
        people = []
        consent_set = set()
        async for dialog in client.iter_dialogs():
            person = getattr(dialog, "entity", None)
            if person is None:
                continue
            # SPlusPy dialog wrappers do not always expose a raw class named
            # exactly "User"; use the dialog's typed flag as the bulk tools do.
            entity_name = person.__class__.__name__.lower()
            is_user_dialog = (
                entity_name in ("user", "userempty")
                or bool(getattr(dialog, "is_user", False))
            )
            if not is_user_dialog:
                continue
            user_id = str(getattr(person, "id", "") or getattr(dialog, "id", ""))
            if (not user_id or user_id in revoked_ids
                    or bool(getattr(person, "bot", False))
                    or bool(getattr(person, "is_self", False))):
                continue
            people.append(person)
            consent_set.add(user_id)
        config["invitation_consent_user_ids"] = sorted(consent_set)
        save_config()

        for person in people:
            if asyncio.current_task().cancelling():
                break
            user_id = str(getattr(person, "id", ""))
            latest_revoked = {str(item) for item in config.get("invitation_revoked_user_ids", [])}
            if user_id in latest_revoked:
                continue
            private_invite_stats["checked"] += 1
            add_succeeded = False
            try:
                input_user = splus_types.InputUser(
                    user_id=int(user_id),
                    access_hash=int(getattr(person, "access_hash"))
                )
                if target_group.__class__.__name__.lower() in ("chat", "chatforbidden"):
                    await client(splus_functions.messages.AddChatUserRequest(
                        chat_id=int(getattr(target_group, "id")), user_id=input_user, fwd_limit=0
                    ))
                else:
                    await client(splus_functions.channels.InviteToChannelRequest(
                        channel=target_group, users=[input_user]
                    ))
                add_succeeded = True
                private_invite_stats["added"] += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.info("Direct invite failed for private user %s; trying invitation message.", user_id, exc_info=True)

            # Only users who could not be added directly receive a fallback invitation.
            if not add_succeeded:
                try:
                    latest_revoked = {str(item) for item in config.get("invitation_revoked_user_ids", [])}
                    if user_id in latest_revoked:
                        continue
                    invitation_text = invitation_message.rstrip() + "\n\n🔗 " + invite_url
                    await client.send_message(person, invitation_text)
                    private_invite_stats["links_sent"] += 1
                except asyncio.CancelledError:
                    raise
                except Exception:
                    private_invite_stats["failed"] += 1
                    logging.warning("Could not send fallback invitation to private user %s.", user_id, exc_info=True)

            if private_invite_stats["checked"] % 20 == 0:
                await asyncio.sleep(5)
            else:
                await asyncio.sleep(2)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logging.exception("Private invite operation failed.")
        private_invite_stats["failed"] += 1
        private_invite_stats["error"] = str(exc)[:240]
    finally:
        private_invite_stats["running"] = False
        try:
            error_line = ("\nخطا: " + private_invite_stats["error"]) if private_invite_stats.get("error") else ""
            await client.send_message("me", "✅ عملیات دعوت پایان یافت.\n"
                f"بررسی‌شده: {private_invite_stats['checked']}\n"
                f"مستقیماً اضافه‌شده: {private_invite_stats['added']}\n"
                f"پیام جایگزین ارسال‌شده: {private_invite_stats['links_sent']}\n"
                f"ناموفق: {private_invite_stats['failed']}" + error_line)
        except Exception:
            logging.info("Private invite operation finished: %s", private_invite_stats)


async def _bulk_execute_operation(operation, targets):
    global _bulk_operation_task
    done = 0
    failed = 0
    try:
        for item_number, entity in enumerate(targets, 1):
            if asyncio.current_task().cancelled():
                break
            try:
                if operation == "archive_private":
                    await client.edit_folder(entity, 1)
                elif operation == "restore_archived":
                    await client.edit_folder(entity, 0)
                elif operation == "delete_private":
                    await client.delete_dialog(entity, revoke=False)
                elif operation == "leave_channels":
                    await client.leave_chat(entity)
                elif operation == "block_private_users":
                    # SPlusPy's block_user wrapper incorrectly passes a list
                    # to BlockRequest, whose schema expects one InputPeer.
                    await client(splus_functions.contacts.BlockRequest(id=entity))
                    tracked = config.setdefault("bulk_blocked_users", [])
                    user_id = str(getattr(entity, "id", ""))
                    if user_id and user_id not in tracked:
                        tracked.append(user_id)
                        save_config()
                elif operation == "unblock_users":
                    # The library wrapper has the same list-vs-single-peer bug.
                    await client(splus_functions.contacts.UnblockRequest(id=entity))
                    tracked = config.setdefault("bulk_blocked_users", [])
                    user_id = str(getattr(entity, "id", ""))
                    if user_id in tracked:
                        tracked.remove(user_id)
                        save_config()
                elif operation == "invite_selected_users":
                    target_entity, record = entity
                    current_consents = config.get("invitation_consent_user_ids", [])
                    if not isinstance(current_consents, list) or str(record["id"]) not in {str(item) for item in current_consents}:
                        raise PermissionError("رضایت دعوت این کاربر لغو شده است.")
                    input_user = splus_types.InputUser(
                        user_id=int(record["id"]),
                        access_hash=int(record["access_hash"]),
                    )
                    target_kind = target_entity.__class__.__name__.lower()
                    if target_kind == "channel":
                        await client(splus_functions.channels.InviteToChannelRequest(
                            channel=target_entity,
                            users=[input_user],
                        ))
                    elif target_kind == "chat":
                        await client(splus_functions.messages.AddChatUserRequest(
                            chat_id=int(getattr(target_entity, "id")),
                            user_id=input_user,
                            fwd_limit=0,
                        ))
                    else:
                        raise ValueError("نوع مقصد پشتیبانی نمی‌شود؛ مقصد باید گروه یا کانال باشد.")
                done += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                failed += 1
                logging.warning("Bulk dialog operation %s failed for %s", operation, getattr(entity, "id", "?"), exc_info=True)
            if operation == "invite_selected_users" and item_number < len(targets):
                # Process invitations in groups of 20, with a pause between groups.
                if item_number % 20 == 0:
                    await asyncio.sleep(5)
                else:
                    await asyncio.sleep(2)
        try:
            await client.send_message("me", f"✅ عملیات گروهی تمام شد.\nموفق: {done}\nناموفق: {failed}")
        except Exception:
            logging.info("Bulk operation finished: %s success, %s failed", done, failed)
    except asyncio.CancelledError:
        try:
            await client.send_message("me", f"⏹ عملیات گروهی لغو شد.\nانجام‌شده: {done}\nناموفق: {failed}")
        except Exception:
            pass
        raise
    finally:
        _bulk_operation_task = None


@client.on_message()
async def on_message(client, event):
    global ENEMY_IDS, private_invite_link_pending_chat, private_invite_pending_url, private_invite_task, _scheduler_task
    try:
        text = (getattr(event, "raw_text", None) or "").strip()

        chat_id = getattr(event, "chat_id", None)
        incoming_private = _event_is_private(event)

        prefix = str(config.get("prefix", ".") or ".")
        is_outgoing = bool(getattr(event, "out", False))
        normalized_incoming = " ".join(
            text.replace("\u200c", " ").replace("\u200d", " ").replace("\u00a0", " ").split()
        )
        # Bare exact NEXORA commands are supported; ordinary sentences are not.
        is_command_message = bool(
            normalized_incoming
            and (normalized_incoming.startswith(prefix) or _is_known_command(normalized_incoming))
        )

        # Manual invite-link flow: use the exact group/channel link supplied by the owner.
        if is_outgoing and private_invite_link_pending_chat is not None:
            if str(chat_id) != str(private_invite_link_pending_chat):
                return
            pending_command = " ".join(text.replace("\\u200c", " ").replace("\\u200d", " ").split())
            if pending_command == prefix + "لغو دعوت خودکار":
                private_invite_link_pending_chat = None
                await _edit_or_reply(event, "⏹ دریافت لینک لغو شد.")
                return
            raw_link_text = str(text or "").replace("\u200b", "").replace("\u200c", "").replace("\u200d", "").replace("\ufeff", "").strip()
            link_match = re.search(r"https?://[^\s<>]+", raw_link_text, re.IGNORECASE)
            invite_url = link_match.group(0).rstrip(".,!?،؛)]}") if link_match else ""
            if not invite_url or not re.match(r"^https?://(?:www\.)?splus\.ir/(?:joingroup|join|[^\s]+)", invite_url, re.IGNORECASE):
                await _edit_or_reply(event, "❌ لینک دعوت معتبر نیست.")
                return
            if private_invite_task is not None and not private_invite_task.done():
                private_invite_link_pending_chat = None
                await _edit_or_reply(event, "⏳ عملیات دعوت دیگری در حال اجراست.")
                return
            private_invite_link_pending_chat = None
            invitation_message = "🌟 سلام رفیق!\n\nیه جمع جذاب منتظرته! ❤️\n\nاگه دوست داری کنارمون باشی، خوشحال می‌شیم بهمون ملحق بشیم.\n\nمنتظرت هستیم! 🚀"
            config["private_invite_message"] = invitation_message
            save_config()
            config["private_invite_group_id"] = "manual-link"
            config["private_invite_link"] = invite_url
            config["private_invite_auto_reply"] = True
            save_config()
            private_invite_task = _spawn_task(
                _run_consented_private_invites(None, invite_url, "link", invitation_message)
            )
            await _edit_or_reply(event, "✅ لینک ثبت شد. عملیات افزودن مستقیم و ارسال پیام جایگزین برای افراد واجد شرایط شروع شد.")
            return

        feature_text = text[len(prefix):].strip() if text.startswith(prefix) else text.strip()

        # Explicit opt-in is recorded only when the user sends the consent phrase in their own private chat.
        if not is_outgoing and incoming_private and text:
            consent_text = " ".join(text.replace("\u200c", " ").replace("\u200d", " ").replace("\u00a0", " ").split()).strip()
            sender_id = getattr(event, "sender_id", None)
            if sender_id is None:
                sender = getattr(event, "sender", None)
                sender_id = getattr(sender, "id", None) if sender is not None else None
            if sender_id is not None and consent_text == "موافقم دعوت کن":
                consent_ids = config.setdefault("invitation_consent_user_ids", [])
                if not isinstance(consent_ids, list):
                    consent_ids = []
                    config["invitation_consent_user_ids"] = consent_ids
                revoked_ids = config.get("invitation_revoked_user_ids", [])
                if isinstance(revoked_ids, list):
                    config["invitation_revoked_user_ids"] = [str(item) for item in revoked_ids if str(item) != str(sender_id)]
                if str(sender_id) not in {str(item) for item in consent_ids}:
                    consent_ids.append(str(sender_id))
                save_config()
                await _edit_or_reply(event, "✅ رضایت دعوت ثبت شد. اگر مدیر عملیات دعوت را فعال کند، دعوت برایت انجام می‌شود.")
                return
            if sender_id is not None and consent_text == "لغو رضایت دعوت":
                consent_ids = config.get("invitation_consent_user_ids", [])
                if isinstance(consent_ids, list):
                    config["invitation_consent_user_ids"] = [str(item) for item in consent_ids if str(item) != str(sender_id)]
                revoked_ids = config.setdefault("invitation_revoked_user_ids", [])
                if not isinstance(revoked_ids, list):
                    revoked_ids = []
                    config["invitation_revoked_user_ids"] = revoked_ids
                if str(sender_id) not in {str(item) for item in revoked_ids}:
                    revoked_ids.append(str(sender_id))
                save_config()
                await _edit_or_reply(event, "✅ رضایت دعوتت لغو شد.")
                return
            if config.get("private_invite_auto_reply", False):
                invite_intents = ("لینک گروه", "لینک کانال", "لینک عضویت", "لینک دعوت", "دعوت به گروه", "دعوت به کانال", "لینک رو بفرست", "لینک را بفرست")
                invite_url = str(config.get("private_invite_link", "")).strip()
                if invite_url and any(phrase in consent_text.lower() for phrase in invite_intents):
                    await _edit_or_reply(event, "🔗 لینک عضویت در گروه/کانال:\n" + invite_url)
                    return


        # Queue reactions before any moderation/protection handler can return.
        # This keeps the reaction feature independent from group-protection logic.
        if (
            not is_outgoing
            and chat_id is not None
            and str(chat_id) in reaction_enabled_chats
        ):
            reaction_target = _resolve_reaction_message(event)
            if getattr(reaction_target, "id", None) is not None:
                _schedule_reaction(reaction_target, chat_id)

        # پاسخ دشمن در اولین فرصت؛ هم گروه و هم پی‌وی، بدون sleep و بدون صف.
        if not is_outgoing and enemy_feature.data.get("enabled", False):
            enemy_sender_id = getattr(event, "sender_id", None)
            if enemy_sender_id is None:
                enemy_sender = getattr(event, "sender", None)
                enemy_sender_id = getattr(enemy_sender, "id", None) if enemy_sender else None
            if enemy_sender_id is None:
                message = getattr(event, "message", None)
                enemy_sender_id = getattr(message, "sender_id", None) if message is not None else None
                if enemy_sender_id is None and message is not None:
                    sender = getattr(message, "sender", None)
                    enemy_sender_id = getattr(sender, "id", None) if sender else None

            if enemy_sender_id is not None and str(enemy_sender_id) in ENEMY_IDS:
                enemy_phrase = enemy_feature.random_phrase()
                if enemy_phrase:
                    try:
                        await _edit_or_reply(event, enemy_phrase)
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        logging.exception("پاسخ فوری دشمن ارسال نشد.")
                return


        # ارسال ❤️: قلب کامل و متقارن، بدون متن؛ رنگ کل قلب هماهنگ عوض می‌شود.
        if is_outgoing and text.strip() == "❤️":
            try:
                await _animate_heart(event, four_at_end=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Heart animation failed")
            return

        # دستور .قلب عشق همان قلب کامل را همراه متن نشان می‌دهد و رنگش عوض می‌شود.
        if is_outgoing and is_command_message and feature_text == "قلب عشق":
            try:
                await _animate_heart(event, "عشق من، این قلب برای تو 💗\n\n")
            except asyncio.CancelledError:
                raise
            except Exception:
                logging.exception("Text heart animation failed")
            return

        if is_outgoing and text.startswith(prefix) and feature_text.strip() == "ساخت عشق":
            try:
                await _typewriter_edit(event, _love_ascii_art())
            except Exception:
                logging.exception("Love ASCII art generation failed")
            return

        if is_outgoing and text.startswith(prefix) and feature_text.replace("‌", " ").strip() in ("ری اکشن", "ریاکشن"):
            try:
                if chat_id is None:
                    await _edit_or_reply(event, "شناسه گفتگو پیدا نشد.")
                    return
                emojis = _parse_reaction_emojis(feature_text)
                target = await event.get_reply_message()
                if target is None:
                    await _edit_or_reply(event, "برای واکنش، روی پیام موردنظر ریپلای کن.")
                    return
                if not emojis:
                    await _edit_or_reply(event, "ایموجی‌های پیش‌فرض در دسترس نیستند.")
                    return
                _schedule_reaction(target, chat_id, random.choice(emojis))
                await _edit_or_reply(event, "✅ فقط روی پیام ریپلای‌شده واکنش ثبت شد. برای حالت گروهی: .ری اکشن گروه")
            except Exception:
                logging.exception("One-shot reaction failed")
                await _edit_or_reply(event, "ثبت واکنش ناموفق بود؛ گزارش خطا ثبت شد.")
            return

        if is_outgoing and text.startswith(prefix) and feature_text.replace("‌", " ").strip() in ("ری اکشن گروه", "ری اکشن خودکار"):
            if chat_id is None:
                await _edit_or_reply(event, "شناسه گفتگو پیدا نشد.")
                return
            reaction_enabled_chats.add(str(chat_id))
            await _edit_or_reply(event, "✅ واکنش خودکار پیام‌های جدید این گفتگو فعال شد. برای توقف: .حذف ری اکشن")
            return

        if is_outgoing and text.startswith(prefix) and feature_text.replace("‌", " ").strip() in ("حذف ری اکشن", "ری اکشن حذف"):
            if chat_id is None:
                await _edit_or_reply(event, "شناسه گفتگو پیدا نشد.")
                return
            await _edit_or_reply(event, "⏳ در حال متوقف‌کردن ری‌اکشن...")
            key = str(chat_id)
            reaction_enabled_chats.discard(key)
            pending = reaction_tasks.pop(key, None)
            if pending:
                for task in list(pending):
                    if not task.done():
                        task.cancel()
            reaction_locks.pop(key, None)
            await _edit_or_reply(event, "✅ ری‌اکشن خودکار همین گروه متوقف شد.")
            return

        # تمام فرمان‌ها فقط با پیشوند نقطه اجرا می‌شوند؛ متن عادی هرگز فرمان نیست.
        if is_outgoing and is_command_message:
            command_text = text[len(prefix):].strip() if text.startswith(prefix) else text.strip()
            normalized_command = " ".join(command_text.replace("\u200c", " ").replace("\u200d", " ").replace("\u00a0", " ").split())

            # QR_CODE_V1: create a QR code from user text or a URL.
            qr_match = re.fullmatch(r"ساخت\s*(?:آر\s*کد|ار\s*کد|آرکد|ارکد|qr)(?:\s+(.+))?", normalized_command, re.IGNORECASE | re.DOTALL)
            if qr_match:
                qr_payload = (qr_match.group(1) or "").strip()
                if not qr_payload:
                    try:
                        qr_reply = await event.get_reply_message()
                        qr_payload = str(getattr(qr_reply, "raw_text", None) or getattr(qr_reply, "message", None) or "").strip() if qr_reply else ""
                    except Exception:
                        qr_payload = ""
                if not qr_payload:
                    await _edit_or_reply(event, "برای ساخت QR متن یا لینک را بعد از دستور بنویس؛ یا روی پیام متنی ریپلای کن و «ساخت آرکد» بفرست.")
                    return
                if len(qr_payload) > 2000:
                    await _edit_or_reply(event, "❌ متن QR بیش از ۲۰۰۰ نویسه است.")
                    return
                qr_path = None
                try:
                    import qrcode
                    qr_image = qrcode.QRCode(
                        version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                        box_size=10, border=4,
                    )
                    qr_image.add_data(qr_payload)
                    qr_image.make(fit=True)
                    qr_bitmap = qr_image.make_image(fill_color="black", back_color="white")
                    with tempfile.NamedTemporaryFile(prefix="nexora_qr_", suffix=".png", delete=False) as qr_file:
                        qr_path = qr_file.name
                    qr_bitmap.save(qr_path, format="PNG")
                    await client.send_file(chat_id, qr_path)
                    await _edit_or_reply(event, "✅ کد QR ساخته و ارسال شد.")
                except ImportError:
                    await _edit_or_reply(event, "❌ ابزار QR نصب نیست. وابستگی qrcode را نصب کن.")
                except Exception:
                    logging.exception("QR code generation or upload failed")
                    await _edit_or_reply(event, "❌ ساخت یا ارسال QR ناموفق بود؛ خطا در گزارش برنامه ثبت شد.")
                finally:
                    if qr_path:
                        try:
                            Path(qr_path).unlink(missing_ok=True)
                        except OSError:
                            logging.warning("QR temp file cleanup failed: %s", qr_path)
                return

            # Repeat a replied-to text message in this group at a user-selected interval.
            repeat_match = re.fullmatch(
                r"(?:تکرار پیام|ارسال تکراری|تنظیم پیام)\s+(\d+)\s*(ثانیه|ثانیه‌ای|دقیقه|دقیقه‌ای|ساعت|ساعتی)?",
                normalized_command,
            )
            if repeat_match:
                if incoming_private or chat_id is None:
                    await _edit_or_reply(event, "❌ این فرمان را داخل گروه موردنظر اجرا کن.")
                    return
                reply_getter = getattr(event, "get_reply_message", None)
                replied = await _maybe_await(reply_getter()) if callable(reply_getter) else None
                if replied is None:
                    await _edit_or_reply(event, "برای انتخاب پیام، اول روی پیام متنی موردنظر ریپلای کن و بعد فرمان را بفرست.")
                    return
                repeated_text = (
                    getattr(replied, "raw_text", None)
                    or getattr(replied, "text", None)
                    or getattr(replied, "message", None)
                )
                if not isinstance(repeated_text, str) or not repeated_text.strip():
                    await _edit_or_reply(event, "❌ پیام ریپلای‌شده متن قابل‌ارسال ندارد؛ روی یک پیام متنی ریپلای کن.")
                    return
                amount = int(repeat_match.group(1))
                unit = repeat_match.group(2) or "ثانیه"
                multiplier = 1 if unit.startswith("ثانیه") else (60 if unit.startswith("دقیقه") else 3600)
                interval_seconds = amount * multiplier
                if interval_seconds < 10:
                    await _edit_or_reply(event, "❌ حداقل فاصله ارسال ۱۰ ثانیه است.")
                    return
                if interval_seconds > 30 * 24 * 3600:
                    await _edit_or_reply(event, "❌ حداکثر فاصله ارسال ۳۰ روز است.")
                    return
                repeating = config.setdefault("repeating_messages", {})
                if not isinstance(repeating, dict):
                    repeating = {}
                    config["repeating_messages"] = repeating
                repeating[str(chat_id)] = {
                    "target": chat_id,
                    "message": repeated_text.strip(),
                    "interval_seconds": interval_seconds,
                    "next_send_at": (iran_now() + timedelta(seconds=interval_seconds)).isoformat(),
                    "enabled": True,
                }
                save_config()
                if _scheduler_task is None or _scheduler_task.done():
                    start_scheduler()
                await _edit_or_reply(event, 
                    "✅ ارسال تکراری همین گفتگو تنظیم شد.\n"
                    f"فاصله: هر {amount} {unit}\n"
                    "برای توقف: .توقف تکرار پیام"
                )
                return

            if normalized_command in ("توقف تکرار پیام", "لغو تکرار پیام"):
                if chat_id is None:
                    await _edit_or_reply(event, "شناسه گفتگو پیدا نشد.")
                    return
                repeating = config.setdefault("repeating_messages", {})
                job = repeating.pop(str(chat_id), None) if isinstance(repeating, dict) else None
                save_config()
                await _edit_or_reply(event, "⏹ ارسال تکراری همین گفتگو متوقف شد." if job else "در این گفتگو ارسال تکراری فعالی وجود ندارد.")
                return

            if normalized_command in ("وضعیت تکرار پیام", "وضعیت پیام تکراری"):
                repeating = config.setdefault("repeating_messages", {})
                job = repeating.get(str(chat_id)) if isinstance(repeating, dict) else None
                if not isinstance(job, dict) or not job.get("enabled"):
                    await _edit_or_reply(event, "در این گفتگو ارسال تکراری فعالی وجود ندارد.")
                else:
                    await _edit_or_reply(event, 
                        "📣 ارسال تکراری فعال است.\n"
                        f"فاصله: {job.get('interval_seconds')} ثانیه\n"
                        "برای توقف: .توقف تکرار پیام"
                    )
                return

            # Build the private-dialog index in memory only; never persist contacts.
            global _bulk_operation_task
            if normalized_command == "دعوت همه پیوی ها":
                if incoming_private or chat_id is None:
                    await _edit_or_reply(event, "❌ دستور را در پیوی خودت با سلف بفرست؛ سپس لینک دعوت گروه یا کانال را ارسال کن.")
                    return
                if private_invite_task is not None and not private_invite_task.done():
                    await _edit_or_reply(event, "⏳ عملیات دعوت از قبل در حال اجراست.")
                    return
                private_invite_link_pending_chat = str(chat_id)
                await _edit_or_reply(event, "🔗 لینک دعوت گروه یا کانال را بفرست.\nبرای لغو: .لغو دعوت خودکار")
                return

            if normalized_command == "وضعیت دعوت":
                state = "در حال اجرا" if private_invite_task is not None and not private_invite_task.done() else "متوقف"
                await _edit_or_reply(event, f"📊 وضعیت دعوت: {state}\nبررسی‌شده: {private_invite_stats['checked']}\nاضافه‌شده: {private_invite_stats['added']}\nلینک ارسال‌شده: {private_invite_stats['links_sent']}\nناموفق: {private_invite_stats['failed']}")
                return

            if normalized_command == "لغو دعوت خودکار":
                private_invite_link_pending_chat = None
                private_invite_pending_url = None
                if private_invite_task is not None and not private_invite_task.done():
                    private_invite_task.cancel()
                    await asyncio.gather(private_invite_task, return_exceptions=True)
                config["private_invite_auto_reply"] = False
                save_config()
                await _edit_or_reply(event, "⏹ انتظار لینک یا عملیات دعوت متوقف شد.")
                return

            # Bulk dialog management: each command starts its operation immediately.
            bulk_commands = {
                "آرشیو همه پیوی": ("archive_private", "آرشیو پیوی‌های کاربران"),
                "بازگردانی همه آرشیو": ("restore_archived", "بازگردانی گفتگوهای آرشیوشده"),
                "حذف همه پیوی": ("delete_private", "حذف گفتگوهای خصوصی"),
                "ترک همه کانال": ("leave_channels", "خروج از کانال‌های پخشی"),
                "بلاک کاربران پیوی": ("block_private_users", "بلاک کاربران واقعی پیوی"),
                "آن بلاک همه کاربران": ("unblock_users", "آزادسازی کاربران بلاک‌شده توسط NEXORA"),
                "آن‌بلاک همه کاربران": ("unblock_users", "آزادسازی کاربران بلاک‌شده توسط NEXORA"),
                "آن‌بلاک همه کاربران بلاک‌شده": ("unblock_users", "آزادسازی کاربران بلاک‌شده توسط NEXORA"),
            }
            if normalized_command in bulk_commands:
                if _bulk_operation_task is not None and not _bulk_operation_task.done():
                    await _edit_or_reply(event, "⏳ یک عملیات گروهی در حال اجراست؛ برای متوقف‌کردنش .لغو عملیات را بفرست.")
                    return
                operation, label = bulk_commands[normalized_command]
                try:
                    targets = await _bulk_collect_dialogs(operation)
                except Exception as exc:
                    logging.exception("Bulk dialog collection failed")
                    await _edit_or_reply(event, f"❌ دریافت فهرست موارد ناموفق بود: {exc}")
                    return
                if not targets:
                    await _edit_or_reply(event, f"موردی برای «{label}» پیدا نشد.")
                    return
                warning = ""
                if operation == "delete_private":
                    warning = "\n⚠️ توجه: حذف گفتگوها برگشت‌پذیر نیست و پیام‌ها برای طرف مقابل حذف نمی‌شوند."
                elif operation == "leave_channels":
                    warning = "\n⚠️ خروج از کانال‌ها انجام می‌شود؛ برای عضویت دوباره باید دستی اقدام کنی."
                elif operation == "block_private_users":
                    warning = "\nفقط کاربران واقعی پیوی بلاک می‌شوند؛ ربات‌ها، گروه‌ها و کانال‌ها مستثنا هستند."
                elif operation == "unblock_users":
                    warning = "\nفقط افرادی آزاد می‌شوند که با فرمان بلاک کاربران پیوی همین نسخه بلاک شده‌اند."
                _bulk_operation_task = _spawn_task(_bulk_execute_operation(operation, targets))
                await _edit_or_reply(event, 
                    f"🚀 عملیات «{label}» شروع شد.\n"
                    f"تعداد موارد: {len(targets)}{warning}\n"
                    "برای توقف عملیاتِ در حال اجرا: .لغو عملیات"
                )
                return

            if normalized_command == "لغو عملیات":
                task = _bulk_operation_task
                if task is not None and not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    await _edit_or_reply(event, "⏹ درخواست توقف عملیات ثبت شد. مواردی که قبلاً انجام شده‌اند قابل بازگردانی خودکار نیستند.")
                else:
                    await _edit_or_reply(event, "هیچ عملیات گروهیِ در حال اجرایی وجود ندارد.")
                return

            if normalized_command in ("آرشیو", "بازگردانی آرشیو"):
                if chat_id is None:
                    await _edit_or_reply(event, "شناسه این گفتگو پیدا نشد.")
                    return
                try:
                    folder_id = 1 if normalized_command == "آرشیو" else 0
                    await client.edit_folder(int(chat_id), folder_id)
                    await _edit_or_reply(event, 
                        "📁 این گفتگو به آرشیو منتقل شد."
                        if folder_id == 1 else "↩️ این گفتگو از آرشیو خارج شد."
                    )
                except Exception as exc:
                    logging.exception("Single dialog archive operation failed")
                    await _edit_or_reply(event, f"❌ تغییر وضعیت آرشیو ناموفق بود: {exc}")
                return

            if normalized_command == "آرشیوها":
                archived = []
                seen = set()
                async for dialog in client.iter_dialogs():
                    entity = getattr(dialog, "entity", None)
                    folder_id = getattr(dialog, "folder_id", None)
                    if folder_id is None:
                        folder_id = getattr(dialog, "folder", None)
                        if hasattr(folder_id, "id"):
                            folder_id = getattr(folder_id, "id", None)
                    entity_id = getattr(entity, "id", None) if entity is not None else None
                    if entity is None or folder_id != 1 or entity_id in seen:
                        continue
                    seen.add(entity_id)
                    title = (
                        getattr(entity, "title", None)
                        or getattr(entity, "first_name", None)
                        or getattr(entity, "username", None)
                        or str(entity_id)
                    )
                    archived.append((entity_id, str(title)))
                if not archived:
                    await _edit_or_reply(event, "📁 گفتگوی آرشیوشده‌ای پیدا نشد.")
                else:
                    lines = ["📁 فهرست گفتگوهای آرشیوشده:"]
                    lines.extend(f"• {title} — {entity_id}" for entity_id, title in archived[:100])
                    if len(archived) > 100:
                        lines.append(f"… و {len(archived) - 100} گفتگوی دیگر")
                    await _edit_or_reply(event, "\n".join(lines))
                return

            if normalized_command == "فوروارد مبدأ":
                try:
                    marked_chat_id = await _forward_marked_chat_id(event)
                except Exception:
                    logging.exception("خطا در تشخیص نوع گفتگوی مبدأ.")
                    marked_chat_id = None
                if marked_chat_id is None:
                    await _edit_or_reply(event, "❌ شناسه یا نوع این گفتگو تشخیص داده نشد؛ دوباره داخل خود گفتگو دستور را بفرست.")
                    return
                config["forward_source_chat_id"] = str(marked_chat_id)
                save_config()
                await _edit_or_reply(event, f"✅ مبدأ ذخیره شد. شناسه علامت‌دار: {marked_chat_id}\nحالا در گفتگوی مقصد .فوروارد روشن را بفرست.")
                return
            if normalized_command == "فوروارد روشن":
                if not config.get("forward_source_chat_id"):
                    await _edit_or_reply(event, "❌ اول داخل کانال/گفتگوی مبدأ دستور .فوروارد مبدأ را بفرست.")
                    return
                try:
                    marked_chat_id = await _forward_marked_chat_id(event)
                except Exception:
                    logging.exception("خطا در تشخیص نوع گفتگوی مقصد.")
                    marked_chat_id = None
                if marked_chat_id is None:
                    await _edit_or_reply(event, "❌ شناسه یا نوع گفتگوی مقصد تشخیص داده نشد؛ دوباره داخل خود گفتگو دستور را بفرست.")
                    return
                config["forward_destination_chat_id"] = str(marked_chat_id)
                config["forward_loop_enabled"] = True
                save_config()
                start_forward_history_loop()
                await _edit_or_reply(event, "✅ فوروارد حلقه‌ای روشن شد؛ پیام‌های مبدأ از قدیمی به جدید، دسته‌های ۸تایی ارسال می‌شوند و پس از پایان دوباره از ابتدا شروع می‌شود. برای توقف .فوروارد خاموش را بفرست.")
                return
            if normalized_command == "فوروارد خاموش":
                stop_forward_history_loop()
                await _edit_or_reply(event, "⏹ فوروارد حلقه‌ای خاموش شد.")
                return
            if normalized_command == "فوروارد وضعیت":
                enabled = bool(config.get("forward_loop_enabled", False))
                source = config.get("forward_source_chat_id") or "تنظیم نشده"
                destination = config.get("forward_destination_chat_id") or "تنظیم نشده"
                await _edit_or_reply(event, 
                    f"وضعیت فوروارد: {'روشن' if enabled else 'خاموش'}\n"
                    f"مبدأ: {source}\nمقصد: {destination}"
                )
                return
            if command_text.replace("‌", " ").strip() in ("پروفایل کپی", "کپی پروفایل"):
                try:
                    reply_msg, sender_id = await _reply_sender_id(event)
                    if reply_msg is None:
                        await _edit_or_reply(event, "برای کپی پروفایل، اول روی پیام همان شخص ریپلای کن و سپس .کپی پروفایل را بفرست.")
                        return
                    if sender_id is None:
                        sender = getattr(reply_msg, "sender", None)
                        sender_id = getattr(sender, "id", None) if sender is not None else None
                    if sender_id is None:
                        await _edit_or_reply(event, "شناسه فرستنده پیام ریپلای‌شده پیدا نشد؛ روی یک پیام مستقیم از همان شخص ریپلای کن.")
                        return

                    user = getattr(reply_msg, "sender", None)
                    get_sender = getattr(reply_msg, "get_sender", None)
                    if callable(get_sender):
                        try:
                            resolved = await _maybe_await(get_sender())
                            if resolved is not None:
                                user = resolved
                        except Exception:
                            logging.debug("Could not resolve sender from replied message", exc_info=True)

                    if user is None:
                        get_user = getattr(client, "get_user", None)
                        if callable(get_user):
                            user = await _maybe_await(get_user(int(sender_id)))
                    if user is None:
                        raise RuntimeError("اطلاعات حساب فرستنده از سروش‌پلاس دریافت نشد.")

                    def profile_value(obj, *names):
                        for name in names:
                            value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
                            if value not in (None, ""):
                                return str(value)
                        return "ندارد"

                    first = profile_value(user, "first_name", "name", "title")
                    last = profile_value(user, "last_name")
                    full_name = " ".join(x for x in (first, last) if x != "ندارد") or "بدون نام"
                    username = profile_value(user, "username")
                    about = profile_value(user, "about", "bio")
                    resolved_id = profile_value(user, "id")
                    if resolved_id == "ندارد":
                        resolved_id = str(sender_id)
                    status = profile_value(user, "status")
                    username_text = username if username == "ندارد" or username.startswith("@") else "@" + username
                    details = (
                        "👤 پروفایل کپی‌شده\n"
                        "━━━━━━━━━━━━━━━━━━\n"
                        f"نام: {full_name}\n"
                        f"نام کاربری: {username_text}\n"
                        f"شناسه: {resolved_id}\n"
                        f"بیو: {about}\n"
                        f"وضعیت: {status}"
                    )

                    me = await _maybe_await(client.get_me())
                    saved_chat_id = getattr(me, "id", None)
                    if saved_chat_id is None:
                        saved_chat_id = "me"

                    sent_photo = False
                    download_photo = getattr(client, "download_profile_photo", None)
                    send_file = getattr(client, "send_file", None)
                    if callable(download_photo) and callable(send_file):
                        try:
                            with tempfile.TemporaryDirectory(prefix="nexora_profile_") as tmp_dir:
                                photo_path = Path(tmp_dir) / "profile_photo.jpg"
                                downloaded = await _maybe_await(download_photo(user, file=str(photo_path)))
                                candidate = downloaded if isinstance(downloaded, (str, Path)) else str(photo_path)
                                if isinstance(downloaded, (bytes, bytearray)):
                                    photo_path.write_bytes(downloaded)
                                    candidate = str(photo_path)
                                if candidate and Path(candidate).is_file() and Path(candidate).stat().st_size:
                                    await _maybe_await(send_file(saved_chat_id, str(candidate), caption=details))
                                    sent_photo = True
                        except Exception:
                            logging.warning("Profile photo copy failed; sending profile text only.", exc_info=True)

                    if not sent_photo:
                        await _maybe_await(client.send_message(saved_chat_id, details))
                    await _edit_or_reply(event, "✅ پروفایل شخصی که روی پیامش ریپلای کردی به پیام‌های ذخیره‌شده کپی شد.")
                except Exception as exc:
                    logging.exception("Profile copy failed")
                    try:
                        await _edit_or_reply(event, f"❌ کپی پروفایل انجام نشد: {exc}")
                    except Exception:
                        logging.exception("Could not send profile-copy error reply")
                return

            if command_text in ("توقف همگانی", "توقف‌همگانی"):
                cancelled = 0
                current_task = asyncio.current_task()
                for task in list(background_tasks):
                    if task is not current_task and not task.done():
                        task.cancel()
                        cancelled += 1
                background_tasks.clear()
                for task_map in (spam_tasks, reaction_tasks, action_tasks):
                    for task_or_set in list(task_map.values()):
                        tasks = task_or_set if isinstance(task_or_set, (set, list, tuple)) else (task_or_set,)
                        for task in list(tasks):
                            if task and not task.done():
                                task.cancel()
                                cancelled += 1
                    task_map.clear()
                reaction_enabled_chats.clear()
                reaction_locks.clear()
                if _scheduler_task is not None and not _scheduler_task.done():
                    _scheduler_task.cancel()
                    cancelled += 1
                _scheduler_task = None
                await stop_banner_loop()
                await stop_profile_clock(restore=True)
                await _edit_or_reply(event, f"⛔ توقف همگانی انجام شد؛ {cancelled} کار پس‌زمینه متوقف شد.")
                return
            if command_text.startswith("بازی"):
                game_arg = command_text[len("بازی"):].strip()
                chat_key = str(chat_id)
                if game_arg in ("تاس", "dice"):
                    await _edit_or_reply(event, f"🎲 عدد تاس: {random.randint(1, 6)}")
                elif game_arg in ("سکه", "شیر یا خط", "coin"):
                    await _edit_or_reply(event, "🪙 " + random.choice(("شیر", "خط")))
                elif game_arg in ("سنگ کاغذ قیچی", "سنگ‌کاغذ‌قیچی", "rps", "سنگ", "کاغذ", "قیچی") or game_arg.startswith(("سنگ‌کاغذ‌قیچی ", "سنگ کاغذ قیچی ")):
                    if game_arg.startswith("سنگ‌کاغذ‌قیچی "):
                        player = game_arg[len("سنگ‌کاغذ‌قیچی "):].strip()
                    elif game_arg.startswith("سنگ کاغذ قیچی "):
                        player = game_arg[len("سنگ کاغذ قیچی "):].strip()
                    else:
                        player = game_arg if game_arg in ("سنگ", "کاغذ", "قیچی") else ""
                    if player not in ("سنگ", "کاغذ", "قیچی"):
                        await _edit_or_reply(event, "✊ انتخابت را بنویس: .بازی سنگ‌کاغذ‌قیچی سنگ / کاغذ / قیچی")
                    else:
                        bot_choice = random.choice(("سنگ", "کاغذ", "قیچی"))
                        if player == bot_choice:
                            result = "مساوی شد!"
                        elif (player, bot_choice) in (("سنگ", "قیچی"), ("کاغذ", "سنگ"), ("قیچی", "کاغذ")):
                            result = "تو بردی! 🎉"
                        else:
                            result = "این دور من بردم! 😄"
                        await _edit_or_reply(event, f"تو: {player}\nمن: {bot_choice}\n{result}")
                elif game_arg in ("حدس", "حدس عدد", "حدس شروع"):
                    secret = random.randint(1, 100)
                    game_sessions[chat_key] = secret
                    await _edit_or_reply(event, "🎯 عددی بین ۱ تا ۱۰۰ انتخاب کردم؛ با .بازی حدس ۵۰ حدس بزن!")
                elif game_arg.startswith("حدس "):
                    raw_guess = game_arg[len("حدس "):].strip()
                    if chat_key not in game_sessions:
                        await _edit_or_reply(event, "اول بازی را شروع کن: .بازی حدس")
                    else:
                        try:
                            guess = int(raw_guess)
                            if not 1 <= guess <= 100:
                                raise ValueError
                            secret = game_sessions[chat_key]
                            if guess == secret:
                                game_sessions.pop(chat_key, None)
                                await _edit_or_reply(event, "🎉 آفرین! درست حدس زدی. برای دور بعد .بازی حدس")
                            elif guess < secret:
                                await _edit_or_reply(event, "🔼 عدد من بزرگ‌تره؛ دوباره حدس بزن.")
                            else:
                                await _edit_or_reply(event, "🔽 عدد من کوچک‌تره؛ دوباره حدس بزن.")
                        except ValueError:
                            await _edit_or_reply(event, "یک عدد صحیح بین ۱ تا ۱۰۰ وارد کن؛ نمونه: .بازی حدس ۵۰")
                else:
                    await _edit_or_reply(event, "🎮 بازی‌ها: .بازی حدس، .بازی تاس، .بازی سکه، .بازی سنگ‌کاغذ‌قیچی")
                return
            removed_prefixes = ("ماشین حساب", "حساب ", "تبدیل ارز", "قیمت ارز", "ترجمه ", "جستجو ", "متن عکس", "سکوت پیوی", "فیلتر", "ویرایش ", "ویرایش", "help", "راهنما", "توضیحات", "ساعت گروه")
            if command_text.startswith(removed_prefixes):
                await _edit_or_reply(event, "این دستور در نسخه جدید NEXORA SELF حذف شده است.")
                return
            if command_text == "حالت آفلاین روشن":
                config["offline_mode"] = True
                answered_chats.clear()
                save_config()
                await _edit_or_reply(event, "حالت آفلاین روشن شد.")
                return
            if command_text == "حالت آفلاین خاموش":
                config["offline_mode"] = False
                save_config()
                await _edit_or_reply(event, "حالت آفلاین خاموش شد.")
                return
            if command_text.startswith("تنظیم متن حالت آفلاین "):
                value = command_text[len("تنظیم متن حالت آفلاین "):].strip()
                if value:
                    config["offline_text"] = value
                    save_config()
                    await _edit_or_reply(event, "متن حالت آفلاین ذخیره شد.")
                else:
                    await _edit_or_reply(event, "متن حالت آفلاین را وارد کن.")
                return

            if command_text.startswith("آهنگ ") or command_text.startswith("ویدیو "):
                media_kind, media_path = command_text.split(" ", 1)
                media_path = media_path.strip().strip('"').strip("'")
                if not media_path:
                    await _edit_or_reply(event, "مسیر فایل را بعد از دستور وارد کن.")
                    return
                path_obj = Path(media_path).expanduser()
                if not path_obj.is_file():
                    await _edit_or_reply(event, "فایل در این مسیر پیدا نشد.")
                    return
                try:
                    if media_kind == "ویدیو":
                        await client.send_file(chat_id, str(path_obj), video_note=True)
                    else:
                        await client.send_file(chat_id, str(path_obj))
                    await _edit_or_reply(event, "فایل ارسال شد.")
                except Exception:
                    logging.exception("ارسال فایل از مسیر ناموفق بود.")
                    await _edit_or_reply(event, "ارسال فایل ناموفق بود؛ گزارش خطا ثبت شد.")
                return

            if command_text.startswith(("ری اکشن ", "ری‌اکشن ", "ریاکشن ")):
                await _edit_or_reply(event, "برای ری‌اکشن تصادفی، فقط دستور .ری اکشن را بدون ایموجی و با ریپلای بفرست.")
                return

            if command_text == "فونت‌ها":
                await _edit_or_reply(event, "۵ بخش فونت در دسترس است. برای دیدن نمونه‌ها، دستور فونت ۱ تا فونت ۵ را بفرست. برای فعال‌سازی: فونت پیام روشن")
                return
            if re.fullmatch(r"فونت\s*[1-5۱-۵]", command_text):
                section=int(command_text[-1].translate(str.maketrans("۱۲۳۴۵","12345")))
                start=(section-1)*100+1
                await _edit_or_reply(event, f"【 بخش {section} فونت 】\n"+"\n".join(f"{n}. {_font_for_number(n,'سلام دوست من')}" for n in range(start,start+100)))
                return
            if command_text == "فونت پیام روشن":
                config["font_choice_pending"]=True
                save_config()
                await _edit_or_reply(event,"شماره فونت دلخواه را از بخش‌های فونت بفرست.")
                return
            if command_text == "فونت پیام خاموش":
                config["message_font_style"]=0
                config["font_choice_pending"]=False
                save_config()
                await _edit_or_reply(event,"فونت پیام خاموش شد.")
                return
            if command_text == "قاب‌ها":
                await _edit_or_reply(event,"۵ بخش قاب در دسترس است. برای دیدن هر بخش، دستور قاب ۱ تا قاب ۵ را بفرست. برای فعال‌سازی: قاب پیام روشن")
                return
            if re.fullmatch(r"قاب\s*[1-5۱-۵]",command_text):
                section=int(command_text[-1].translate(str.maketrans("۱۲۳۴۵","12345")))
                start=(section-1)*100+1
                await _edit_or_reply(event,f"【 بخش {section} قاب 】\n"+"\n".join(f"{n}. {_frame_for_number(n)[0]}نمونه پیام{_frame_for_number(n)[1]}" for n in range(start,start+100)))
                return
            if command_text == "قاب پیام روشن":
                config["frame_choice_pending"]=True
                save_config()
                await _edit_or_reply(event,"شماره قاب دلخواه را از بخش‌های قاب بفرست.")
                return
            if command_text == "قاب پیام خاموش":
                config["message_frame_style"]=0
                config["frame_choice_pending"]=False
                save_config()
                await _edit_or_reply(event,"قاب پیام خاموش شد.")
                return

            if command_text == "تایپ روشن":
                config["typewriter_enabled"] = True
                save_config()
                await _edit_or_reply(event, "تایپ تدریجی روشن شد.")
                return
            if command_text == "تایپ خاموش":
                config["typewriter_enabled"] = False
                save_config()
                await _edit_or_reply(event, "تایپ تدریجی خاموش شد.")
                return

            if command_text == "ساعت پیام روشن":
                config["message_clock_enabled"] = True
                save_config()
                await _edit_or_reply(event, "ساعت پیام روشن شد؛ زمان به ابتدای پیام‌های خروجی اضافه می‌شود.")
                return

            if command_text == "ساعت پیام خاموش":
                config["message_clock_enabled"] = False
                save_config()
                await _edit_or_reply(event, "ساعت پیام خاموش شد.")
                return

            if command_text.startswith("لقب ") or command_text == "لقب‌ها":
                nicknames = config.setdefault("nicknames", {})
                sub = command_text[3:].strip() if command_text != "لقب‌ها" else "فهرست"
                if sub == "فهرست":
                    listing = "\n".join(f"• {uid}: {name}" for uid, name in nicknames.items())
                    await _edit_or_reply(event, "لقب‌های ذخیره‌شده:\n" + (listing or "فهرست خالی است."))
                elif sub == "پاکسازی":
                    config["nicknames"] = {}
                    save_config()
                    await _edit_or_reply(event, "همه لقب‌های ذخیره‌شده پاک شدند.")
                elif sub.startswith("افزودن "):
                    reply_msg, uid = await _reply_sender_id(event)
                    name = sub[len("افزودن "):].strip()
                    if uid is None or not name:
                        await _edit_or_reply(event, "روی پیام شخص ریپلای کن و بنویس: لقب افزودن نام دلخواه")
                    else:
                        nicknames[str(uid)] = name[:64]
                        save_config()
                        await _edit_or_reply(event, f"لقب «{name[:64]}» برای شناسه {uid} ذخیره شد.")
                elif sub == "حذف":
                    reply_msg, uid = await _reply_sender_id(event)
                    if uid is None:
                        await _edit_or_reply(event, "برای حذف لقب، روی پیام همان شخص ریپلای کن.")
                    elif nicknames.pop(str(uid), None) is None:
                        await _edit_or_reply(event, "برای این شخص لقبی ذخیره نشده است.")
                    else:
                        save_config()
                        await _edit_or_reply(event, "لقب این شخص حذف شد.")
                else:
                    await _edit_or_reply(event, "دستورها: لقب افزودن نام (با ریپلای)، لقب حذف (با ریپلای)، لقب‌ها، لقب پاکسازی")
                return

            if command_text == "زمان‌بندی پاکسازی" or command_text == "زمانبندی پاکسازی":
                config["scheduled_messages"] = []
                save_config()
                await _edit_or_reply(event, "همه پیام‌های زمان‌بندی‌شده لغو شدند.")
                return

            if command_text.startswith("زمان‌بندی ") or command_text.startswith("زمانبندی "):
                raw = command_text.split(" ", 1)[1].strip()
                parts_job = raw.split(maxsplit=3)
                if len(parts_job) < 4:
                    await _edit_or_reply(event, "فرمت: زمان‌بندی 2026-12-13 19:30 @user متن پیام\nبرای گروه: g:@group")
                    return
                date_part, time_part, target, message_body = parts_job
                try:
                    send_at = datetime.strptime(date_part + " " + time_part, "%Y-%m-%d %H:%M").replace(tzinfo=TEHRAN_TZ)
                    if send_at <= iran_now():
                        raise ValueError("زمان باید در آینده باشد.")
                    if not (target.startswith("@") or target.startswith("g:@")):
                        raise ValueError("مقصد باید @username یا g:@group باشد.")
                    target_value = target[2:] if target.startswith("g:") else target
                    if not message_body.strip():
                        raise ValueError("متن پیام خالی است.")
                    job = {"send_at": send_at.isoformat(), "target": target_value, "message": message_body.strip()}
                    config.setdefault("scheduled_messages", []).append(job)
                    save_config()
                    start_scheduler()
                    await _edit_or_reply(event, "پیام زمان‌بندی شد. برای لغو همه پیام‌های زمان‌بندی‌شده: زمان‌بندی پاکسازی")
                except Exception as exc:
                    await _edit_or_reply(event, f"زمان‌بندی انجام نشد: {exc}")
                return

            if command_text == "اطلاعات" or command_text.startswith("اطلاعات "):
                parts = command_text.split(maxsplit=1)
                target_id = None

                if len(parts) == 2:
                    raw_id = parts[1].strip()
                    if raw_id.isdigit():
                        target_id = int(raw_id)
                    else:
                        await _edit_or_reply(event, 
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
                        await _edit_or_reply(event, 
                            "روی پیام کاربر ریپلای کن و .اطلاعات بزن، "
                            "یا از .اطلاعات آیدی_عددی استفاده کن."
                        )
                        return

                try:
                    user = await client.get_user(target_id)

                    if user is None:
                        await _edit_or_reply(event, 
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

                    await _edit_or_reply(event, "\n".join(lines))

                except Exception:
                    logging.exception("دریافت اطلاعات کاربر ناموفق بود.")
                    await _edit_or_reply(event, 
                        "دریافت اطلاعات ناموفق بود. ممکن است آیدی در دسترس "
                        "نباشد یا API اجازهٔ دریافت اطلاعات را ندهد."
                    )

                return

            # ارسال همگانی یک‌باره از پیام‌های ذخیره‌شده؛ بخش اسپم دست‌نخورده است.
            if command_text in ("همگانی", "ارسال همگانی"):
                try:
                    me = await client.get_me()
                    my_id = getattr(me, "id", None)
                    saved_chat_ids = {str(my_id), "me"}
                    if not is_outgoing or my_id is None or str(chat_id) not in saved_chat_ids:
                        await _edit_or_reply(event, 
                            "برای ارسال همگانی، متن را در پیام‌های ذخیره‌شده بنویس؛ "
                            "سپس روی همان متن ریپلای کن و دستور «ارسال همگانی» را بفرست."
                        )
                        return

                    get_reply = getattr(event, "get_reply_message", None)
                    reply_message = await get_reply() if callable(get_reply) else None
                    if reply_message is None:
                        reply_message = getattr(event, "reply_to_message", None)
                    message = ""
                    if reply_message is not None:
                        message = (
                            getattr(reply_message, "raw_text", None)
                            or getattr(reply_message, "message", None)
                            or getattr(reply_message, "text", None)
                            or ""
                        ).strip()

                    if not message:
                        await _edit_or_reply(event, 
                            "متن قابل‌ارسالی پیدا نشد. در پیام‌های ذخیره‌شده روی پیام متنی ریپلای کن."
                        )
                        return

                    recipients = []
                    seen_chat_ids = {str(my_id)}  # پیام‌های ذخیره‌شده هرگز گیرنده نیستند.
                    async for dialog in client.iter_dialogs():
                        entity = getattr(dialog, "entity", None)
                        dialog_id = getattr(dialog, "id", None) or getattr(entity, "id", None)
                        if dialog_id is None or entity is None:
                            continue
                        key = str(dialog_id)
                        if key in seen_chat_ids:
                            continue

                        entity_name = entity.__class__.__name__.lower()
                        is_bot = bool(getattr(entity, "bot", False))
                        is_user = (
                            entity_name == "user"
                            or getattr(entity, "is_user", False)
                        )
                        is_group = (
                            entity_name == "chat"
                            or bool(getattr(entity, "megagroup", False))
                            or bool(getattr(entity, "is_group", False))
                        )
                        # کانال‌های صرفاً پخشی و ربات‌ها جزو گروه/پیوی مقصد نیستند.
                        if is_bot or not (is_user or is_group):
                            continue
                        seen_chat_ids.add(key)
                        recipients.append(dialog_id)

                    if not recipients:
                        await _edit_or_reply(event, "هیچ پیوی یا گروه قابل‌ارسالی در فهرست گفتگوها پیدا نشد.")
                        return

                    status_message = await _edit_or_reply(event, 
                        f"ارسال همگانی در حال انجام است...\n"
                        f"تعداد مقصدها: {len(recipients)}\n"
                        "برای هر پیوی و گروه فقط یک پیام ارسال می‌شود."
                    )
                    sent = 0
                    failed = 0
                    for recipient_id in recipients:
                        try:
                            await client.send_message(recipient_id, message)
                            sent += 1
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            failed += 1
                            logging.warning(
                                "ارسال همگانی به گفتگو %s ناموفق بود.", recipient_id,
                                exc_info=True
                            )
                        await asyncio.sleep(1)

                    final_report = (
                        "گزارش ارسال همگانی\n"
                        f"موفق: {sent}\n"
                        f"ناموفق: {failed}\n"
                        f"کل مقصدها: {len(recipients)}"
                    )
                    status_edit = getattr(status_message, "edit", None)
                    if callable(status_edit):
                        try:
                            await status_edit(final_report)
                        except Exception:
                            logging.warning("ویرایش پیام وضعیت ارسال همگانی پشتیبانی نشد؛ گزارش جداگانه ارسال می‌شود.", exc_info=True)
                            await _edit_or_reply(event, final_report)
                    else:
                        await _edit_or_reply(event, final_report)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logging.exception("ارسال همگانی ناموفق بود.")
                    await _edit_or_reply(event, 
                        "ارسال همگانی به‌دلیل خطای دریافت گفتگوها یا API متوقف شد؛ "
                        "گزارش خطا در لاگ ثبت شد."
                    )
                return

            # بنر: تنظیم متن، فاصله و ارسال برای همه گروه‌های عضو‌شده.
            if command_text == "بنر" or command_text.startswith("بنر "):
                banner_command = command_text[len("بنر"):].strip()
                if banner_command == "تنظیم":
                    get_reply = getattr(event, "get_reply_message", None)
                    reply_message = await get_reply() if callable(get_reply) else None
                    if reply_message is None:
                        reply_message = getattr(event, "reply_to_message", None)
                    banner_text = ""
                    if reply_message is not None:
                        banner_text = (getattr(reply_message, "raw_text", None)
                                       or getattr(reply_message, "message", None) or "").strip()
                    if not banner_text:
                        await _edit_or_reply(event, "روی متن بنر ریپلای کن و دستور .بنر تنظیم را بفرست.")
                    else:
                        config["banner_text"] = banner_text
                        save_config()
                        await _edit_or_reply(event, "متن بنر ذخیره شد.")
                elif banner_command == "روشن":
                    if not str(config.get("banner_text", "")).strip():
                        await _edit_or_reply(event, "اول متن را با ریپلای و دستور .بنر تنظیم ذخیره کن.")
                    else:
                        config["banner_enabled"] = True
                        save_config()
                        if await start_banner_loop():
                            await _edit_or_reply(event, "بنر روشن شد و برای همه گروه‌هایی که حساب عضو آن‌هاست ارسال می‌شود.")
                        else:
                            config["banner_enabled"] = False
                            save_config()
                            await _edit_or_reply(event, "چرخه بنر شروع نشد؛ متن بنر را بررسی کن.")
                elif banner_command == "خاموش":
                    await stop_banner_loop()
                    await _edit_or_reply(event, "ارسال خودکار بنر خاموش شد.")
                elif banner_command.startswith("فاصله "):
                    raw = banner_command[len("فاصله "):].strip()
                    match = re.fullmatch(r"(\d+)\s*(ثانیه|ثانیه‌ای|دقیقه|دقیقه‌ای)?", raw)
                    if not match:
                        await _edit_or_reply(event, "فرمت: .بنر فاصله ۳۰ ثانیه یا .بنر فاصله ۵ دقیقه")
                    else:
                        amount = int(match.group(1))
                        unit = match.group(2) or "دقیقه"
                        seconds = amount * (60 if unit.startswith("دقیقه") else 1)
                        if not 10 <= seconds <= 30 * 24 * 60 * 60:
                            await _edit_or_reply(event, "فاصله باید حداقل ۱۰ ثانیه و حداکثر ۳۰ روز باشد.")
                        else:
                            config["banner_interval_seconds"] = seconds
                            save_config()
                            shown = f"{amount} {'دقیقه' if unit.startswith('دقیقه') else 'ثانیه'}"
                            await _edit_or_reply(event, f"فاصله ارسال بنر روی {shown} تنظیم شد.")
                else:
                    await _edit_or_reply(event, "فقط این دستورها فعال‌اند:\n.بنر تنظیم (با ریپلای)\n.بنر روشن\n.بنر فاصله ۳۰ ثانیه / .بنر فاصله ۵ دقیقه\n.بنر خاموش")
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
                    await _edit_or_reply(event, 
                        "برای تنظیم عشق، روی پیام شخص موردنظر ریپلای کن و بنویس: "
                        ".تنظیم عشق"
                    )
                    return

                sender = getattr(reply_message, "sender", None)
                uid = getattr(sender, "id", None)
                if uid is None:
                    uid = getattr(reply_message, "sender_id", None)

                if uid is None:
                    await _edit_or_reply(event, "شناسه فرستنده پیام ریپلای‌شده پیدا نشد.")
                    return

                my_id = None
                try:
                    me = await client.get_me()
                    my_id = getattr(me, "id", None)
                except Exception:
                    logging.exception("بررسی شناسه حساب ناموفق بود.")

                if my_id is not None and str(uid) == str(my_id):
                    await _edit_or_reply(event, "نمی‌توانی حساب خودت را هدف عشق انتخاب کنی.")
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

                await _edit_or_reply(event, welcome_text)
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
                    await _edit_or_reply(event, "فهرست عشق خالی است. روی پیام فرد ریپلای کن و .تنظیم عشق را بزن.")
                else:
                    lines = ["💗 فهرست افراد انتخاب‌شده:"]
                    lines.extend(f"{i}. {uid}" for i, uid in enumerate(targets, 1))
                    await _edit_or_reply(event, "\n".join(lines))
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
                    await _edit_or_reply(event, "برای حذف، روی پیام فرد موردنظر ریپلای کن و .عشق حذف را بزن.")
                else:
                    targets = config.get("love_target_ids", [])
                    if not isinstance(targets, list):
                        targets = []
                    old_id = str(config.get("love_target_id", "")).strip()
                    if old_id and old_id not in [str(x) for x in targets]:
                        targets.append(old_id)
                    targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))

                    if str(uid) not in targets:
                        await _edit_or_reply(event, "این فرد در فهرست عشق نیست.")
                    else:
                        targets.remove(str(uid))
                        config["love_target_ids"] = targets
                        config["love_target_id"] = targets[0] if targets else ""
                        if not targets:
                            config["love_enabled"] = False
                        save_config()
                        await _edit_or_reply(event, f"فرد حذف شد. افراد باقی‌مانده: {len(targets)}")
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
                    await _edit_or_reply(event, "اول روی پیام فرد موردنظر ریپلای کن و .تنظیم عشق را بزن.")
                elif not LOVE_MESSAGES_FILE.exists():
                    await _edit_or_reply(event, "فایل love_messages.json پیدا نشد.")
                else:
                    messages = load_love_messages()
                    if not messages:
                        await _edit_or_reply(event, "فایل پیام‌ها خالی یا ناخواناست.")
                    else:
                        config["love_enabled"] = True
                        save_config()
                        await _edit_or_reply(event, 
                            f"پاسخ عاشقانه برای {len(targets)} نفر روشن شد. "
                            f"تعداد پیام‌های در دسترس: {len(messages)}\n"
                            "با پیام جدید هر فرد انتخاب‌شده، یک پاسخ تصادفی ارسال می‌شود."
                        )
                return

            elif command_text == "عشق خاموش":
                config["love_enabled"] = False
                save_config()
                await _edit_or_reply(event, "پاسخ عاشقانه خاموش شد.")
                return

            elif command_text == "عشق وضعیت":
                targets = config.get("love_target_ids", [])
                if not isinstance(targets, list):
                    targets = []
                old_id = str(config.get("love_target_id", "")).strip()
                if old_id and old_id not in [str(x) for x in targets]:
                    targets.append(old_id)
                targets = list(dict.fromkeys(str(x) for x in targets if str(x).strip()))
                await _edit_or_reply(event, 
                    "وضعیت قابلیت عشق\n"
                    f"فعال: {'بله' if config.get('love_enabled') else 'خیر'}\n"
                    f"تعداد افراد انتخاب‌شده: {len(targets)}\n"
                    f"شناسه‌ها: {', '.join(targets) if targets else 'انتخاب نشده'}\n"
                    f"تعداد پیام‌ها: {len(load_love_messages())}"
                )
                return

            elif command_text == "عشق متن":
                messages = load_love_messages()
                if not messages:
                    await _edit_or_reply(event, "پیامی برای نمایش پیدا نشد.")
                else:
                    samples = random.sample(messages, min(3, len(messages)))
                    await _edit_or_reply(event, "نمونه پیام‌های عاشقانه:\n\n" + "\n\n".join(samples))
                return

            elif command_text == "عشق پاکسازی":
                config["love_enabled"] = False
                config["love_target_id"] = ""
                config["love_target_ids"] = []
                save_config()
                love_last_reply.clear()
                await _edit_or_reply(event, "فهرست افراد انتخاب‌شده پاک شد و قابلیت عشق خاموش شد.")
                return

            enemy_data = enemy_feature.data

            if command_text in ("تنظیم دشمن", "حذف دشمن"):
                reply_message, uid = await _reply_sender_id(event)

                if reply_message is None:
                    await _edit_or_reply(event, 
                        "برای این دستور باید روی پیام کاربر ریپلای کنی."
                    )
                    return

                if uid is None:
                    await _edit_or_reply(event, 
                        "شناسه فرستنده از پیام ریپلای‌شده قابل تشخیص نیست."
                    )
                    return

                uid = str(uid).strip()

                if command_text == "تنظیم دشمن":
                    if enemy_feature.add_enemy(uid):
                        ENEMY_IDS = ENEMY_IDS | {uid}
                        await _edit_or_reply(event, "یه خار کونی مادر جنده به لیست گایش‌ها پیوست 👺✨")
                    else:
                        await _edit_or_reply(event, "این کاربر قبلاً ثبت شده است.")
                else:
                    if enemy_feature.remove_enemy(uid):
                        ENEMY_IDS = ENEMY_IDS - {uid}
                        await _edit_or_reply(event, f"کاربر {uid} از فهرست دشمن‌ها حذف شد.")
                    else:
                        await _edit_or_reply(event, "این کاربر در فهرست دشمن‌ها نیست.")
                return

            elif command_text == "لیست دشمن":
                enemies = enemy_data["enemies"]
                listing = "\n".join(f"• {uid}" for uid in enemies)
                await _edit_or_reply(event, "لیست گایش‌ها:\n" + (listing or "لیست خالی است."))
                return

            elif command_text == "افزودن فحش":
                reply_message, _ = await _reply_sender_id(event)
                phrase = (getattr(reply_message, "raw_text", None) or "").strip() if reply_message else ""
                if not phrase:
                    await _edit_or_reply(event, "برای افزودن فحش، روی یک پیام متنی ریپلای کن و دستور «افزودن فحش» را بفرست.")
                elif enemy_feature.add_phrase(phrase):
                    await _edit_or_reply(event, "✅ متن با موفقیت به لیست فحش‌ها اضافه شد.")
                else:
                    await _edit_or_reply(event, "این متن قبلاً توی لیست فحش‌ها هست.")
                return

            elif command_text.startswith("حذف فحش "):
                phrase = command_text[len("حذف فحش "):].strip()
                if enemy_feature.remove_phrase(phrase):
                    await _edit_or_reply(event, "متن از لیست فحش‌ها حذف شد.")
                else:
                    await _edit_or_reply(event, "این متن در فهرست وجود ندارد.")
                return

            elif command_text == "لیست فحش":
                phrases = enemy_data["phrases"]
                if not phrases:
                    await _edit_or_reply(event, "هنوز متنی اضافه نشده است.")
                    return

                listing = "\n".join(
                    f"{i}. {phrase}" for i, phrase in enumerate(phrases, 1)
                )

                # پیام‌ها را کوتاه می‌کنیم تا خطای INVALID_INPUT ندهد.
                limit = 2500
                chunks = [
                    listing[i:i + limit]
                    for i in range(0, len(listing), limit)
                ]

                for page, chunk in enumerate(chunks, 1):
                    await _edit_or_reply(event, 
                        f"فهرست فحش | بخش {page}/{len(chunks)}\n{chunk}"
                    )
                return

            elif command_text == "پاکسازی فحش":
                enemy_feature.clear_phrases()
                await _edit_or_reply(event, "تمام متن‌های پاسخ پاک شدند.")
                return

            elif command_text == "فحش روشن":
                enemy_feature.set_enabled(True)
                await _edit_or_reply(event, "ارسال دستی فحش فعال شد؛ برای ارسال باید روی پیام فرد ریپلای کنی و «فحش ارسال» را بزنی.")
                return

            elif command_text == "فحش خاموش":
                enemy_feature.set_enabled(False)
                await _edit_or_reply(event, "ارسال دستی فحش غیرفعال شد.")
                return

            elif command_text == "فحش ارسال":
                if not enemy_feature.data.get("enabled", False):
                    await _edit_or_reply(event, "ابتدا ارسال دستی را با «فحش روشن» فعال کن.")
                    return
                target_message = await event.get_reply_message()
                if target_message is None:
                    await _edit_or_reply(event, "برای ارسال، روی پیام فرد موردنظر ریپلای کن و «فحش ارسال» را بفرست.")
                    return
                phrase = enemy_feature.random_phrase()
                if not phrase:
                    await _edit_or_reply(event, "فهرست فحش خالی است؛ ابتدا با «افزودن فحش» متن اضافه کن.")
                    return
                target_message_id = getattr(target_message, "id", None)
                if target_message_id is None:
                    await _edit_or_reply(event, "شناسه پیام هدف دریافت نشد؛ ارسال انجام نشد.")
                    return
                try:
                    await client.send_message(chat_id, phrase, reply_to=target_message_id)
                    await _edit_or_reply(event, "پیام انتخاب‌شده برای همان فرد ارسال شد.")
                except Exception:
                    logging.exception("Manual profanity send failed")
                    await _edit_or_reply(event, "ارسال انجام نشد؛ جزئیات خطا در گزارش برنامه ثبت شد.")
                return

            elif command_text == "وضعیت دشمن":
                await _edit_or_reply(event, 
                    "وضعیت دشمن‌ها\n"
                    f"ارسال دستی: {'روشن' if enemy_data['enabled'] else 'خاموش'}\n"
                    f"تعداد دشمن‌ها: {len(enemy_data['enemies'])}\n"
                    f"تعداد متن‌ها: {len(enemy_data['phrases'])}"
                )
                return

            if command_text.startswith("ویرایش "):
                new_text = command_text[len("ویرایش "):].strip()
                reply_msg, _ = await _reply_sender_id(event)
                if reply_msg is None or not new_text:
                    await _edit_or_reply(event, "روی پیام خودت ریپلای کن و بنویس: ویرایش متن جدید")
                    return
                try:
                    edit_method = getattr(reply_msg, "edit", None)
                    if not callable(edit_method):
                        raise RuntimeError("نسخه فعلی API ویرایش پیام را در این پیام ارائه نمی‌کند.")
                    await edit_method(new_text)
                    await _edit_or_reply(event, "پیام ویرایش شد.")
                except Exception as exc:
                    await _edit_or_reply(event, f"ویرایش پیام ناموفق بود: {exc}")
                return

            if command_text.startswith("پاکسازی "):
                mode = command_text[len("پاکسازی "):].strip()
                if mode not in ("همه",) and not mode:
                    await _edit_or_reply(event, "فرمت: پاکسازی همه یا پاکسازی کلمه‌موردنظر")
                    return
                try:
                    messages = await client.get_messages(chat_id, limit=100)
                    own_ids = []
                    for item in messages or []:
                        own = bool(getattr(item, "out", False))
                        body = getattr(item, "raw_text", None) or getattr(item, "message", None) or ""
                        if own and (mode == "همه" or mode.casefold() in body.casefold()):
                            mid = getattr(item, "id", None)
                            if mid is not None:
                                own_ids.append(mid)
                    if own_ids:
                        await client.delete_messages(chat_id, own_ids)
                    await _edit_or_reply(event, f"تعداد {len(own_ids)} پیام خودت حذف شد.")
                except Exception as exc:
                    await _edit_or_reply(event, f"پاکسازی ناموفق بود: {exc}")
                return



            if command_text.startswith("قالب "):
                parts = command_text[len("قالب "):].strip().lower().split()
                modes = _active_format_modes()
                if parts in (["خاموش"], ["off"]):
                    modes = []
                    await _edit_or_reply(event, "همه قالب‌های پیام خاموش شدند.")
                elif len(parts) == 2 and parts[0] in ("روشن", "خاموش") and parts[1] in ("bold", "mono", "quote"):
                    selected = parts[1]
                    if parts[0] == "روشن" and selected not in modes:
                        modes.append(selected)
                    elif parts[0] == "خاموش":
                        modes = [m for m in modes if m != selected]
                    await _edit_or_reply(event, f"قالب‌های فعال: {', '.join(modes) if modes else 'هیچ‌کدام'}")
                else:
                    await _edit_or_reply(event, "فرمت: قالب روشن bold|mono|quote یا قالب خاموش bold|mono|quote یا قالب خاموش")
                    return
                config["format_modes"] = modes
                config["format_mode"] = "off" if not modes else ",".join(modes)
                save_config()
                return

            # SAVE_MESSAGE_HANDLER — restored original GIF implementation unchanged.
            if command_text.strip() == "سیو گیف":
                reply_msg = await event.get_reply_message()
                if not reply_msg:
                    await _edit_or_reply(event, "برای ذخیره گیف، روی همان گیف ریپلای کن.")
                    return
                try:
                    if not getattr(reply_msg, "gif", None):
                        await _edit_or_reply(event, "پیام انتخاب‌شده گیف نیست.")
                        return
                    me = await client.get_me()
                    await client.send_file(me.id, reply_msg.media)
                    await _edit_or_reply(event, "گیف با موفقیت به پیام‌های ذخیره‌شده منتقل شد. ✅")
                except Exception:
                    logging.exception("Save GIF failed")
                    await _edit_or_reply(event, "ذخیره گیف ناموفق بود؛ خطا در گزارش برنامه ثبت شد.")
                return

            # Shared media-save commands: keep the original GIF handler above untouched.
            save_media_commands = {
                "ذخیره ویدیو مسیج": "ویدیو مسیج",
                "سیو ویدیو مسیج": "ویدیو مسیج",
                "ذخیره گیف": "گیف",
                "سیو گیف": "گیف",
                "ذخیره ویدیو": "ویدیو",
                "سیو ویدیو": "ویدیو",
                "ذخیره فیلم": "فیلم",
                "سیو فیلم": "فیلم",
                "ذخیره عکس": "عکس",
                "سیو عکس": "عکس",
                "ذخیره فایل": "فایل",
                "سیو فایل": "فایل",
                "ذخیره آهنگ": "آهنگ",
                "سیو آهنگ": "آهنگ",
            }
            if command_text.strip() in ("ذخیره متن", "سیو متن"):
                reply_msg = await event.get_reply_message()
                if reply_msg is None:
                    await _edit_or_reply(event, "برای ذخیره متن، روی پیام متنی ریپلای کن.")
                    return
                body = (getattr(reply_msg, "raw_text", None) or getattr(reply_msg, "message", None) or "").strip()
                if not body:
                    await _edit_or_reply(event, "پیام انتخاب‌شده متن ندارد.")
                    return
                try:
                    me = await client.get_me()
                    await client.send_message(me.id, body)
                    await _edit_or_reply(event, "متن با موفقیت به پیام‌های ذخیره‌شده منتقل شد. ✅")
                except Exception:
                    logging.exception("Save text failed")
                    await _edit_or_reply(event, "ذخیره متن ناموفق بود؛ خطا در گزارش برنامه ثبت شد.")
                return

            save_media_kind = save_media_commands.get(command_text.strip())
            if save_media_kind:
                reply_msg = await event.get_reply_message()
                if not reply_msg:
                    await _edit_or_reply(event, f"برای ذخیره {save_media_kind}، روی همان پیام ریپلای کن.")
                    return
                try:
                    if not getattr(reply_msg, "media", None):
                        await _edit_or_reply(event, "پیام انتخاب‌شده رسانه یا فایل قابل ذخیره ندارد.")
                        return
                    me = await client.get_me()
                    # Reuse the original GIF save/send pattern; keep video notes round.
                    if save_media_kind == "ویدیو مسیج":
                        await client.send_file(me.id, reply_msg.media, video_note=True)
                    else:
                        await client.send_file(me.id, reply_msg.media)
                    await _edit_or_reply(event, f"{save_media_kind.capitalize()} با موفقیت به پیام‌های ذخیره‌شده منتقل شد. ✅")
                except Exception:
                    logging.exception("Save media failed: %s", save_media_kind)
                    await _edit_or_reply(event, f"ذخیره {save_media_kind} ناموفق بود؛ جزئیات در گزارش برنامه ثبت شد.")
                return

            if command_text.strip() == "سیو":
                reply_msg = await event.get_reply_message()
                if not reply_msg:
                    await _edit_or_reply(event, "برای ذخیره، روی پیام موردنظر ریپلای کن.")
                    return
                try:
                    me = await client.get_me()
                    await client.forward_messages(me.id, reply_msg)
                    await _edit_or_reply(event, "پیام کامل، شامل متن، کپشن و رسانه، در پیام‌های ذخیره‌شده ارسال شد.")
                except Exception:
                    logging.exception("Save message failed")
                    await _edit_or_reply(event, "ذخیره پیام ناموفق بود؛ خطا در گزارش برنامه ثبت شد.")
                return

            # UNIFIED_SPAM_HANDLER
            if command_text.startswith("توقف اسپم"):
                task = spam_tasks.get(chat_id)
                if task and not task.done():
                    task.cancel()
                    await _edit_or_reply(event, "ارسال متوقف شد.")
                else:
                    await _edit_or_reply(event, "ارسال فعالی وجود ندارد.")
                return

            if command_text.startswith("اسپم"):
                spam_parts = command_text.split(maxsplit=2)

                if len(spam_parts) < 2 or not spam_parts[1].isdigit():
                    await _edit_or_reply(event, "فرمت: روی پیام ریپلای کن و بنویس .اسپم 10")
                    return

                count = int(spam_parts[1])
                if not 1 <= count <= 1100000:
                    await _edit_or_reply(event, "تعداد باید بین ۱ تا ۱۰ باشد.")
                    return

                if chat_id in spam_tasks and not spam_tasks[chat_id].done():
                    await _edit_or_reply(event, "یک ارسال در حال اجراست.")
                    return

                reply_msg = await event.get_reply_message()

                # قابلیت افزوده‌شده: اگر هم ریپلای وجود داشته باشد و هم متن بعد از
                # تعداد آمده باشد، همان متن به پیام هدف ریپلای می‌شود.
                # تعداد، فاصله ۰٫۰۵ ثانیه و سازوکار توقف فعلی دست‌نخورده می‌مانند.
                if reply_msg and len(spam_parts) == 3:
                    spam_text = spam_parts[2]
                    reply_message_id = getattr(reply_msg, "id", None)
                    if reply_message_id is None:
                        await _edit_or_reply(event, "شناسه پیام موردنظر برای ریپلای دریافت نشد.")
                        return

                    async def run_reply_text_spam():
                        try:
                            for _ in range(count):
                                await client.send_message(
                                    chat_id, spam_text, reply_to=reply_message_id
                                )
                                await asyncio.sleep(0.05)
                        except asyncio.CancelledError:
                            raise
                        except Exception:
                            logging.exception("Reply text spam failed")
                        finally:
                            spam_tasks.pop(chat_id, None)

                    spam_tasks[chat_id] = _spawn_task(run_reply_text_spam())
                    await _edit_or_reply(event, f"ارسال {count} پاسخ «{spam_text}» به پیام انتخاب‌شده شروع شد.")
                    return

                # اگر فقط ریپلای شده باشد، رفتار قبلیِ تکرار همان پیام حفظ می‌شود.
                if reply_msg:
                    media_path = None
                    try:
                        if getattr(reply_msg, "media", None):
                            media_path = await reply_msg.download_media()
                            if not media_path:
                                await _edit_or_reply(event, "دانلود فایل پیام ناموفق بود.")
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

                        spam_tasks[chat_id] = _spawn_task(run_reply_spam())
                        await _edit_or_reply(event, f"ارسال مجدد پیام {count} بار شروع شد.")
                        return

                    except Exception:
                        logging.exception("Reply spam setup failed")
                        await _edit_or_reply(event, "آماده‌سازی پیام برای ارسال ناموفق بود.")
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

                    spam_tasks[chat_id] = _spawn_task(run_text_spam())
                    await _edit_or_reply(event, f"ارسال {count} پیام شروع شد.")
                    return

                await _edit_or_reply(event, "ابتدا روی یک پیام ریپلای کن و سپس .اسپم 10 بفرست.")
                return

            parts = text.split(maxsplit=1)
            command_token = parts[0]
            if command_token.startswith(prefix):
                command_token = command_token[len(prefix):]
            command = command_token.lower()
            argument = parts[1].strip() if len(parts) > 1 else ""

            aliases = {
                "پنل": "panel",
                "پینگ": "ping",
                "ساعت": "time",
                "وضعیت": "status",
                "آپتایم": "uptime",
                "زمان‌فعال": "uptime",
                "آیدی": "ids",
                "مدیا": "media_info",
                "تنظیم": "setting",
                "پیشوند": "prefix",
                "مسدود": "block",
                "رفع": "unblock",
                "مسدودها": "blocked",
                "ساعت‌اسم": "clockname",
                "ساعت-اسم": "clockname",
                "اسم": "name",
                "بیو": "bio",
                "سین": "seen",
                "اکشن": "action",
                "تبدیل": "convert",

            }
            command = aliases.get(command, command)
            format_aliases = {
                "بولد روشن": "قالب روشن bold", "بولد خاموش": "قالب خاموش bold",
                "تک‌فاصله روشن": "قالب روشن mono", "تک‌فاصله خاموش": "قالب خاموش mono",
                "نقل‌قول روشن": "قالب روشن quote", "نقل‌قول خاموش": "قالب خاموش quote",
            }
            if text_command := (text[len(prefix):].strip() if text.startswith(prefix) else text.strip()):
                normalized_format = format_aliases.get(text_command)
                if normalized_format:
                    command_text = normalized_format
                    command = "format_alias"
                    argument = normalized_format

            # Normalize whitespace, half-spaces and Persian digits so both panel pages
            # work with bare commands and the configured prefix.
            panel_command = " ".join(
                (text[len(prefix):] if text.startswith(prefix) else text)
                .replace("\u200c", " ").replace("\u200d", " ").replace("\u00a0", " ").split()
            ).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
            if panel_command in ("پنل", "پنل 1"):
                await _edit_or_reply(event, PANEL_HOME + "\n\nبرای صفحه بعد بنویس: پنل ۲")
                return
            if panel_command in ("پنل2", "پنل 2"):
                await _edit_or_reply(event, PANEL_PAGE2 + "\n\nبرای بازگشت بنویس: پنل ۱")
                return
            if command == "format_alias":
                parts_fmt = argument.split()
                modes_fmt = _active_format_modes()
                if len(parts_fmt) == 3 and parts_fmt[1] in ("روشن", "خاموش") and parts_fmt[2] in ("bold", "mono", "quote"):
                    selected_fmt = parts_fmt[2]
                    if parts_fmt[1] == "روشن" and selected_fmt not in modes_fmt:
                        modes_fmt.append(selected_fmt)
                    elif parts_fmt[1] == "خاموش":
                        modes_fmt = [m for m in modes_fmt if m != selected_fmt]
                    config["format_modes"] = modes_fmt
                    config["format_mode"] = "off" if not modes_fmt else ",".join(modes_fmt)
                    save_config()
                    await _edit_or_reply(event, f"قالب‌های فعال: {', '.join(modes_fmt) if modes_fmt else 'هیچ‌کدام'}")
                return

            elif command == "ping":
                await _edit_or_reply(event, "𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅 | فعال است ✅")
            elif command == "time" and normalized_command == "ساعت":
                now = iran_now()
                clock = now.strftime("%H:%M").translate(str.maketrans("0123456789", "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"))
                await _edit_or_reply(event, "\n".join(["▰ نکسورا ▰ | 𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅", f"ساعت: {clock}", f"تاریخ: {now.strftime('%Y-%m-%d')}"]))
            elif command == "time":
                return
            elif command == "حالت":
                if argument == "آفلاین روشن":
                    config["offline_mode"] = True
                    answered_chats.clear()
                    save_config()
                    await _edit_or_reply(event, "حالت آفلاین روشن شد.")
                elif argument == "آفلاین خاموش":
                    config["offline_mode"] = False
                    save_config()
                    await _edit_or_reply(event, "حالت آفلاین خاموش شد.")
                else:
                    await _edit_or_reply(event, "فرمت: حالت آفلاین روشن یا حالت آفلاین خاموش")
                return
            elif command == "setting":
                if not argument.startswith("متن حالت آفلاین "):
                    await _edit_or_reply(event, "فرمت: تنظیم متن حالت آفلاین متن دلخواه")
                    return
                value = argument[len("متن حالت آفلاین "):].strip()
                if not value:
                    await _edit_or_reply(event, "متن حالت آفلاین خالی است.")
                else:
                    config["offline_text"] = value
                    save_config()
                    await _edit_or_reply(event, "متن حالت آفلاین ذخیره شد.")
                return
            elif command == "prefix":
                new_prefix = argument.strip()
                if not new_prefix or len(new_prefix) > 3 or any(ch.isspace() for ch in new_prefix):
                    await _edit_or_reply(event, "پیشوند باید ۱ تا ۳ نویسه و بدون فاصله باشد؛ نمونه: .پیشوند !")
                else:
                    config["prefix"] = new_prefix
                    save_config()
                    await _edit_or_reply(event, f"پیشوند جدید ذخیره شد: {new_prefix}")
            elif command == "clockname":
                if argument.lower() in ("on", "روشن"):
                    try:
                        me = await client.get_me()
                        if me is None:
                            await _edit_or_reply(event, "اطلاعات حساب دریافت نشد؛ ساعت روشن نشد.")
                            return
                        current_first = getattr(me, "first_name", None) or ""
                        current_last = getattr(me, "last_name", None) or ""
                        if not config.get("profile_clock_enabled", False):
                            config["profile_clock_original_first_name"] = current_first
                            config["profile_clock_original_last_name"] = remove_clock_prefix(current_last)
                            config["profile_clock_last_written_last_name"] = ""
                        config["profile_clock_enabled"] = True
                        config["profile_clock_emoji_enabled"] = False
                        config["profile_clock_random_emoji"] = False
                        save_config()
                        await start_profile_clock()
                        await _edit_or_reply(event, "✅ ساعت اسم با موفقیت فعال شد!\n\n⏰ زمان نمایش‌داده‌شده بر اساس ساعت ایران است و هر دقیقه به‌روزرسانی می‌شود.\n\n⚡ NEXORA SELF")
                    except Exception:
                        logging.exception("روشن‌کردن ساعت پروفایل ناموفق بود.")
                        await _edit_or_reply(event, "روشن‌کردن ساعت ناموفق بود؛ گزارش خطا ثبت شد.")
                elif argument.lower() in ("off", "خاموش"):
                    await stop_profile_clock(restore=True)
                    await _edit_or_reply(event, "ساعت اسم خاموش شد و نام اصلی بازگردانده شد.")
                else:
                    await _edit_or_reply(event, "استفاده: .ساعت‌اسم روشن یا .ساعت‌اسم خاموش")
            elif command == "status":
                await _edit_or_reply(event, 
                    "𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅\n"
                    f"حالت آفلاین: {'روشن' if config.get('offline_mode', True) else 'خاموش'}\n"
                    f"پیشوند: {config['prefix']}"
                )
            elif command == "uptime":
                elapsed = max(0, int((datetime.now(timezone.utc) - PROCESS_STARTED_AT).total_seconds()))
                days, remainder = divmod(elapsed, 86400)
                hours, remainder = divmod(remainder, 3600)
                minutes, seconds = divmod(remainder, 60)
                parts_uptime = []
                if days:
                    parts_uptime.append(f"{days} روز")
                if hours or days:
                    parts_uptime.append(f"{hours} ساعت")
                if minutes or hours or days:
                    parts_uptime.append(f"{minutes} دقیقه")
                parts_uptime.append(f"{seconds} ثانیه")
                await _edit_or_reply(event, "⏱ مدت روشن‌بودن نکسورا سلف: " + " و ".join(parts_uptime))

            elif command == "ids":
                message_obj = getattr(event, "message", None)
                current_message_id = getattr(event, "id", None) or getattr(message_obj, "id", None)
                chat_id_value = getattr(event, "chat_id", None)
                sender_id_value = getattr(event, "sender_id", None)
                get_reply = getattr(event, "get_reply_message", None)
                replied = await _maybe_await(get_reply()) if callable(get_reply) else None
                lines_ids = [
                    "🆔 شناسه‌ها",
                    f"چت: {chat_id_value if chat_id_value is not None else 'نامشخص'}",
                    f"فرستنده: {sender_id_value if sender_id_value is not None else 'نامشخص'}",
                    f"پیام فعلی: {current_message_id if current_message_id is not None else 'نامشخص'}",
                ]
                if replied is not None:
                    lines_ids.extend([
                        f"پیام ریپلای‌شده: {getattr(replied, 'id', 'نامشخص')}",
                        f"فرستنده پیام هدف: {getattr(replied, 'sender_id', 'نامشخص')}",
                    ])
                await _edit_or_reply(event, "\n".join(lines_ids))

            elif command == "media_info":
                get_reply = getattr(event, "get_reply_message", None)
                replied = await _maybe_await(get_reply()) if callable(get_reply) else None
                if replied is None:
                    await _edit_or_reply(event, "برای دیدن مشخصات، روی پیام عکس/ویدیو/فایل ریپلای کن و .مدیا بزن.")
                    return
                media_obj = getattr(replied, "media", None)
                document_obj = getattr(replied, "document", None) or getattr(media_obj, "document", None)
                file_obj = getattr(replied, "file", None)
                attrs = getattr(document_obj, "attributes", None) or []
                size_value = getattr(document_obj, "size", None) or getattr(file_obj, "size", None)
                mime_value = getattr(document_obj, "mime_type", None) or getattr(file_obj, "mime_type", None)
                name_value = getattr(file_obj, "name", None)
                duration_value = None
                for attr in attrs:
                    attr_name = attr.__class__.__name__.lower()
                    if "filename" in attr_name:
                        name_value = getattr(attr, "file_name", None) or name_value
                    if "video" in attr_name or "audio" in attr_name:
                        duration_value = getattr(attr, "duration", None) or duration_value
                video_obj = getattr(replied, "video", None)
                audio_obj = getattr(replied, "audio", None)
                duration_value = duration_value or getattr(video_obj, "duration", None) or getattr(audio_obj, "duration", None)
                media_type_value = getattr(replied, "media_type", None)
                if not media_type_value:
                    if video_obj is not None:
                        media_type_value = "ویدیو"
                    elif audio_obj is not None:
                        media_type_value = "صوت"
                    elif getattr(replied, "photo", None) is not None:
                        media_type_value = "عکس"
                    elif document_obj is not None:
                        media_type_value = "فایل"
                    else:
                        media_type_value = "رسانه نامشخص"
                lines_media = [
                    "📁 مشخصات رسانه",
                    f"نوع: {media_type_value}",
                    f"شناسه پیام: {getattr(replied, 'id', 'نامشخص')}",
                ]
                if name_value:
                    lines_media.append(f"نام فایل: {name_value}")
                if mime_value:
                    lines_media.append(f"MIME: {mime_value}")
                if isinstance(size_value, (int, float)) and size_value >= 0:
                    size_mb = size_value / (1024 * 1024)
                    lines_media.append(f"حجم: {size_value:,} بایت ({size_mb:.2f} مگابایت)")
                else:
                    lines_media.append("حجم: در اطلاعات پیام موجود نیست")
                if isinstance(duration_value, (int, float)) and duration_value >= 0:
                    lines_media.append(f"مدت: {int(duration_value)} ثانیه")
                date_value = getattr(replied, "date", None)
                if date_value is not None:
                    lines_media.append(f"تاریخ پیام: {date_value}")
                await _edit_or_reply(event, "\n".join(lines_media))
            elif command == "blocked":
                users = config.get("blocked_users", [])
                if users:
                    listing = "\n".join(f"• {uid}" for uid in users)
                    await _edit_or_reply(event, "فهرست مسدودشده‌ها:\n" + listing)
                else:
                    await _edit_or_reply(event, "فهرست مسدودشده‌ها خالی است.")

            elif command in ("block", "unblock"):
                if not argument:
                    await _edit_or_reply(event, 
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
                            await _edit_or_reply(event, f"کاربر {user_id} مسدود شد.")
                        else:
                            await client.unblock_user(entity)
                            if user_id in blocked:
                                blocked.remove(user_id)
                                save_config()
                            await _edit_or_reply(event, f"مسدودی کاربر {user_id} رفع شد.")
                    except Exception as e:
                        logging.warning("عملیات کاربر ناموفق بود: %s", e)
                        await _edit_or_reply(event, 
                            "عملیات انجام نشد؛ شناسه یا نام کاربری را بررسی کن."
                        )


            elif command == "name":
                if not argument:
                    await _edit_or_reply(event, "استفاده: .اسم نام جدید")
                    return
                me = await client.get_me()
                await client.update_profile(
                    first_name=argument[:64],
                    last_name=getattr(me, "last_name", None) or ""
                )
                await _edit_or_reply(event, "نام حساب تغییر کرد.")
                return

            elif command == "bio":
                bio_arg = argument.strip()
                if not bio_arg:
                    await _edit_or_reply(event, "استفاده: .بیو متن جدید")
                    return

                try:
                    await client.update_profile(about=bio_arg[:250])
                    await _edit_or_reply(event, "بیو به‌روزرسانی شد.")
                except Exception:
                    logging.exception("تغییر بیو ناموفق بود.")
                    await _edit_or_reply(event, "تغییر بیو ناموفق بود.")
                return
            elif command == "seen":
                if argument.strip() in ("خودکار روشن", "روشن"):
                    config["auto_seen_enabled"] = True
                    save_config()
                    await _edit_or_reply(event, "سین خودکار روشن شد.")
                elif argument.strip() in ("خودکار خاموش", "خاموش"):
                    config["auto_seen_enabled"] = False
                    save_config()
                    await _edit_or_reply(event, "سین خودکار خاموش شد.")
                else:
                    try:
                        await client.read_chat_history(chat_id)
                        await _edit_or_reply(event, "درخواست سین چت انجام شد.")
                    except Exception as exc:
                        await _edit_or_reply(event, f"سین انجام نشد: {exc}")
                return

            elif command == "حالت":
                if argument == "آفلاین روشن":
                    config["offline_mode"] = True
                    save_config()
                    answered_chats.clear()
                    await _edit_or_reply(event, "حالت آفلاین روشن شد.")
                elif argument == "آفلاین خاموش":
                    config["offline_mode"] = False
                    save_config()
                    await _edit_or_reply(event, "حالت آفلاین خاموش شد.")
                else:
                    await _edit_or_reply(event, "فرمت: حالت آفلاین روشن یا حالت آفلاین خاموش")
                return

            elif command == "متن" and argument.startswith("حالت آفلاین "):
                value = argument[len("حالت آفلاین "):].strip()
                if not value:
                    await _edit_or_reply(event, "متن حالت آفلاین را وارد کن.")
                else:
                    config["offline_text"] = value
                    save_config()
                    await _edit_or_reply(event, "متن حالت آفلاین ذخیره شد.")
                return

            elif command == "convert":
                normalized_argument = " ".join(
                    argument.replace("\\u200c", " ").replace("ي", "ی").replace("ك", "ک").split()
                )
                if normalized_argument not in ("ویدیو به ویدیو مسیج", "ویدیو مسیج"):
                    await _edit_or_reply(event, "روی یک ویدیو ریپلای کن و بنویس: .تبدیل ویدیو به ویدیو مسیج")
                    return

                temp_dir = None
                try:
                    # Acknowledge immediately so download/FFmpeg delays never look like a dead command.
                    await _edit_or_reply(event, "⏳ ویدیو دریافت شد؛ در حال آماده‌سازی و تبدیل به ویدیو مسیج...")
                    get_reply = getattr(event, "get_reply_message", None)
                    reply_msg = await _maybe_await(get_reply()) if callable(get_reply) else None
                    if reply_msg is None:
                        raise RuntimeError("پیام ریپلای‌شده پیدا نشد؛ دستور را مستقیماً روی پیام ویدیو ریپلای کن.")

                    media = getattr(reply_msg, "media", None)
                    video_attr = getattr(reply_msg, "video", None)
                    document_attr = getattr(reply_msg, "document", None)
                    if media is None and video_attr is None and document_attr is None:
                        raise RuntimeError("پیام انتخاب‌شده فایل ویدیویی ندارد.")

                    ffmpeg_path = shutil.which("ffmpeg")
                    if not ffmpeg_path:
                        raise RuntimeError("ffmpeg روی سرور نصب نیست.")

                    me = await _maybe_await(client.get_me())
                    saved_messages_id = getattr(me, "id", None)
                    if saved_messages_id is None:
                        raise RuntimeError("شناسه پیام‌های ذخیره‌شده دریافت نشد.")

                    temp_dir = Path(tempfile.mkdtemp(prefix="nexora_round_", dir=str(BASE)))
                    requested_path = temp_dir / "source_video"
                    downloaded = None

                    # Pass the original Document object to iter_download.
                    # SPlusPy extracts Document.dc_id before converting it to
                    # InputDocumentFileLocation; passing that location directly
                    # would lose the media DC and trigger the incorrect DC-5 fallback.
                    document_obj = document_attr or getattr(media, "document", None) or video_attr
                    if document_obj is None or not hasattr(document_obj, "dc_id"):
                        raise RuntimeError("اطلاعات سند ویدیویی یا شناسه مرکز دانلود (dc_id) پیدا نشد.")

                    iter_download = getattr(client, "iter_download", None)
                    if not callable(iter_download):
                        raise RuntimeError("نسخه فعلی SPlusPy متد iter_download را ارائه نمی‌کند.")

                    # SPlusPy's built-in _get_dc() hardcodes im-server.splus.ir
                    # for DCs 1/2/4/5/6/8 and therefore ignores the server's
                    # media_only=True endpoints. Resolve the real media endpoint
                    # from GetConfigRequest for this download only.
                    original_get_dc = client._get_dc
                    original_borrow_exported_sender = client._borrow_exported_sender
                    preferred_file_dc = int(getattr(document_obj, "dc_id", 0) or 0)

                    async def _nexora_media_get_dc(dc_id, cdn=False):
                        if cdn:
                            return await original_get_dc(dc_id, cdn)
                        client_class = type(client)
                        server_config = getattr(client_class, "_config", None)
                        if server_config is None or not getattr(server_config, "dc_options", None):
                            server_config = await client(splus_functions.help.GetConfigRequest())
                            client_class._config = server_config
                        options = [
                            option for option in server_config.dc_options
                            if int(getattr(option, "id", -1)) == int(dc_id)
                            and not bool(getattr(option, "cdn", False))
                        ]
                        media_options = [
                            option for option in options
                            if bool(getattr(option, "media_only", False))
                        ]
                        media_options.sort(
                            key=lambda option: not bool(getattr(option, "tcpo_only", False))
                        )
                        if media_options:
                            selected = media_options[0]
                            logging.info(
                                "NEXORA media download: selected media-only DC %s at %s:%s (tcpo_only=%s)",
                                selected.id, selected.ip_address, selected.port,
                                bool(getattr(selected, "tcpo_only", False)),
                            )
                            return selected
                        if options:
                            # Keep a real server-provided option rather than
                            # inventing a DC endpoint when this DC has no media twin.
                            selected = options[0]
                            logging.warning(
                                "NEXORA media download: DC %s has no media_only option; using server option %s:%s",
                                dc_id, selected.ip_address, selected.port,
                            )
                            return selected
                        raise RuntimeError(
                            f"سرور سروش برای DC {dc_id} هیچ گزینه واقعی در تنظیمات ارائه نکرده است."
                        )

                    async def _nexora_borrow_media_sender(dc_id):
                        """Import authorization on a normal DC, then move that sender to media DC."""
                        target_dc = preferred_file_dc if int(dc_id) == 5 else int(dc_id)
                        if int(dc_id) == 5:
                            logging.warning(
                                "NEXORA: replacing SPlusPy DC-5 retry with document DC %s",
                                target_dc,
                            )

                        tcp_connection_class = None
                        import_errors = []
                        for module_name in (
                            "spluspy.network.connection.tcpobfuscated",
                            "spluspy.network.connection.tcp_obfuscated",
                        ):
                            try:
                                module = importlib.import_module(module_name)
                                tcp_connection_class = getattr(module, "ConnectionTcpObfuscated", None)
                                if tcp_connection_class is not None:
                                    break
                            except Exception as import_exc:
                                import_errors.append(f"{module_name}: {import_exc}")
                        if tcp_connection_class is None:
                            raise RuntimeError(
                                "کلاس اتصال TCP-Obfuscated در نصب فعلی SPlusPy پیدا نشد؛ "
                                + " | ".join(import_errors[-2:])
                            )

                        base_module = importlib.import_module("spluspy.client.telegrambaseclient")
                        sender_class = importlib.import_module("spluspy.network.mtprotosender").MTProtoSender
                        export_state_class = getattr(base_module, "_ExportState", None)
                        layer = getattr(base_module, "LAYER", None)
                        request_functions = getattr(base_module, "functions", None)
                        if export_state_class is None or layer is None or request_functions is None:
                            raise RuntimeError("اجزای لازم برای ساخت اتصال امن رسانه از SPlusPy قابل دریافت نیست.")

                        borrow_lock = getattr(client, "_borrow_sender_lock", None)
                        borrowed_cache = getattr(client, "_borrowed_senders", None)
                        if borrow_lock is None or borrowed_cache is None:
                            raise RuntimeError("مدیریت اتصال‌های کمکی SPlusPy در این نسخه قابل دسترسی نیست.")

                        async with borrow_lock:
                            state, sender = borrowed_cache.get(target_dc, (None, None))
                            if state is None:
                                client_class = type(client)
                                server_config = getattr(client_class, "_config", None)
                                if server_config is None or not getattr(server_config, "dc_options", None):
                                    server_config = await client(splus_functions.help.GetConfigRequest())
                                    client_class._config = server_config

                                dc_options = [
                                    option for option in server_config.dc_options
                                    if int(getattr(option, "id", -1)) == target_dc
                                    and not bool(getattr(option, "cdn", False))
                                ]
                                normal_options = [o for o in dc_options if not bool(getattr(o, "media_only", False))]
                                media_options = [o for o in dc_options if bool(getattr(o, "media_only", False))]
                                normal_options.sort(key=lambda o: not bool(getattr(o, "tcpo_only", False)))
                                media_options.sort(key=lambda o: not bool(getattr(o, "tcpo_only", False)))
                                if not normal_options:
                                    raise RuntimeError(f"سرور برای DC {target_dc} نشانی عادی جهت ورود مجوز ارائه نکرده است.")
                                if not media_options:
                                    raise RuntimeError(f"سرور برای DC {target_dc} نشانی مخصوص رسانه ارائه نکرده است.")

                                normal_option = normal_options[0]
                                media_option = media_options[0]
                                original_connection_class = getattr(client, "_connection", None)
                                if original_connection_class is None:
                                    raise RuntimeError("نوع اتصال اصلی SPlusPy قابل تشخیص نیست.")

                                sender = sender_class(None, loggers=client._log)
                                try:
                                    # Step 1: connect to the normal endpoint and import authorization there.
                                    normal_connection = tcp_connection_class(
                                        normal_option.ip_address, normal_option.port, normal_option.id,
                                        loggers=client._log,
                                        proxy=getattr(client, "_proxy", None),
                                        local_addr=getattr(client, "_local_addr", None),
                                    )
                                    await sender.connect(normal_connection)
                                    auth = await client(splus_functions.auth.ExportAuthorizationRequest(target_dc))
                                    client._init_request.query = request_functions.auth.ImportAuthorizationRequest(
                                        id=auth.id, bytes=auth.bytes
                                    )
                                    layer_request = request_functions.InvokeWithLayerRequest(layer, client._init_request)
                                    await sender.send(layer_request)

                                    # Step 2: disconnect only the borrowed sender. MTProtoSender
                                    # preserves auth_key across disconnect/reconnect.
                                    await sender.disconnect()
                                    media_connection = tcp_connection_class(
                                        media_option.ip_address, media_option.port, media_option.id,
                                        loggers=client._log,
                                        proxy=getattr(client, "_proxy", None),
                                        local_addr=getattr(client, "_local_addr", None),
                                    )
                                    await sender.connect(media_connection)
                                except Exception:
                                    try:
                                        await sender.disconnect()
                                    except Exception:
                                        pass
                                    raise

                                sender.dc_id = target_dc
                                state = export_state_class()
                                borrowed_cache[target_dc] = (state, sender)
                                logging.info(
                                    "NEXORA media sender authorized on normal DC %s then connected to media endpoint %s:%s",
                                    target_dc, media_option.ip_address, media_option.port,
                                )
                            elif state.need_connect():
                                # A cached sender retains its auth key after cleanup.
                                client_class = type(client)
                                server_config = getattr(client_class, "_config", None)
                                options = [
                                    o for o in getattr(server_config, "dc_options", [])
                                    if int(getattr(o, "id", -1)) == target_dc
                                    and bool(getattr(o, "media_only", False))
                                    and not bool(getattr(o, "cdn", False))
                                ]
                                options.sort(key=lambda o: not bool(getattr(o, "tcpo_only", False)))
                                if not options:
                                    raise RuntimeError(f"نشانی رسانه‌ای DC {target_dc} در تنظیمات سرور موجود نیست.")
                                option = options[0]
                                connection = tcp_connection_class(
                                    option.ip_address, option.port, option.id,
                                    loggers=client._log,
                                    proxy=getattr(client, "_proxy", None),
                                    local_addr=getattr(client, "_local_addr", None),
                                )
                                await sender.connect(connection)
                                logging.info("NEXORA media sender reconnected with its retained authorization: DC=%s", target_dc)

                            state.add_borrow()
                            return sender

                    # The client methods below are instance-level overrides.
                    # Serialize conversions so concurrent requests cannot see
                    # another conversion's temporary routing state.
                    downloaded_bytes = 0
                    request_chunk_size = 512 * 1024
                    max_download_attempts = 4
                    async with MEDIA_DOWNLOAD_LOCK:
                        downloads_module = None
                        direct_iter_class = None
                        original_direct_iter_init = None
                        # iter_download normally uses the primary WebSocket sender
                        # when the media DC equals the account session DC. Force
                        # an exported media sender in that edge case too, without
                        # changing the session's DC id or the primary sender.
                        if int(getattr(client.session, "dc_id", 0) or 0) == preferred_file_dc:
                            # Current SPlusPy releases define this iterator under
                            # spluspy.methods.downloads, not spluspy.client.downloads.
                            direct_iter_class = None
                            direct_iter_import_errors = []
                            for module_name in (
                                "spluspy.methods.downloads._direct_download_iter",
                                "spluspy.methods.downloads",
                                "spluspy.client.downloads",
                            ):
                                try:
                                    downloads_module = importlib.import_module(module_name)
                                    direct_iter_class = getattr(downloads_module, "_DirectDownloadIter", None)
                                    if direct_iter_class is not None:
                                        break
                                except Exception as import_exc:
                                    direct_iter_import_errors.append(f"{module_name}: {import_exc}")
                            if direct_iter_class is None:
                                raise RuntimeError(
                                    "کلاس دانلود مستقیم SPlusPy پیدا نشد؛ "
                                    + " | ".join(direct_iter_import_errors[-3:])
                                )
                            original_direct_iter_init = direct_iter_class._init

                            async def _nexora_force_media_sender_init(
                                iterator, file, dc_id, offset, stride, chunk_size,
                                request_size, file_size, msg_data, cdn_redirect=None,
                            ):
                                await original_direct_iter_init(
                                    iterator, file, dc_id, offset, stride, chunk_size,
                                    request_size, file_size, msg_data, cdn_redirect,
                                )
                                same_document = (
                                    getattr(file, "id", None) == getattr(document_obj, "id", None)
                                    and getattr(file, "access_hash", None) == getattr(document_obj, "access_hash", None)
                                )
                                if (
                                    iterator.client is client
                                    and same_document
                                    and int(dc_id or 0) == preferred_file_dc
                                    and not iterator._exported
                                ):
                                    iterator._sender = await client._borrow_exported_sender(preferred_file_dc)
                                    iterator._exported = True
                                    logging.info(
                                        "NEXORA: forced exported TCP media sender because file DC matches session DC %s",
                                        preferred_file_dc,
                                    )

                            direct_iter_class._init = _nexora_force_media_sender_init
                        client._get_dc = _nexora_media_get_dc
                        client._borrow_exported_sender = _nexora_borrow_media_sender
                        try:
                            for download_attempt in range(1, max_download_attempts + 1):
                                stream = None
                                try:
                                    file_mode = "wb" if downloaded_bytes == 0 else "ab"
                                    stream = iter_download(
                                        document_obj,
                                        offset=downloaded_bytes,
                                        request_size=request_chunk_size,
                                        file_size=getattr(document_obj, "size", None),
                                        dc_id=preferred_file_dc or None,
                                    )
                                    with requested_path.open(file_mode) as source_file:
                                        async for chunk in stream:
                                            if chunk:
                                                source_file.write(chunk)
                                                downloaded_bytes += len(chunk)
                                    logging.info(
                                        "NEXORA media download completed: %s bytes in %s attempt(s)",
                                        downloaded_bytes, download_attempt,
                                    )
                                    break
                                except asyncio.CancelledError:
                                    raise
                                except Exception as download_exc:
                                    logging.exception(
                                        "NEXORA media download interrupted at byte %s (attempt %s/%s)",
                                        downloaded_bytes, download_attempt, max_download_attempts,
                                    )
                                    if download_attempt >= max_download_attempts:
                                        raise RuntimeError(
                                            f"دانلود رسانه پس از {max_download_attempts} تلاش ناموفق ماند؛ "
                                            f"آخرین خطا: {download_exc}"
                                        ) from download_exc
                                    await asyncio.sleep(min(2 ** download_attempt, 8))
                                finally:
                                    if stream is not None:
                                        close_stream = getattr(stream, "close", None)
                                        if callable(close_stream):
                                            try:
                                                await _maybe_await(close_stream())
                                            except Exception:
                                                logging.exception("NEXORA: stream cleanup failed after download attempt")
                        finally:
                            client._get_dc = original_get_dc
                            client._borrow_exported_sender = original_borrow_exported_sender
                            if direct_iter_class is not None and original_direct_iter_init is not None:
                                direct_iter_class._init = original_direct_iter_init

                    if downloaded_bytes <= 0 or not requested_path.is_file() or requested_path.stat().st_size == 0:
                        raise RuntimeError("دانلود ویدیو از مرکز رسانه سروش ناموفق بود؛ جزئیات در bot.log ثبت شد.")

                    source_path = requested_path

                    output_path = temp_dir / "round_video_note.mp4"
                    common_args = [
                        ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(source_path),
                        "-map", "0:v:0", "-map", "0:a?",
                        "-t", "60",
                        "-vf", "scale=480:480:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=480:480,setsar=1,fps=25,format=yuv420p",
                        "-threads", "1", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-ar", "44100",
                        "-movflags", "+faststart", "-f", "mp4",
                    ]
                    encoder_attempts = (
                        ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "30"],
                        ["-c:v", "mpeg4", "-q:v", "7"],
                    )
                    last_stderr = b""
                    converted = False
                    for encoder_args in encoder_attempts:
                        output_path.unlink(missing_ok=True)
                        proc = await asyncio.create_subprocess_exec(
                            *(common_args + encoder_args + [str(output_path)]),
                            stdout=asyncio.subprocess.DEVNULL,
                            stderr=asyncio.subprocess.PIPE,
                        )
                        _, last_stderr = await proc.communicate()
                        if proc.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
                            converted = True
                            break

                    if not converted:
                        detail = (last_stderr or b"").decode("utf-8", "replace")[-1200:]
                        logging.error("Video-note FFmpeg conversion failed: %s", detail)
                        raise RuntimeError("تبدیل با FFmpeg ناموفق شد؛ جزئیات خطا در bot.log ثبت شد.")

                    # Uploads use SPlusPy's own media-DC fallback inside upload_file.py.
                    # Keep the verified normal-auth -> media-only sender override active
                    # during that fallback too; V16 restored it after download, which
                    # made SaveFilePartRequest fall back to the connection server again.
                    async with MEDIA_DOWNLOAD_LOCK:
                        client._get_dc = _nexora_media_get_dc
                        client._borrow_exported_sender = _nexora_borrow_media_sender
                        try:
                            await _maybe_await(
                                client.send_file(int(saved_messages_id), str(output_path), video_note=True)
                            )
                        finally:
                            client._get_dc = original_get_dc
                            client._borrow_exported_sender = original_borrow_exported_sender
                    await _edit_or_reply(event, "✅ ویدیو مسیج با موفقیت در پیام‌های ذخیره‌شده ارسال شد.")
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logging.exception("Video note conversion/send failed")
                    try:
                        await _edit_or_reply(event, f"❌ تبدیل ویدیو مسیج انجام نشد: {exc}")
                    except Exception:
                        logging.exception("Could not send video-note failure reply")
                finally:
                    if temp_dir is not None:
                        shutil.rmtree(temp_dir, ignore_errors=True)
                return

            elif command == "action":
                action_parts = argument.split()
                if len(action_parts) < 2 or action_parts[-1] not in ("روشن", "خاموش"):
                    await _edit_or_reply(event, "فرمت: اکشن تایپ روشن/خاموش، اکشن ضبط صدا روشن/خاموش، اکشن ضبط ویدیو روشن/خاموش")
                    return
                mode = action_parts[-1]
                label = " ".join(action_parts[:-1])
                action_names = {"تایپ": "typing", "ضبط صدا": "record-audio", "ضبط ویدیو": "record-video"}
                action_name = action_names.get(label)
                if not action_name:
                    await _edit_or_reply(event, "نوع اکشن شناخته نشد.")
                    return
                key = (str(chat_id), action_name)
                old_task = action_tasks.get(key)
                if mode == "خاموش":
                    if old_task and not old_task.done():
                        old_task.cancel()
                        await asyncio.gather(old_task, return_exceptions=True)
                    action_tasks.pop(key, None)
                    await _edit_or_reply(event, f"اکشن {label} خاموش شد.")
                    return
                if old_task and not old_task.done():
                    await _edit_or_reply(event, f"اکشن {label} از قبل روشن است.")
                    return
                action_factory = getattr(client, "action", None)
                if not callable(action_factory):
                    await _edit_or_reply(event, "این نوع اکشن در نسخه فعلی کتابخانه پشتیبانی نمی‌شود.")
                    return
                async def keep_action():
                    try:
                        while True:
                            async with action_factory(chat_id, action_name):
                                await asyncio.sleep(4)
                    except asyncio.CancelledError:
                        raise
                    finally:
                        action_tasks.pop(key, None)
                action_tasks[key] = _spawn_task(keep_action())
                await _edit_or_reply(event, f"اکشن {label} روشن شد.")
                return

            return

        # A standalone numeric reply selects a pending font or frame.
        if is_outgoing and text and (config.get("font_choice_pending") or config.get("frame_choice_pending")):
            numeric=text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹","0123456789")).strip()
            if re.fullmatch(r"(?:[1-9][0-9]?|[1-4][0-9]{2}|500)",numeric):
                choice=int(numeric)
                if config.get("font_choice_pending"):
                    config["message_font_style"]=choice
                    config["font_choice_pending"]=False
                    await _edit_or_reply(event,f"فونت شماره {choice} فعال شد.")
                else:
                    config["message_frame_style"]=choice
                    config["frame_choice_pending"]=False
                    await _edit_or_reply(event,f"قاب شماره {choice} فعال شد.")
                save_config()
                return

        # Apply clock and formatting in one edit to avoid serial API calls and rate limits.
        if is_outgoing and text and not text.startswith(prefix):
            display_text = text
            font_number=int(config.get("message_font_style",0) or 0)
            frame_number=int(config.get("message_frame_style",0) or 0)
            if font_number:
                display_text=_font_for_number(font_number,display_text)
            if frame_number:
                left,right=_frame_for_number(frame_number)
                display_text=f"{left}{display_text}{right}"
            if config.get("message_clock_enabled", False):
                clock_pattern = r"^(?:[^\n]{1,12}\s+)?\d{2}:\d{2}:\d{2}\n"
                if not re.match(clock_pattern, display_text):
                    stamp = iran_now().strftime("%H:%M:%S")
                    display_text = f"{stamp}\n{display_text}"
            modes = _active_format_modes()
            if modes:
                await _edit_with_format(event, display_text, modes)
            elif display_text != text:
                try:
                    await event.edit(display_text)
                except Exception:
                    logging.debug("افزودن ساعت به پیام خروجی ناموفق بود.", exc_info=True)
            text = display_text

        # Typewriter is deliberately opt-in; never slow normal message delivery.
        if is_outgoing and text and not text.startswith(prefix) and config.get("typewriter_enabled", False) and len(text) <= 1800:
            _spawn_task(_typewriter_edit(event, text))

        # پردازش پیام‌های ورودی
        if is_outgoing:
            return

        if config.get("auto_seen_enabled") and chat_id is not None:
            _schedule_read_history(chat_id)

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
                            await _edit_or_reply(event, random.choice(messages))
                        except Exception:
                            logging.exception("ارسال پاسخ عاشقانه ناموفق بود.")
                return

        # پیام‌های بدون متنِ سایر کاربران وارد پردازش‌های عادی نشوند.
        if not text:
            return

        # متن‌های فحش فقط با فرمان صریح و ریپلای ارسال می‌شوند؛ پاسخ خودکار به افراد حذف شده است.
        # پاسخ آفلاین فقط در صورت فعال بودن حالت آفلاین اجرا می‌شود.
        if not config.get("offline_mode", True) or not chat_id:
            return

        if str(chat_id) in config.get("blocked_users", []):
            return

        is_private = _event_is_private(event)
        if not is_private:
            return

        if config["reply_once_per_chat"] and chat_id in answered_chats:
            return

        try:
            await _edit_or_reply(event, config.get("offline_text", "الان در دسترس نیستم؛ بعداً جواب می‌دم."))
            answered_chats.add(chat_id)
        except Exception as e:
            logging.warning(
                "پاسخ خودکار ارسال نشد؛ احتمالاً ارسال در این چت مجاز نیست: %s",
                e
            )

    except Exception:
        logging.exception("خطا هنگام پردازش پیام")

async def main():
    print("𝐍𝐄𝐗𝐎𝐑𝐀 𝐒𝐄𝐋𝐅")
    if not lm.ensure_license():
        print("اشتراک فعال نیست؛ برنامه اجرا نشد.")
        return
    print("در حال اتصال به سروش‌پلاس...")
    print("اطلاعات ورود را فقط در همین ترمینال امن سرور وارد کن؛ آن‌ها را برای کسی ارسال نکن.")
    try:
        await client.start()
        worker_mode = os.environ.get("NEXORA_WORKER_MODE") == "1"
        ready_file = BASE / "worker_ready.json"
        if worker_mode:
            authorized = await client.is_user_authorized()
            if not authorized:
                raise RuntimeError("SESSION_NOT_AUTHORIZED")
            ready_tmp = BASE / "worker_ready.json.tmp"
            ready_tmp.write_text(
                json.dumps({
                    "pid": os.getpid(),
                    "ready_at": datetime.now(timezone.utc).isoformat(),
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            os.chmod(ready_tmp, 0o600)
            os.replace(ready_tmp, ready_file)
            os.chmod(ready_file, 0o600)
        print("ورود انجام شد؛ منتظر پیام‌ها هستیم.")
        if config.get("forward_loop_enabled", False):
            start_forward_history_loop()
        if config.get("scheduled_messages") or config.get("repeating_messages"):
            start_scheduler()

        # Group title clock is permanently disabled in this build.
        # If an older build left it enabled, safely restore the original title once.
        if config.get("group_clock_enabled", False):
            logging.warning("ساعت گروه در این نسخه پشتیبانی نمی‌شود؛ تلاش برای بازیابی عنوان قبلی.")
            await stop_group_clock(restore=True)
        else:
            for old_key in ("group_clock_enabled", "group_clock_chat_id", "group_clock_original_title", "group_clock_last_written_title", "blocked_words", "private_silence_enabled"):
                config.pop(old_key, None)
            save_config()
        if config.get("profile_clock_enabled", False):
            _spawn_task(start_profile_clock())
        if (
            config.get("banner_enabled", False)
            and config.get("banner_text")
        ):
            _spawn_task(start_banner_loop())

        await client.run_until_disconnected()
    except KeyboardInterrupt:
        print("\nبرنامه متوقف شد.")
    except Exception:
        logging.exception("اجرای برنامه با خطا مواجه شد.")
    finally:
        if os.environ.get("NEXORA_WORKER_MODE") == "1":
            try:
                ready_file = BASE / "worker_ready.json"
                if ready_file.is_file():
                    payload = json.loads(ready_file.read_text(encoding="utf-8"))
                    if int(payload.get("pid", -1)) == os.getpid():
                        ready_file.unlink()
            except Exception:
                logging.debug("پاک‌سازی نشانگر آمادگی Worker انجام نشد.", exc_info=True)
        try:
            if client.is_connected():
                client.disconnect()
        except Exception:
            pass

if __name__ == "__main__":
    asyncio.run(main())
