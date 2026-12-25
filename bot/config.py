from bot.get_cfg import get_config
class Config(object):
    # You can keep this default
    SESSION_NAME = get_config("SESSION_NAME", "Anime Station")
    # AHCompressBot....
    # sucks Dude
    APP_ID = int(get_config("APP_ID", "38602186"))
    API_HASH = get_config("API_HASH", "530cd365685187e66447abd551e6b368")
    LOG_CHANNEL = get_config("LOG_CHANNEL", "-1003227161523")
    dump_raw = get_config("DUMP_CHANNEL", "-1006054227877")
    DUMP_CHANNEL = int(dump_raw) if dump_raw else None
    MONGO_URI = get_config("MONGO_URI", "mongodb+srv://sanjidatabase1:gVAwPdFxubJXFojI@sanji.mndbd00.mongodb.net/?retryWrites=true&w=majority&appName=Sanji")
    DB_NAME = get_config("DB_NAME", "luffyEnc")

    UPDATES_CHANNEL = get_config("UPDATES_CHANNEL", None) # Without `@` LOL
     # Get these values from my.telegram.org
    AUTH_USERS = set(
        int(x) for x in get_config(
            "AUTH_USERS", "-1003527097205 7354647629 5471126717 1645068158 7441659250 2126852313 8878939486",
            should_prompt=True
        ).split()
    )

# array , simplest method was AUTH_USERS = [] ; AUTH_USERS.append(your telegram id) 🤣
    # array to store the channel ID who are authorized to use the bot
    # dont u fucking remove this id 😤
    TG_BOT_TOKEN = get_config("TG_BOT_TOKEN", "8861497152:AAHyq9ytRxsSWAuV0x0xn_lEmfx4Budmkb8")
    # the download location, where the HTTP Server runs
    DOWNLOAD_LOCATION = get_config("DOWNLOAD_LOCATION", "/app/downloads")
    MAX_FILE_SIZE = 2097152000
    TG_MAX_FILE_SIZE = 2097152000
    FREE_USER_MAX_FILE_SIZE = 2097152000
    # default thumbnail to be used in the videos
    DEF_THUMB_NAIL_VID_S = get_config("DEF_THUMB_NAIL_VID_S", "https://placehold.it/90x90")
    # proxy for accessing youtube-dl in GeoRestricted Areas
    # Get your own proxy from https://github.com/rg3/youtube-dl/issues/1091#issuecomment-230163061
    HTTP_PROXY = get_config("HTTP_PROXY", None)
    # maximum message length in Telegram
    MAX_MESSAGE_LENGTH = 4096
    # add config vars for the display progress
    FINISHED_PROGRESS_STR = get_config("FINISHED_PROGRESS_STR", "▣")
    UN_FINISHED_PROGRESS_STR = get_config("UN_FINISHED_PROGRESS_STR", "▢")
    LOG_FILE_ZZGEVC = get_config("LOG_FILE_ZZGEVC", "Log.txt")
      # because, https://t.me/c/1494623325/5603
    SHOULD_USE_BUTTONS = get_config("SHOULD_USE_BUTTONS", False)
