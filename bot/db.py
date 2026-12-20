from copy import deepcopy
from typing import Any, Dict

from motor.motor_asyncio import AsyncIOMotorClient

from bot.config import Config

# ───────────────────────────────────────
# 🔹 MongoDB Init
# ───────────────────────────────────────
client = AsyncIOMotorClient(Config.MONGO_URI)
db = client[Config.DB_NAME]
users = db.users
authorized_groups = db.authorized_groups

DEFAULT_ENCODER_SETTINGS: Dict[str, str] = {
    "crf": "30",
    "codec": "libx264",
    "resolution": "854x480",
    "preset": "veryfast",
    "audio_bitrate": "40k",
    "audio_codec": "libopus",
}

# ───────────────────────────────────────
# 🔹 Default User Schema (SAFE)
# ───────────────────────────────────────
DEFAULT_USER: Dict[str, Any] = {
    "rename_template": "{title} S{season}E{episode} [{quality}] {audio_tag} {subtitle_tag}",
    "metadata": {
        "title": None,
        "artist": None,
        "author": None,
        "video": None,
        "audio": None,
        "subtitle": None
    },
    "thumbnail_file_id": None,
    "pm_started": False,
    "delivery": {
        "prefer_private": True
    },
    "encoder": deepcopy(DEFAULT_ENCODER_SETTINGS),
}


def merge_defaults(defaults: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = deepcopy(defaults)
    for key, value in current.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    return merged

# ───────────────────────────────────────
# 🔹 Internal Helpers
# ───────────────────────────────────────
async def get_user(user_id: int) -> Dict[str, Any]:
    """
    Always returns a dict
    Never returns None
    """
    user = await users.find_one({"_id": user_id})
    if not user:
        return deepcopy(DEFAULT_USER)
    return merge_defaults(DEFAULT_USER, user)

async def init_user(user_id: int):
    """
    Create user safely if not exists
    """
    if not await users.find_one({"_id": user_id}):
        await users.insert_one({"_id": user_id, **deepcopy(DEFAULT_USER)})

# ───────────────────────────────────────
# 🔹 Rename Template
# ───────────────────────────────────────
async def set_rename_template(user_id: int, template: str):
    await init_user(user_id)
    await users.update_one(
        {"_id": user_id},
        {"$set": {"rename_template": template}}
    )

async def get_rename_template(user_id: int) -> str:
    user = await get_user(user_id)
    return user.get("rename_template", DEFAULT_USER["rename_template"])


async def set_encoder_settings(
    user_id: int,
    crf: str = None,
    codec: str = None,
    resolution: str = None,
    preset: str = None,
    audio_bitrate: str = None,
    audio_codec: str = None,
):
    await init_user(user_id)

    data = {}

    if crf is not None:
        data["encoder.crf"] = crf
    if codec is not None:
        data["encoder.codec"] = codec
    if resolution is not None:
        data["encoder.resolution"] = resolution
    if preset is not None:
        data["encoder.preset"] = preset
    if audio_bitrate is not None:
        data["encoder.audio_bitrate"] = audio_bitrate
    if audio_codec is not None:
        data["encoder.audio_codec"] = audio_codec

    if data:
        await users.update_one({"_id": user_id}, {"$set": data})


async def get_encoder_settings(user_id: int) -> Dict[str, str]:
    user = await get_user(user_id)
    return merge_defaults(DEFAULT_ENCODER_SETTINGS, user.get("encoder", {}))


async def set_delivery_preference(user_id: int, prefer_private: bool):
    await init_user(user_id)
    await users.update_one(
        {"_id": user_id},
        {"$set": {"delivery.prefer_private": prefer_private}}
    )


async def prefers_private_delivery(user_id: int) -> bool:
    user = await get_user(user_id)
    return bool(user.get("delivery", {}).get("prefer_private", True))


async def mark_pm_started(user_id: int):
    await init_user(user_id)
    await users.update_one(
        {"_id": user_id},
        {"$set": {"pm_started": True}}
    )


async def has_started_pm(user_id: int) -> bool:
    user = await get_user(user_id)
    return bool(user.get("pm_started", False))

# ───────────────────────────────────────
# 🔹 Metadata
# ───────────────────────────────────────
async def set_metadata(
    user_id: int,
    title: str = None,
    artist: str = None,
    author: str = None,
    video: str = None,
    audio: str = None,
    subtitle: str = None,
):
    await init_user(user_id)

    data = {}

    if title is not None:
        data["metadata.title"] = title
    if artist is not None:
        data["metadata.artist"] = artist
    if author is not None:
        data["metadata.author"] = author
    if video is not None:
        data["metadata.video"] = video
    if audio is not None:
        data["metadata.audio"] = audio
    if subtitle is not None:
        data["metadata.subtitle"] = subtitle

    if data:
        await users.update_one(
            {"_id": user_id},
            {"$set": data}
        )

async def get_user_metadata(user_id: int) -> dict:
    user = await get_user(user_id)
    return user.get("metadata", {}).copy()

# ───────────────────────────────────────
# 🔹 Thumbnail Handling
# ───────────────────────────────────────
async def set_thumbnail(user_id: int, file_id: str) -> bool:
    await init_user(user_id)
    await users.update_one(
        {"_id": user_id},
        {"$set": {"thumbnail_file_id": file_id}}
    )
    return True

async def get_thumbnail(user_id: int):
    user = await get_user(user_id)
    return user.get("thumbnail_file_id")

async def delete_thumbnail(user_id: int) -> bool:
    await users.update_one(
        {"_id": user_id},
        {"$unset": {"thumbnail_file_id": ""}}
    )
    return True


async def authorize_group(chat_id: int, title: str, authorized_by: int):
    await authorized_groups.update_one(
        {"_id": chat_id},
        {
            "$set": {
                "title": title,
                "authorized_by": authorized_by
            }
        },
        upsert=True,
    )


async def unauthorize_group(chat_id: int) -> bool:
    result = await authorized_groups.delete_one({"_id": chat_id})
    return result.deleted_count > 0


async def is_group_authorized(chat_id: int) -> bool:
    return await authorized_groups.find_one({"_id": chat_id}) is not None
