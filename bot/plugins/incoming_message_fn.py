import datetime
import logging
import os, time, asyncio, json
import html
import aiofiles

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logging.getLogger("pyrogram").setLevel(logging.WARNING)
LOGGER = logging.getLogger(__name__)

from bot.localisation import Localisation
from bot import (
    DOWNLOAD_LOCATION,
    AUTH_USERS,
    LOG_CHANNEL,
    DUMP_CHANNEL,
    UPDATES_CHANNEL,
    SESSION_NAME,
    data,
    app
)
from bot.db import get_thumbnail, mark_pm_started, prefers_private_delivery
from bot.db import users
from bot.helper_funcs.access import can_use_bot, get_chat_type_name, get_requester_id

from bot.helper_funcs.ffmpeg import (
    convert_video,
    media_info,
    take_screen_shot
)

from bot.helper_funcs.display_progress import (
    progress_for_pyrogram,
    TimeFormatter,
    humanbytes
)

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler, CallbackQueryHandler
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors.exceptions.bad_request_400 import (
    UserNotParticipant,
    UsernameNotOccupied,
    ChatAdminRequired,
    PeerIdInvalid
)

from PIL import Image

def fix_thumb(path):
    try:
        img = Image.open(path)
        img.thumbnail((320, 320))
        img.save(path, "JPEG", quality=85)
        return path
    except:
        return None

# ─────────────────────────────────────
CURRENT_PROCESSES = {}
CHAT_FLOOD = {}
broadcast_ids = {}
bot = app
# ─────────────────────────────────────


async def resolve_thumbnail(app, user_id: int):
    """
    Returns a LOCAL thumbnail path for send_document,
    or None if not available.
    """
    user = await users.find_one({"_id": user_id})
    if not user:
        return None

    file_id = user.get("thumbnail_file_id")
    if not file_id:
        return None

    tmp_dir = os.path.join(DOWNLOAD_LOCATION, "tmp_thumbs")
    os.makedirs(tmp_dir, exist_ok=True)

    tmp_path = os.path.join(tmp_dir, f"{user_id}.jpg")

    try:
        await app.download_media(file_id, file_name=tmp_path)
        return tmp_path if os.path.exists(tmp_path) else None
    except Exception as e:
        LOGGER.error(f"Temp thumbnail download failed: {e}")
        return None

async def incoming_start_message_f(bot, update):
    """/start command"""
    if update.from_user and get_chat_type_name(update) == "private":
        await mark_pm_started(update.from_user.id)

    await update.reply_text(
        text=(
            f"{Localisation.START_TEXT}\n\n"
            "Use /savepm on to receive files in PM or /savepm off to receive them back in the group."
        ),
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton('Channel', url='https://t.me/Anime_Station_Bots')]]
        )
    )


async def incoming_compress_message_f(update):
    """/compress command"""

    if not await can_use_bot(update):
        return await update.reply_text("❌ You are not authorized")

    requester_id = get_requester_id(update)
    if not requester_id:
        return await update.reply_text("❌ Could not identify who requested this task.")

    d_start = time.time()
    u_start = time.time()

    sent_message = await update.reply_text(Localisation.DOWNLOAD_START)

    # ───────── DOWNLOAD ─────────
    try:
        status = os.path.join(DOWNLOAD_LOCATION, "status.json")
        os.makedirs(DOWNLOAD_LOCATION, exist_ok=True)

        with open(status, "w") as f:
            json.dump({"running": True, "message": sent_message.id}, f)

        video = await bot.download_media(
            message=update,
            progress=progress_for_pyrogram,
            progress_args=(bot, Localisation.DOWNLOAD_START, sent_message, d_start)
        )

        if not video:
            return await sent_message.edit_text("❌ Download stopped")

    except Exception as e:
        LOGGER.error(f"Download error: {e}")
        return await sent_message.edit_text(str(e))

    await sent_message.edit_text(Localisation.SAVED_RECVD_DOC_FILE)

    # ───────── MEDIA INFO ─────────
    duration, bitrate = await media_info(video)
    if not duration:
        return await sent_message.edit_text("⚠️ Failed to read media info")

    # ───────── SCREENSHOT (FALLBACK THUMB) ─────────
    screenshot_thumb = await take_screen_shot(
        video,
        os.path.dirname(video),
        duration / 2
    )

    if not screenshot_thumb or not os.path.exists(screenshot_thumb):
        screenshot_thumb = None

    # ───────── COMPRESS ─────────
    compress_msg = await bot.send_message(LOG_CHANNEL, "🎬 Compressing Video...")
    await sent_message.edit_text(Localisation.COMPRESS_START)

    output = await convert_video(
        video,
        DOWNLOAD_LOCATION,
        duration,
        bot,
        sent_message,
        compress_msg,
        source_message=update
    )

    await compress_msg.delete()

    if not output:
        return await sent_message.edit_text("❌ Compression failed")

    # ───────── UPLOAD ─────────
    await sent_message.edit_text(Localisation.UPLOAD_START)
    upload_log = await bot.send_message(LOG_CHANNEL, "📤 Uploading Video...")

    file_name = os.path.basename(output)
    caption = f"**{file_name}**"

    prefer_private = await prefers_private_delivery(requester_id)

    target_chat_id = update.chat.id
    reply_to_message_id = update.id
    if (
        get_chat_type_name(update) in {"group", "supergroup"}
        and prefer_private
    ):
        target_chat_id = requester_id
        reply_to_message_id = None

    # ───────── THUMBNAIL (FINAL SAFE LOGIC) ─────────
    thumb_path = None

    user = await users.find_one({"_id": requester_id})
    thumb_file_id = user.get("thumbnail_file_id") if user else None

    # If user thumbnail exists → download TEMP copy
    if thumb_file_id:
        try:
            tmp_dir = os.path.join(DOWNLOAD_LOCATION, "tmp_thumbs")
            os.makedirs(tmp_dir, exist_ok=True)

            thumb_path = os.path.join(tmp_dir, f"{requester_id}.jpg")

            await bot.download_media(thumb_file_id, file_name=thumb_path)

            if not os.path.exists(thumb_path):
                thumb_path = None
            else:
                thumb_path = fix_thumb(thumb_path) or thumb_path
                LOGGER.info("Using USER thumbnail (temp file)")

        except Exception as e:
            LOGGER.error(f"Temp thumbnail download failed: {e}")
            thumb_path = None

    # Fallback → screenshot
    if not thumb_path and screenshot_thumb:
        thumb_path = fix_thumb(screenshot_thumb) or screenshot_thumb
        LOGGER.info("Using SCREENSHOT thumbnail")

    if not thumb_path:
        LOGGER.warning("Uploading without thumbnail")

    # ───────── SEND DOCUMENT ─────────
    pm_delivery_requested = (
        target_chat_id != update.chat.id
        and bool(requester_id)
        and prefer_private
    )

    try:
        if reply_to_message_id and target_chat_id == update.chat.id:
            upload = await update.reply_document(
                document=output,
                caption=caption,
                force_document=True,
                thumb=thumb_path,  # LOCAL FILE PATH ONLY
                progress=progress_for_pyrogram,
                progress_args=(bot, Localisation.UPLOAD_START, sent_message, u_start)
            )
        else:
            upload = await bot.send_document(
                chat_id=target_chat_id,
                document=output,
                caption=caption,
                force_document=True,
                thumb=thumb_path,  # LOCAL FILE PATH ONLY
                progress=progress_for_pyrogram,
                progress_args=(bot, Localisation.UPLOAD_START, sent_message, u_start)
            )

    except Exception as e:
        LOGGER.error(f"Upload failed: {e}")

        if pm_delivery_requested:
            try:
                await sent_message.edit_text(
                    "PM delivery failed, so I am sending the file in the current chat.\n"
                    "Please make sure you started the bot in PM and did not block it."
                )
            except Exception:
                pass
            pm_delivery_requested = False

        upload = await update.reply_document(
            document=output,
            caption=caption,
            force_document=True,
            thumb=thumb_path,
            progress=progress_for_pyrogram,
            progress_args=(bot, Localisation.UPLOAD_START, sent_message, u_start)
        )

    if pm_delivery_requested and upload:
        try:
            await update.reply_text("The encoded file has been sent to your PM.")
        except Exception:
            pass

    if DUMP_CHANNEL and str(DUMP_CHANNEL).strip().lower() != "none":
        try:
            requester_name = "Unknown User"
            requester_mention = "Unknown User"
            requester_id_text = "N/A"
            if update.from_user:
                requester_name = html.escape(update.from_user.first_name or "User")
                requester_mention = (
                    f'<a href="tg://user?id={update.from_user.id}">{requester_name}</a>'
                )
                requester_id_text = str(update.from_user.id)

            dump_caption = (
                f"<b>File:</b> <code>{html.escape(file_name)}</code>\n"
                f"<b>User:</b> {requester_mention}\n"
                f"<b>User ID:</b> <code>{requester_id_text}</code>"
            )

            if upload and upload.document:
                await bot.send_document(
                    chat_id=DUMP_CHANNEL,
                    document=upload.document.file_id,
                    caption=dump_caption,
                    force_document=True
                )
        except Exception as e:
            LOGGER.error(f"Dump channel send failed: {e}")

    await upload_log.delete()
    await sent_message.delete()

    # ───────── CLEANUP ─────────
    for f in (video, output, screenshot_thumb, thumb_path):
        try:
            if f and isinstance(f, str) and os.path.exists(f):
                os.remove(f)
        except:
            pass

    await bot.send_message(LOG_CHANNEL, "✅ Upload Done, Bot is Free Now")

async def incoming_cancel_message_f(bot, update):
    """/cancel command"""
    if update.from_user.id not in AUTH_USERS:
        try:
            await update.message.delete()
        except:
            pass
        return

    status = DOWNLOAD_LOCATION + "/status.json"
    if os.path.exists(status):
        reply_markup = InlineKeyboardMarkup(
            [[
                InlineKeyboardButton("Yes 🚫", callback_data="fuckingdo"),
                InlineKeyboardButton("No 🤗", callback_data="fuckoff")
            ]]
        )
        await update.reply_text(
            "Are you sure? 🚫 This will stop the compression!",
            reply_markup=reply_markup
        )
    else:
        await update.reply_text("No active compression exists")
