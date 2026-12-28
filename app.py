import asyncio
import logging
import random
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType, ParseMode
from aiogram.client.default import DefaultBotProperties
from aiogram.types import Message, MessageReactionUpdated
from config import settings
from db import db
from handlers import router
from scheduler import season_worker

logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")

def chat_message_points():
    return random.choices([1,2,3,4,5],weights=[50,25,15,8,2],k=1)[0]

async def main():
    await db.init()
    season = await db.ensure_season()
    logging.info("Active season #%s ends at %s",season["id"],season["ends_at"])
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    @dp.message(F.chat.type.in_({ChatType.GROUP,ChatType.SUPERGROUP}))
    async def count_chat_activity(message: Message):
        if settings.chat_id and message.chat.id != settings.chat_id:
            return
        if not message.from_user or message.from_user.is_bot:
            return
        await db.add_points(message.from_user,chat_message_points(),"chat")
        # A user's reply to the auto-forwarded channel post is a channel comment.
        if message.reply_to_message and message.reply_to_message.is_automatic_forward:
            await db.add_points(message.from_user,1,"comment")

    @dp.message_reaction()
    async def count_reaction(update: MessageReactionUpdated):
        if settings.channel_id and update.chat.id != settings.channel_id:
            return
        if update.new_reaction and update.user:
            await db.add_reaction_once(update.user,update.message_id)

    worker = asyncio.create_task(season_worker(bot))
    try:
        await dp.start_polling(bot,allowed_updates=list(set(dp.resolve_used_update_types() + ["message_reaction"])))
    finally:
        worker.cancel()
        await asyncio.gather(worker,return_exceptions=True)
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
