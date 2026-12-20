import logging
import asyncio
import os
import time
import re
import json
import subprocess
import math
import shlex
from hachoir.metadata import extractMetadata
from hachoir.parser import createParser
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.helper_funcs.display_progress import TimeFormatter
from bot.localisation import Localisation
from bot.db import get_encoder_settings, get_rename_template, get_user_metadata
from bot.autorename import extract_with_regex, apply_template
from bot.helper_funcs.access import get_requester_id

from bot import (
    FINISHED_PROGRESS_STR,
    UN_FINISHED_PROGRESS_STR,
    DOWNLOAD_LOCATION,
    pid_list
)

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
LOGGER = logging.getLogger(__name__)


def build_stream_tag(stream_details: dict) -> dict:
    audio_tag = stream_details.get("audio_tag")
    subtitle_tag = stream_details.get("subtitle_tag")

    if audio_tag and subtitle_tag:
        stream_details["stream_tag"] = f"{audio_tag} {subtitle_tag}"
    elif audio_tag:
        stream_details["stream_tag"] = audio_tag
    elif subtitle_tag:
        stream_details["stream_tag"] = subtitle_tag

    return stream_details


async def probe_stream_details(video_file: str) -> dict:
    try:
        process = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-of",
            "json",
            video_file,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            LOGGER.warning(
                "ffprobe failed for %s: %s",
                video_file,
                (stderr or b"").decode(errors="ignore").strip(),
            )
            return {}

        payload = json.loads((stdout or b"{}").decode(errors="ignore"))
    except Exception as exc:
        LOGGER.warning("Failed to probe %s: %s", video_file, exc)
        return {}

    audio_count = sum(
        1 for stream in payload.get("streams", []) if stream.get("codec_type") == "audio"
    )
    subtitle_count = sum(
        1 for stream in payload.get("streams", []) if stream.get("codec_type") == "subtitle"
    )

    stream_details = {
        "audio_count": audio_count,
        "subtitle_count": subtitle_count,
    }

    if audio_count == 2:
        stream_details["audio"] = "Dual"
        stream_details["audio_tag"] = "Dual Audio"
    elif audio_count > 2:
        stream_details["audio"] = "Multi"
        stream_details["audio_tag"] = "Multi Audio"
    elif audio_count == 1:
        stream_details["audio"] = "Sub"

    if subtitle_count == 2:
        stream_details["subtitle_tag"] = "Dual Sub"
    elif subtitle_count > 2:
        stream_details["subtitle_tag"] = "Multi Sub"

    return build_stream_tag(stream_details)

async def convert_video(video_file, output_directory, total_time, bot, message, chan_msg, source_message=None):

    # ─────────────────────────────────────
    # 1️⃣ USER & ORIGINAL FILE
    # ─────────────────────────────────────
    ctx_message = source_message or message
    user_id = get_requester_id(ctx_message) or ctx_message.chat.id
    media = getattr(ctx_message, "document", None) or getattr(ctx_message, "video", None)
    original_name = getattr(media, "file_name", None) or os.path.basename(video_file)

    # ─────────────────────────────────────
    # 2️⃣ AUTO RENAME (USER BASED)
    # ─────────────────────────────────────
    encoder_settings = await get_encoder_settings(user_id)
    rename_template = await get_rename_template(user_id)
    stream_details = await probe_stream_details(video_file)
    anime_data = extract_with_regex(
        original_name,
        encoder_settings["resolution"],
        ctx_message.caption,
        stream_details=stream_details,
    )
    final_name = apply_template(rename_template, anime_data)
    if not final_name:
        final_name = os.path.splitext(original_name)[0]

    out_put_file_name = os.path.join(
        output_directory,
        f"{final_name}.mkv"
    )

    # ─────────────────────────────────────
    # 3️⃣ PROGRESS FILE
    # ─────────────────────────────────────
    progress = os.path.join(output_directory, "progress.txt")
    with open(progress, "w"):
        pass

    # ─────────────────────────────────────
    # 4️⃣ USER METADATA (WITH DEFAULTS)
    # ─────────────────────────────────────
    user_meta = await get_user_metadata(user_id)

    default_title = "Encoded By Anime Station"
    default_artist = "Anime Station"
    default_author = "Anime Station"
    default_video = "Anime Station"
    default_audio = "Anime Station"
    default_subtitle = "Anime Station"

    meta_title = user_meta.get("title") or default_title
    meta_artist = user_meta.get("artist") or default_artist
    meta_author = user_meta.get("author") or default_author
    meta_video = user_meta.get("video") or default_video
    meta_audio = user_meta.get("audio") or default_audio
    meta_subtitle = user_meta.get("subtitle") or default_subtitle

    # ─────────────────────────────────────
    # 5️⃣ METADATA COMMANDS (FULL)
    # ─────────────────────────────────────
    meta_title = meta_title.replace('"', '\\"')
    meta_artist = meta_artist.replace('"', '\\"')
    meta_author = meta_author.replace('"', '\\"')
    meta_video = meta_video.replace('"', '\\"')
    meta_audio = meta_audio.replace('"', '\\"')
    meta_subtitle = meta_subtitle.replace('"', '\\"')

    metadata_cmd = (
        f'-metadata title="{meta_title}" '
        f'-metadata artist="{meta_artist}" '
        f'-metadata author="{meta_author}" '
    )

    stream_metadata_cmd = (
        f'-metadata:s:v title="{meta_video}" '
        f'-metadata:s:a title="{meta_audio}" '
        f'-metadata:s:s title="{meta_subtitle}" '
    )

    # ─────────────────────────────────────
    # 6️⃣ ENCODER SETTINGS (USER BASED)
    # ─────────────────────────────────────
    watermark_text = ""
    watermark_position = "15:15"
    watermark_fontfile = "Italic.ttf"
    watermark_fontsize = 29
    watermark_fontcolor = "white"

    # ─────────────────────────────────────
    # 7️⃣ FFMPEG COMMAND
    # ─────────────────────────────────────
    file_genertor_command = (
        f'ffmpeg -hide_banner -loglevel error -progress "{progress}" '
        f'-i "{video_file}" '
        f'{metadata_cmd}'
        f'{stream_metadata_cmd}'
        f'-vf "drawtext=fontfile={watermark_fontfile}:'
        f'fontsize={watermark_fontsize}:fontcolor={watermark_fontcolor}:'
        f'x={watermark_position}:y={watermark_position}:'
        f'text=\'{watermark_text}\'" '
        f'-c:v {shlex.quote(encoder_settings["codec"])} -map 0 -crf {shlex.quote(encoder_settings["crf"])} '
        f'-c:s copy -pix_fmt yuv420p -s {shlex.quote(encoder_settings["resolution"])} '
        f'-b:v 150k -c:a {shlex.quote(encoder_settings["audio_codec"])} -b:a {shlex.quote(encoder_settings["audio_bitrate"])} '
        f'-max_muxing_queue_size 4096 '
        f'-preset {shlex.quote(encoder_settings["preset"])} "{out_put_file_name}" -y'
    )

    # ─────────────────────────────────────
    # 8️⃣ RUN PROCESS
    # ─────────────────────────────────────
    COMPRESSION_START_TIME = time.time()

    process = await asyncio.create_subprocess_shell(
        file_genertor_command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    pid_list.insert(0, process.pid)

    # ─────────────────────────────────────
    # 9️⃣ SAVE PID FOR CANCEL
    # ─────────────────────────────────────
    status = os.path.join(output_directory, "status.json")
    with open(status, "r+") as f:
        statusMsg = json.load(f)
        statusMsg["pid"] = process.pid
        statusMsg["message"] = message.id
        f.seek(0)
        json.dump(statusMsg, f, indent=2)

    # ─────────────────────────────────────
    # 🔟 PROGRESS LOOP (UNCHANGED)
    # ─────────────────────────────────────
    while process.returncode is None:
        await asyncio.sleep(3)

        with open(progress, "r") as file:
            text = file.read()

        frame = re.findall(r"frame=(\d+)", text)
        time_in_us = re.findall(r"out_time_ms=(\d+)", text)
        speed = re.findall(r"speed=(\d+\.?\d*)", text)
        prog = re.findall(r"progress=(\w+)", text)

        frame = int(frame[-1]) if frame else 1
        speed = float(speed[-1]) if speed else 1
        time_in_us = int(time_in_us[-1]) if time_in_us else 1

        if prog and prog[-1] == "end":
            break

        elapsed_time = time_in_us / 1_000_000
        percent = min(100, math.floor(elapsed_time * 100 / total_time))
        diff = math.floor((total_time - elapsed_time) / speed)
        ETA = "-" if diff <= 0 else TimeFormatter(diff * 1000)

        progress_str = (
            f"♻️<b>ᴘʀᴏɢʀᴇss:</b> {percent}%\n"
            f"[{FINISHED_PROGRESS_STR * (percent // 10)}"
            f"{UN_FINISHED_PROGRESS_STR * (10 - percent // 10)}]"
        )

        stats = (
            "⚡ <b>ᴇɴᴄᴏᴅɪɴɢ ɪɴ ᴘʀᴏɢʀᴇss</b>\n\n"
            f"🕛 <b>ᴛɪᴍᴇ ʟᴇғᴛ:</b> {ETA}\n\n"
            f"{progress_str}"
        )

        try:
            await message.edit_text(
                stats,
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("❌ Cancel ❌", callback_data="cancel_process")]]
                )
            )
        except Exception:
            pass

    stdout, stderr = await process.communicate()
    if pid_list:
        pid_list.pop(0)

    if process.returncode != 0:
        error_text = (stderr or b"").decode(errors="ignore").strip()
        LOGGER.error("FFmpeg failed for %s | rc=%s | err=%s", original_name, process.returncode, error_text)
        return None

    return out_put_file_name if os.path.exists(out_put_file_name) else None
    
async def take_screen_shot(video_file, output_directory, ttl):
    out_put_file_name = os.path.join(
        output_directory,
        str(time.time()) + ".jpg"
    )
    if video_file.upper().endswith(("MKV", "MP4", "WEBM")):
        file_genertor_command = [
            "ffmpeg",
            "-ss", str(ttl),
            "-i", video_file,
            "-vframes", "1",
            out_put_file_name
        ]

        process = await asyncio.create_subprocess_exec(
            *file_genertor_command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()

    if os.path.lexists(out_put_file_name):
        return out_put_file_name
    else:
        return None
def get_width_height(video_file):
    metadata = extractMetadata(createParser(video_file))
    if metadata.has("width") and metadata.has("height"):
        return metadata.get("width"), metadata.get("height")
    else:
        return 1280, 720

async def media_info(saved_file_path):
    process = subprocess.Popen(
        [
            'ffmpeg',
            '-hide_banner',
            '-i',
            saved_file_path
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT
    )
    stdout, _ = process.communicate()
    output = stdout.decode().strip()

    # Extract duration from ffmpeg output
    duration = re.search(r"Duration:\s*(\d*):(\d*):(\d+\.?\d*)[\s\w*$]", output)
    bitrates = re.search(r"bitrate:\s*(\d+)[\s\w*$]", output)

    if duration:
        hours = int(duration.group(1))
        minutes = int(duration.group(2))
        seconds = math.floor(float(duration.group(3)))
        total_seconds = (hours * 60 * 60) + (minutes * 60) + seconds
    else:
        total_seconds = None

    if bitrates:
        bitrate = bitrates.group(1)
    else:
        bitrate = None

    return total_seconds, bitrate
