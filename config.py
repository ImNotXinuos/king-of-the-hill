import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _ids(value: str) -> set[int]:
    return {int(part.strip()) for part in value.split(",") if part.strip()}

@dataclass(frozen=True)
class Settings:
    bot_token: str = os.getenv("BOT_TOKEN", "")
    admin_ids: set[int] = None
    owner_id: int = 0
    channel_id: int = int(os.getenv("CHANNEL_ID", "0"))
    chat_id: int = int(os.getenv("CHAT_ID", "0"))
    database_path: str = os.getenv("DATABASE_PATH", "data/king_of_the_hill.sqlite3")
    season_days: int = int(os.getenv("SEASON_DAYS", "14"))

admin_ids = _ids(os.getenv("ADMIN_IDS", ""))
owner_id = int(os.getenv("OWNER_ID", "0")) or (next(iter(admin_ids)) if len(admin_ids) == 1 else 0)
settings = Settings(admin_ids=admin_ids, owner_id=owner_id)
if not settings.bot_token:
    raise RuntimeError("BOT_TOKEN is missing. Configure environment variables.")
if not settings.channel_id:
    raise RuntimeError("CHANNEL_ID is missing. Set the channel numeric ID.")
if not settings.chat_id:
    raise RuntimeError("CHAT_ID is missing. Set the linked discussion group numeric ID.")
if settings.season_days < 1:
    raise RuntimeError("SEASON_DAYS must be at least 1.")
