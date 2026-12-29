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

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def chat_message_points():
    return random.choices([1, 2, 3, 4, 5], weights=[50, 25, 15, 8, 2], k=1)[0]


async def log_chat_configuration(bot: Bot):
    me = await bot.get_me()
    logger.info(
        "Bot started: username=@%s id=%s; configured CHANNEL_ID=%s CHAT_ID=%s",
        me.username, me.id, settings.channel_id, settings.chat_id
    )
    for label, chat_id in (("discussion group", settings.chat_id), ("channel", settings.channel_id)):
        try:
            chat = await bot.get_chat(chat_id)
            logger.info("%s resolved: id=%s type=%s title=%r", label, chat.id, chat.type, chat.title)
            try:
                member = await bot.get_chat_member(chat_id, me.id)
                logger.info("Bot membership in %s: status=%s", label, member.status)
            except Exception:
                logger.exception("Could not check bot membership in %s (id=%s)", label, chat_id)
        except Exception:
            logger.exception("Configured %s ID=%s could not be resolved by Telegram", label, chat_id)


async def main():
    await db.init()
    season = await db.ensure_season()
    logger.info("Active season #%s ends at %s", season["id"], season["ends_at"])

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await log_chat_configuration(bot)

    dp = Dispatcher()
    dp.include_router(router)

    @dp.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
    async def count_chat_activity(message: Message):
        sender_id = message.from_user.id if message.from_user else None
        logger.info(
            "Group message received: chat_id=%s configured_CHAT_ID=%s sender_id=%s",
            message.chat.id, settings.chat_id, sender_id
        )
        if message.chat.id != settings.chat_id:
            logger.warning(
                "Group message ignored: chat_id mismatch (received=%s configured=%s)",
                message.chat.id, settings.chat_id
            )
            return
        if not message.from_user or message.from_user.is_bot:
            logger.info("Group message ignored: sender is missing or is a bot")
            return

        participation_start = await db.ensure_participation_start(message.from_user, message.date)
        if not participation_start or message.date < participation_start:
            logger.info(
                "Group message ignored: message predates participation start; user_id=%s message_date=%s start=%s",
                message.from_user.id, message.date, participation_start
            )
            return

        points = chat_message_points()
        await db.add_points(message.from_user, points, "chat")
        logger.info(
            "Awarded %s chat points to user_id=%s in chat_id=%s",
            points, message.from_user.id, message.chat.id
        )

        # A reply to an auto-forwarded channel post is a channel comment.
        # The source post must have been published after this participant started.
        if (
            message.reply_to_message
            and message.reply_to_message.is_automatic_forward
            and message.reply_to_message.date >= participation_start
        ):
            await db.add_points(message.from_user, 1, "comment")
            logger.info("Awarded 1 comment point to user_id=%s", message.from_user.id)

    @dp.channel_post(F.chat.id == settings.channel_id)
    async def remember_channel_post(message: Message):
        await db.save_channel_post(message.message_id, message.date)
        logger.info(
            "Stored channel post date: message_id=%s date=%s",
            message.message_id, message.date
        )

    @dp.message_reaction()
    async def count_reaction(update: MessageReactionUpdated):
        logger.info(
            "Reaction update received: chat_id=%s configured_CHANNEL_ID=%s message_id=%s",
            update.chat.id, settings.channel_id, update.message_id
        )
        if update.chat.id != settings.channel_id:
            logger.warning(
                "Reaction ignored: channel ID mismatch (received=%s configured=%s)",
                update.chat.id, settings.channel_id
            )
            return
        if update.new_reaction and update.user:
            added = await db.add_reaction_once(update.user, update.message_id)
            logger.info(
                "Reaction processed for user_id=%s message_id=%s added=%s",
                update.user.id, update.message_id, added
            )

    worker = asyncio.create_task(season_worker(bot))
    try:
        allowed_updates = list(set(dp.resolve_used_update_types() + ["message", "message_reaction"]))
        logger.info("Polling started; allowed_updates=%s", allowed_updates)
        await dp.start_polling(bot, allowed_updates=allowed_updates)
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
