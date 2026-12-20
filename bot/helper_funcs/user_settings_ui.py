from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def build_delivery_settings_text(prefer_private: bool) -> str:
    current = "PM" if prefer_private else "Current chat"
    return (
        "<b>File Delivery Setting</b>\n\n"
        f"<b>Current:</b> <code>{current}</code>\n\n"
        "Choose where the encoded file should be delivered."
    )


def build_delivery_settings_markup(user_id: int, prefer_private: bool) -> InlineKeyboardMarkup:
    pm_label = "PM On" if prefer_private else "Turn PM On"
    chat_label = "Chat On" if not prefer_private else "Turn PM Off"

    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(pm_label, callback_data=f"savepm:{user_id}:on"),
                InlineKeyboardButton(chat_label, callback_data=f"savepm:{user_id}:off"),
            ],
            [InlineKeyboardButton("Close", callback_data=f"savepm:{user_id}:close")],
        ]
    )
