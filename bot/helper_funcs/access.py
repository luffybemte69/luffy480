from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import bot
from bot import AUTH_USERS
from bot.db import has_started_pm, is_group_authorized


def is_owner(user_id: int) -> bool:
    return user_id in AUTH_USERS


def get_requester_id(message):
    explicit_requester = getattr(message, "_requester_user_id", None)
    if explicit_requester:
        return explicit_requester

    from_user = getattr(message, "from_user", None)
    if from_user:
        return from_user.id

    return None


def get_chat_type_name(message) -> str:
    chat_type = getattr(getattr(message, "chat", None), "type", None)
    if chat_type is None:
        return ""

    value = getattr(chat_type, "value", None)
    if value:
        return str(value).lower()

    text = str(chat_type).lower()
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    return text


def is_group_chat(message) -> bool:
    return get_chat_type_name(message) in {"group", "supergroup"}


async def can_use_bot(message) -> bool:
    requester_id = get_requester_id(message)
    if not message or not requester_id:
        return False

    if is_owner(requester_id):
        return True

    if is_group_chat(message):
        return await is_group_authorized(message.chat.id)

    return False


async def ensure_usage_access(message) -> bool:
    if await can_use_bot(message):
        return True

    if get_chat_type_name(message) == "private":
        await message.reply_text(
            "This bot is not enabled for you in PM. Use it from an authorized group or ask the owner to authorize your group."
        )
    else:
        await message.reply_text(
            "This group is not authorized yet. The owner can run /authorize here to enable the bot."
        )
    return False


async def ensure_pm_started(message) -> bool:
    requester_id = get_requester_id(message)
    if not message or not requester_id:
        return False

    if get_chat_type_name(message) == "private":
        return True

    if is_owner(requester_id):
        return True

    if await has_started_pm(requester_id):
        return True

    reply_markup = None
    if bot.BOT_USERNAME:
        start_url = f"https://t.me/{bot.BOT_USERNAME}?start=setup"
        reply_markup = InlineKeyboardMarkup(
            [[InlineKeyboardButton("Start Bot In PM", url=start_url)]]
        )

    await message.reply_text(
        "Start the bot in PM first so I can save your settings and deliver files safely.",
        reply_markup=reply_markup,
    )
    return False


async def can_manage_personal_settings(message) -> bool:
    if get_chat_type_name(message) == "private":
        return True
    return await can_use_bot(message)
