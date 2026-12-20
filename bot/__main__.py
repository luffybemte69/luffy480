from datetime import datetime as dt
import os

import bot as bot_state
from pyrogram import filters
from pyrogram.handlers import CallbackQueryHandler, MessageHandler
from pyrogram.types import BotCommand

from bot import AUTH_USERS, DOWNLOAD_LOCATION, DUMP_CHANNEL, LOG_CHANNEL, LOGGER, app, data
from bot.autorename import apply_template, extract_with_regex
from bot.db import (
    authorize_group,
    delete_thumbnail,
    get_encoder_settings,
    get_rename_template,
    get_thumbnail,
    is_group_authorized,
    prefers_private_delivery,
    set_delivery_preference,
    set_encoder_settings,
    set_metadata,
    set_rename_template,
    set_thumbnail,
    unauthorize_group,
)
from bot.helper_funcs.access import can_manage_personal_settings, ensure_pm_started, ensure_usage_access, get_chat_type_name
from bot.helper_funcs.user_settings_ui import build_delivery_settings_markup, build_delivery_settings_text
from bot.helper_funcs.utils import add_task, on_task_complete
from bot.plugins.call_back_button_handler import button
from bot.plugins.incoming_message_fn import (
    incoming_cancel_message_f,
    incoming_start_message_f,
)
from bot.plugins.status_message_fn import eval_message_f, exec_message_f, upload_log_file


def is_owner(user_id: int) -> bool:
    return user_id in AUTH_USERS


def command_value(message):
    text = message.text or message.caption or ""
    parts = text.split(" ", 1)
    return parts[1].strip() if len(parts) > 1 else None


def format_delivery(prefer_private: bool) -> str:
    return "PM" if prefer_private else "Current chat"


def ts(milliseconds: int) -> str:
    seconds, milliseconds = divmod(int(milliseconds), 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    tmp = (
        ((str(days) + "d, ") if days else "")
        + ((str(hours) + "h, ") if hours else "")
        + ((str(minutes) + "m, ") if minutes else "")
        + ((str(seconds) + "s, ") if seconds else "")
        + ((str(milliseconds) + "ms, ") if milliseconds else "")
    )
    return tmp[:-2]


async def register_bot_commands(client):
    commands = [
        BotCommand("start", "Start bot in PM"),
        BotCommand("help", "Show help"),
        BotCommand("settings", "Show your saved settings"),
        BotCommand("setformat", "Save your rename template"),
        BotCommand("check", "Preview autorename fields"),
        BotCommand("setmeta", "Save metadata"),
        BotCommand("crf", "Save your CRF"),
        BotCommand("codec", "Save your video codec"),
        BotCommand("resolution", "Save your resolution"),
        BotCommand("preset", "Save your preset"),
        BotCommand("audiobit", "Save your audio bitrate"),
        BotCommand("audio", "Save your audio codec"),
        BotCommand("savepm", "Choose PM or chat delivery"),
        BotCommand("authorize", "Owner: authorize this group"),
        BotCommand("unauthorize", "Owner: remove group access"),
        BotCommand("compress", "Queue a replied file"),
        BotCommand("cancel", "Cancel running task"),
        BotCommand("ping", "Check bot uptime"),
    ]

    try:
        await client.set_bot_commands(commands)
    except Exception as exc:
        LOGGER.warning("Failed to set bot commands: %s", exc)


async def queue_media_message(message, target_message):
    if message.from_user:
        setattr(target_message, "_requester_user_id", message.from_user.id)
    query = await message.reply_text(
        "Added to queue.\nYour encode will start automatically when the previous task finishes."
    )
    data.append(target_message)
    if len(data) == 1:
        await query.delete()
        await add_task(target_message)


if __name__ == "__main__":
    if not os.path.isdir(DOWNLOAD_LOCATION):
        os.makedirs(DOWNLOAD_LOCATION)

    uptime = dt.now()

    @app.on_start()
    async def startup_log(client):
        me = await client.get_me()
        bot_state.BOT_USERNAME = me.username
        LOGGER.info("Bot started as @%s (id: %s)", me.username, me.id)
        await register_bot_commands(client)

    incoming_start_message_handler = MessageHandler(
        incoming_start_message_f,
        filters=filters.command(["start"])
    )
    app.add_handler(incoming_start_message_handler)

    @app.on_message(filters.command(["authorize"]))
    async def authorize_group_cmd(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("Only the owner can authorize groups.")

        if get_chat_type_name(message) not in {"group", "supergroup"}:
            return await message.reply_text("Run /authorize inside the target group.")

        await authorize_group(
            message.chat.id,
            message.chat.title or str(message.chat.id),
            message.from_user.id,
        )
        await message.reply_text("This group is now authorized. All members can use the bot here.")

    @app.on_message(filters.command(["unauthorize"]))
    async def unauthorize_group_cmd(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("Only the owner can unauthorize groups.")

        if get_chat_type_name(message) not in {"group", "supergroup"}:
            return await message.reply_text("Run /unauthorize inside the target group.")

        removed = await unauthorize_group(message.chat.id)
        text = "This group has been removed from the authorized list." if removed else "This group was not authorized."
        await message.reply_text(text)

    @app.on_message(filters.command(["sthumb", "setthumb"]))
    async def set_thumbnail_cmd(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        if not message.reply_to_message or not message.reply_to_message.photo:
            return await message.reply_text(
                "Reply to a photo with /setthumb to save it as your thumbnail."
            )

        await set_thumbnail(message.from_user.id, message.reply_to_message.photo.file_id)
        await message.reply_text("Thumbnail saved successfully.")

    @app.on_message(filters.command(["thumb"]))
    async def view_thumbnail(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        thumb_id = await get_thumbnail(message.from_user.id)
        if not thumb_id:
            return await message.reply_text("You do not have any saved thumbnail.")

        await app.send_photo(message.chat.id, thumb_id, caption="Your saved thumbnail")

    @app.on_message(filters.command(["delthumb"]))
    async def delete_thumbnail_cmd(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        await delete_thumbnail(message.from_user.id)
        await message.reply_text("Thumbnail deleted.")

    @app.on_message(filters.command(["setformat", "setrename"]))
    async def setrename_handler(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        template = command_value(message)
        if not template:
            return await message.reply_text(
                "Usage:\n"
                "/setrename {title} S{season}E{episode} [{quality}] {audio} {subtitle_tag}\n\n"
                "Extra placeholders:\n"
                "{audio_tag}, {subtitle_tag}, {stream_tag}"
            )

        await set_rename_template(message.from_user.id, template)
        await message.reply_text("Your rename template has been saved.")

    @app.on_message(filters.command(["check"]))
    async def check_autorename_handler(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        target = message.reply_to_message or message
        media = target.video or target.document
        if not media:
            return await message.reply_text("Reply to a video or document to preview autorename.")

        file_name = getattr(media, "file_name", None)
        if not file_name:
            return await message.reply_text("I could not read this file name.")

        template = await get_rename_template(message.from_user.id)
        encoder_settings = await get_encoder_settings(message.from_user.id)
        parsed = extract_with_regex(file_name, encoder_settings["resolution"], target.caption)
        final_name = apply_template(template, parsed)

        await message.reply_text(
            "<b>AutoRename Check</b>\n\n"
            f"<b>File:</b> <code>{file_name}</code>\n"
            f"<b>Title:</b> <code>{parsed.get('title') or 'N/A'}</code>\n"
            f"<b>Season:</b> <code>{parsed.get('season') or 'N/A'}</code>\n"
            f"<b>Episode:</b> <code>{parsed.get('episode') or 'N/A'}</code>\n"
            f"<b>Quality:</b> <code>{parsed.get('quality') or 'N/A'}</code>\n"
            f"<b>Audio Tag:</b> <code>{parsed.get('audio_tag') or 'N/A'}</code>\n"
            f"<b>Subtitle Tag:</b> <code>{parsed.get('subtitle_tag') or 'N/A'}</code>\n\n"
            f"<b>Template:</b> <code>{template}</code>\n"
            f"<b>Preview:</b> <code>{final_name}.mkv</code>"
        )

    @app.on_message(filters.command(["setmeta"]))
    async def setmeta_handler(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        raw = command_value(message)
        if not raw:
            return await message.reply_text(
                "Usage:\n"
                "/setmeta title=Encoded by Anime Station | artist=Anime Station | author=Anime Station | "
                "video=Anime Station | audio=Anime Station | subtitle=Anime Station"
            )

        parsed_data = {
            "title": None,
            "artist": None,
            "author": None,
            "video": None,
            "audio": None,
            "subtitle": None,
        }

        for part in raw.split("|"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            key = key.strip().lower()
            value = value.strip()
            if key in parsed_data and value:
                parsed_data[key] = value

        await set_metadata(
            message.from_user.id,
            title=parsed_data["title"],
            artist=parsed_data["artist"],
            author=parsed_data["author"],
            video=parsed_data["video"],
            audio=parsed_data["audio"],
            subtitle=parsed_data["subtitle"],
        )

        saved = [f"{key}={value}" for key, value in parsed_data.items() if value]
        if not saved:
            return await message.reply_text("No valid metadata was provided.")

        await message.reply_text("Metadata saved:\n\n" + "\n".join(saved))

    @app.on_message(filters.command(["crf"]))
    async def change_crf(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /crf 30")

        await set_encoder_settings(message.from_user.id, crf=value)
        await message.reply_text(f"Saved CRF: {value}")

    @app.on_message(filters.command(["audio"]))
    async def change_audio_codec(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /audio libopus")

        await set_encoder_settings(message.from_user.id, audio_codec=value)
        await message.reply_text(f"Saved audio codec: {value}")

    @app.on_message(filters.command(["resolution"]))
    async def change_resolution(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /resolution 854x480")

        await set_encoder_settings(message.from_user.id, resolution=value)
        await message.reply_text(f"Saved resolution: {value}")

    @app.on_message(filters.command(["preset"]))
    async def change_preset(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /preset veryfast")

        await set_encoder_settings(message.from_user.id, preset=value)
        await message.reply_text(f"Saved preset: {value}")

    @app.on_message(filters.command(["codec"]))
    async def change_codec(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /codec libx264")

        await set_encoder_settings(message.from_user.id, codec=value)
        await message.reply_text(f"Saved video codec: {value}")

    @app.on_message(filters.command(["audiobit"]))
    async def change_audio_bitrate(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = command_value(message)
        if not value:
            return await message.reply_text("Usage: /audiobit 40k")

        await set_encoder_settings(message.from_user.id, audio_bitrate=value)
        await message.reply_text(f"Saved audio bitrate: {value}")

    @app.on_message(filters.command(["savepm"]))
    async def savepm_handler(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        value = (command_value(message) or "").lower()
        prefer_private = await prefers_private_delivery(message.from_user.id)

        if value:
            if value not in {"on", "off", "yes", "no", "pm", "chat"}:
                return await message.reply_text("Usage: /savepm, /savepm on or /savepm off")

            prefer_private = value in {"on", "yes", "pm"}
            await set_delivery_preference(message.from_user.id, prefer_private)

        await message.reply_text(
            build_delivery_settings_text(prefer_private),
            reply_markup=build_delivery_settings_markup(message.from_user.id, prefer_private),
        )

    @app.on_message(filters.command(["settings"]))
    async def settings_handler(_, message):
        if not await can_manage_personal_settings(message):
            return await message.reply_text("Open PM or use this inside an authorized group.")

        encoder_settings = await get_encoder_settings(message.from_user.id)
        prefer_private = await prefers_private_delivery(message.from_user.id)

        await message.reply_text(
            "<b>Your saved encode settings</b>\n\n"
            f"<b>Codec</b>: <code>{encoder_settings['codec']}</code>\n"
            f"<b>CRF</b>: <code>{encoder_settings['crf']}</code>\n"
            f"<b>Resolution</b>: <code>{encoder_settings['resolution']}</code>\n"
            f"<b>Preset</b>: <code>{encoder_settings['preset']}</code>\n"
            f"<b>Audio bitrate</b>: <code>{encoder_settings['audio_bitrate']}</code>\n"
            f"<b>Audio codec</b>: <code>{encoder_settings['audio_codec']}</code>\n"
            f"<b>Delivery</b>: <code>{format_delivery(prefer_private)}</code>"
        )

    @app.on_message(filters.command(["compress"]))
    async def compress_message(_, message):
        if not await ensure_usage_access(message):
            return
        if not await ensure_pm_started(message):
            return

        target_message = message.reply_to_message
        if not target_message or not (target_message.video or target_message.document):
            return await message.reply_text("Reply to a video or document with /compress.")

        await queue_media_message(message, target_message)

    @app.on_message(filters.command(["restart"]))
    async def restart_bot(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("Only the owner can restart the bot.")

        await message.reply_text("Restarting the bot.")
        raise SystemExit(1)

    @app.on_message(filters.command(["clear"]))
    async def clear_queue(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("Only the owner can clear the queue.")

        data.clear()
        await message.reply_text("Queue cleared.")

    @app.on_message(filters.incoming & (filters.video | filters.document))
    async def handle_video_document(_, message):
        if not message.from_user or message.from_user.is_bot:
            return
        if str(message.chat.id) in {str(DUMP_CHANNEL), str(LOG_CHANNEL)}:
            return
        if message.reply_to_message:
            return
        if not await ensure_usage_access(message):
            return
        if not await ensure_pm_started(message):
            return

        await queue_media_message(message, message)

    @app.on_message(filters.command(["cancel"]))
    async def cancel_task(_, message):
        await incoming_cancel_message_f(app, message)

    @app.on_message(filters.command(["exec"]))
    async def execute_command(_, message):
        await exec_message_f(app, message)

    @app.on_message(filters.command(["eval"]))
    async def eval_command(_, message):
        await eval_message_f(app, message)

    @app.on_message(filters.command(["stop"]))
    async def stop_task(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("Only the owner can stop the queue.")
        if not data:
            return await message.reply_text("Queue is already empty.")
        await on_task_complete()

    @app.on_message(filters.command(["help"]))
    async def help_message(_, message):
        is_authorized_group = get_chat_type_name(message) in {"group", "supergroup"} and await is_group_authorized(message.chat.id)
        await message.reply_text(
            "Hi, I am a video encoder bot.\n\n"
            "Use me in PM if you are the owner, or inside a group that the owner has enabled with /authorize.\n"
            "New features:\n"
            "/authorize and /unauthorize for groups\n"
            "/savepm on|off to choose PM delivery\n"
            "Per-user /crf /codec /resolution /preset /audiobit /audio settings\n"
            "Auto rename now supports {audio_tag}, {subtitle_tag}, {stream_tag}\n\n"
            f"This chat authorized: {'Yes' if is_authorized_group else 'No'}"
        )

    @app.on_message(filters.command(["log"]))
    async def log_message(_, message):
        await upload_log_file(app, message)

    @app.on_message(filters.command(["ping"]))
    async def ping_bot(_, message):
        stt = dt.now()
        ed = dt.now()
        uptime_text = ts(int((ed - uptime).seconds) * 1000)
        ping_ms = (ed - stt).microseconds / 1000
        await message.reply_text(f"{uptime_text}\nPing = {ping_ms}ms")

    call_back_button_handler = CallbackQueryHandler(button)
    app.add_handler(call_back_button_handler)
    app.run()
