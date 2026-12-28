import asyncio
import html
import logging

from aiogram import Bot
from config import settings
from db import db

log = logging.getLogger(__name__)


def result_text(result):
    winner = result["winner"]
    if not winner:
        return "👑 <b>КОРОЛЬ ГОРЫ</b>\n\nСезон завершён, но участников с очками нет."

    raw_name = "@" + winner["username"] if winner["username"] else winner["full_name"]
    name = html.escape(raw_name)
    reward = f"{result['reward']:,}".replace(",", " ")
    return (
        "👑 <b>КОРОЛЬ ГОРЫ — ИТОГИ СЕЗОНА</b>\n\n"
        f"🥇 Победитель: <b>{name}</b>\n"
        f"⭐ Очки: <b>{winner['points']}</b>\n"
        f"🎁 Награда: <b>{reward} GOLD</b>\n\n"
        "Для получения награды обратитесь к администрации. "
        "GOLD начисляется вручную в игре."
    )


async def season_worker(bot: Bot):
    while True:
        try:
            # Finalize the season if its deadline has passed. The DB transaction
            # also creates the next season, so scoring can continue immediately.
            result = await db.finish_expired_season()
            if result:
                log.info("Season #%s finished", result["season"]["id"])

            # Publish any finished season not yet announced. Failed sends remain
            # pending and are retried on the next pass.
            target = settings.channel_id or settings.chat_id
            pending = await db.pending_results()
            for season in pending:
                if not target:
                    log.error("Cannot publish season #%s: CHANNEL_ID and CHAT_ID are empty", season["id"])
                    continue
                payload = {
                    "winner": None,
                    "reward": season["reward"],
                }
                if season["winner_id"] is not None:
                    payload["winner"] = {
                        "user_id": season["winner_id"],
                        "username": None,
                        "full_name": season["winner_name"] or str(season["winner_id"]),
                        "points": await _winner_points(season["id"], season["winner_id"]),
                    }
                    if season["winner_name"] and season["winner_name"].startswith("@"):
                        payload["winner"]["username"] = season["winner_name"][1:]
                await bot.send_message(target, result_text(payload))
                await db.mark_result_published(season["id"])
                log.info("Published results for season #%s", season["id"])
        except Exception:
            log.exception("Season worker failed")
        await asyncio.sleep(30)


async def _winner_points(season_id, user_id):
    async with await db.connect() as conn:
        cur = await conn.execute(
            "SELECT points FROM scores WHERE season_id=? AND user_id=?",
            (season_id, user_id),
        )
        row = await cur.fetchone()
        return row["points"] if row else 0
