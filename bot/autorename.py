import os
import re

# ───────────────────────────────────────
# REGEX
# ───────────────────────────────────────

# Season + Episode (S02E08, S2 - E08, S2 08, 2x08)
SEASON_EP_REGEX = re.compile(
    r"(?:S(?P<season>\d{1,2})\s*[-_. ]*\s*(?:E)?\s*(?P<episode>\d{1,3}))"
    r"|(?P<season2>\d{1,2})x(?P<episode2>\d{1,3})",
    re.IGNORECASE,
)

# Episode only (Erai-raws style: - 01, Episode 01, Ep 01)
EP_ONLY_REGEX = re.compile(
    r"(?:^|[\s\-\[\]])(?:EP?|Episode)?\s*(?P<episode>\d{1,3})(?:$|[\s\]\-])",
    re.IGNORECASE,
)

# Quality
QUALITY_REGEX = re.compile(
    r"(?P<quality>\d{3,4}p|HDRip|BluRay|WEBRip|WEB-DL|HDTV|DVDRip|BRRip)",
    re.IGNORECASE,
)

# Caption override patterns
CAPTION_PATTERNS = [
    r"Season\s*(?P<season>\d+)\s*Episode\s*(?P<episode>\d+)",
    r"S(?P<season>\d{1,2})\s*E(?P<episode>\d{1,3})",
    r"(?P<season>\d{1,2})x(?P<episode>\d{1,3})",
    r"EP[\s\-]*(?P<episode>\d+)",
    r"Episode\s*(?P<episode>\d+)",
]

# Audio / Subtitle detection (FIXED MultiSub)
AUDIO_TEXT_REGEX = re.compile(
    r"\b(dual\s*audio|multi\s*audio)\b", re.IGNORECASE
)

SUBTITLE_TEXT_REGEX = re.compile(
    r"\b(dual\s*sub(?:title)?s?|multi\s*sub(?:title)?s?|multisub)\b",
    re.IGNORECASE,
)

# ───────────────────────────────────────
# CLEAN TITLE
# ───────────────────────────────────────
def clean_title(name: str) -> str:
    name = re.sub(r"\[.*?\]|\(.*?\)", "", name)
    name = re.sub(r"\bS\d{1,2}\s*[-_. ]*\s*(?:E?\d{0,3})\b", "", name, flags=re.I)
    name = re.sub(r"\b\d{1,2}x\d{1,3}\b", "", name, flags=re.I)
    name = re.sub(r"\bE\d{1,3}\b", "", name, flags=re.I)
    name = re.sub(r"\b\d{1,3}\b", "", name)  # remove leftover episode numbers
    name = re.sub(r"\b\d{3,4}p\b", "", name, flags=re.I)

    name = re.sub(
        r"\bHDRip\b|\bBluRay\b|\bWEBRip\b|\bWEB-DL\b|\bHDTV\b|\bDVDRip\b|\bBRRip\b",
        "",
        name,
        flags=re.I,
    )

    name = re.sub(r"\bSub\b|\bDub\b|\bDual\b", "", name, flags=re.I)
    name = re.sub(r"@[\w_]+", "", name)
    name = re.sub(r"[\._\-]+", " ", name)
    name = re.sub(r"\s+", " ", name)

    return name.strip().title()

# ───────────────────────────────────────
# CAPTION EXTRACTION
# ───────────────────────────────────────
def extract_from_caption(caption: str) -> dict:
    if not caption:
        return {}

    for pattern in CAPTION_PATTERNS:
        match = re.search(pattern, caption, re.IGNORECASE)
        if match:
            return {
                k: v.zfill(2)
                for k, v in match.groupdict().items()
                if v
            }
    return {}

# ───────────────────────────────────────
# STREAM TAG DETECTION
# ───────────────────────────────────────
def detect_stream_tags_from_text(*texts: str) -> dict:
    joined_text = " ".join(text for text in texts if text)
    if not joined_text:
        return {}

    data = {}

    # Audio
    audio_match = AUDIO_TEXT_REGEX.search(joined_text)
    if audio_match:
        audio_tag = audio_match.group(1).lower()
        if "dual" in audio_tag:
            data["audio"] = "Dual"
            data["audio_tag"] = "Dual Audio"
        else:
            data["audio"] = "Multi"
            data["audio_tag"] = "Multi Audio"

    # Subtitle
    subtitle_match = SUBTITLE_TEXT_REGEX.search(joined_text)
    if subtitle_match:
        sub_tag = subtitle_match.group(1).lower()
        if "dual" in sub_tag:
            data["subtitle_tag"] = "Dual Sub"
        else:
            data["subtitle_tag"] = "Multi Sub"

    # Combine
    if data.get("audio_tag") and data.get("subtitle_tag"):
        data["stream_tag"] = f'{data["audio_tag"]} {data["subtitle_tag"]}'
    elif data.get("audio_tag"):
        data["stream_tag"] = data["audio_tag"]
    elif data.get("subtitle_tag"):
        data["stream_tag"] = data["subtitle_tag"]

    return data

# ───────────────────────────────────────
# MAIN EXTRACTION
# ───────────────────────────────────────
def extract_with_regex(
    filename: str,
    encoder_resolution: str = None,
    caption: str = None,
    stream_details: dict = None,
) -> dict:

    base = os.path.basename(filename)
    base = base.rsplit(".", 1)[0]
    normalized = base.replace(".", " ")

    data = {
        "title": None,
        "season": None,
        "episode": None,
        "quality": None,
        "audio": None,
        "audio_tag": None,
        "subtitle_tag": None,
        "stream_tag": None,
    }

    # 1) Season + Episode
    m = SEASON_EP_REGEX.search(normalized)
    if m:
        season = m.group("season") or m.group("season2")
        episode = m.group("episode") or m.group("episode2")

        if season:
            data["season"] = season.zfill(2)
        if episode:
            data["episode"] = episode.zfill(2)

    # 2) Episode-only fallback (IMPORTANT FIX)
    if not data["episode"]:
        ep_match = EP_ONLY_REGEX.search(normalized)
        if ep_match:
            data["episode"] = ep_match.group("episode").zfill(2)

    # 3) Caption override (strong)
    caption_data = extract_from_caption(caption)
    if caption_data.get("season"):
        data["season"] = caption_data["season"]
    if caption_data.get("episode"):
        data["episode"] = caption_data["episode"]

    # 4) Quality
    if encoder_resolution:
        if "x" in encoder_resolution:
            data["quality"] = encoder_resolution.split("x")[-1] + "p"
        else:
            data["quality"] = encoder_resolution
    else:
        q = QUALITY_REGEX.search(normalized)
        if q:
            quality = q.group("quality")
            quality = quality.upper().replace("RIP", "Rip")
            data["quality"] = quality

    # 5) Title
    data["title"] = clean_title(normalized)

    # 6) Stream tags
    data.update(detect_stream_tags_from_text(filename, caption or ""))

    # 7) Override from stream_details
    if stream_details:
        for key in ("audio", "audio_tag", "subtitle_tag", "stream_tag"):
            if stream_details.get(key):
                data[key] = stream_details[key]

    return data

# ───────────────────────────────────────
# TEMPLATE APPLY
# ───────────────────────────────────────
def apply_template(template: str, data: dict) -> str:
    result = template

    for key, value in data.items():
        if value and f"{{{key}}}" in result:
            result = result.replace(f"{{{key}}}", value)

    # Remove unused placeholders
    result = re.sub(r"\{[^}]+\}", "", result)

    return re.sub(r"\s+", " ", result).strip()
