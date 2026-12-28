import asyncio
import logging
from aiogram import Bot
from config import settings
from db import db

log = logging.getLogger(__name__)

async def season_worker(bot: Bot):
    while True:
        try:
            result = await db.finish_expired_season()
            if result:
                winner = result["winner"]
                if winner:
                    name = "@" + winner["username"] if winner["username"] else winner["full_name"]
                    message = (
                        "👑 <b>КОРОЛЬ ГОРЫ — ИТОГИ СЕЗОНА</b>\n\n"
                        f"🥇 Победитель: <b>{name}</b>\n⭐ Очки: <b>{winner['points']}</b>\n"
                        f"🎁 Награда: <b>{result['reward']:,} GOLD</b>\n\n"
                        "Для получения награды обратитесь к администрации. GOLD начисляется вручную в игре."
                    ).replace(",", " ")
                else:
                    message = "👑 <b>КОРОЛЬ ГОРЫ</b>\n\nСезон завершён, но участников с очками нет."
                target = settings.channel_id or settings.chat_id
                if target:
                    await bot.send_message(target,message)
                await db.start_new_season()
                log.info("Season finished; next season started")
        except Exception:
            log.exception("Season worker failed")
        await asyncio.sleep(30)
