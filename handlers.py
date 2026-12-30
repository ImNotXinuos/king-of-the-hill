import html

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import settings
from db import db

router = Router()


def display_name(row):
    return html.escape("@" + row["username"] if row["username"] else row["full_name"])


def keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🏆 Рейтинг", callback_data="leaderboard"),
            InlineKeyboardButton(text="📊 Моя статистика", callback_data="my_stats"),
        ],
        [InlineKeyboardButton(text="ℹ️ Правила", callback_data="rules")],
    ])


def admin_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📈 Сводка сезона", callback_data="admin_overview"),
            InlineKeyboardButton(text="🗂 История сезонов", callback_data="admin_history"),
        ],
        [InlineKeyboardButton(text="↩️ В главное меню", callback_data="admin_back")],
    ])


async def format_leaderboard(season):
    rows = await db.leaderboard(season["id"], 10)
    if not rows:
        return "👑 <b>КОРОЛЬ ГОРЫ</b>\n\nПока очков нет. Будь первым!"
    medals = ["🥇", "🥈", "🥉"]
    lines = ["👑 <b>КОРОЛЬ ГОРЫ — РЕЙТИНГ</b>", ""]
    for i, row in enumerate(rows):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {display_name(row)} — <b>{row['points']}</b> очк.")
    lines += ["", f"Завершение: <code>{season['ends_at'][:16].replace('T', ' ')} UTC</code>"]
    return "\n".join(lines)


def is_admin(user_id):
    return user_id in settings.admin_ids


def is_owner(user_id):
    return settings.owner_id != 0 and user_id == settings.owner_id


async def admin_overview_text():
    season = await db.ensure_season()
    stats = await db.season_stats(season["id"])
    return (
        "⚙️ <b>АДМИН-ПАНЕЛЬ</b>\n\n"
        f"👑 Активный сезон: <b>#{season['id']}</b>\n"
        f"🗓 Старт: <code>{season['starts_at'][:16].replace('T', ' ')} UTC</code>\n"
        f"⏳ Финиш: <code>{season['ends_at'][:16].replace('T', ' ')} UTC</code>\n\n"
        f"👥 Участников: <b>{stats['participants']}</b>\n"
        f"⭐ Всего очков: <b>{stats['points']}</b>\n"
        f"💬 Сообщений: <b>{stats['chat_messages']}</b>\n"
        f"🗨 Комментариев: <b>{stats['comments']}</b>\n"
        f"❤️ Реакций: <b>{stats['reactions']}</b>\n\n"
        f"Канал: <code>{settings.channel_id}</code>\n"
        f"Чат: <code>{settings.chat_id}</code>"
    )


async def admin_history_text():
    rows = await db.season_history(10)
    if not rows:
        return "🗂 <b>ИСТОРИЯ СЕЗОНОВ</b>\n\nИстория пока пуста."
    lines = ["🗂 <b>ИСТОРИЯ СЕЗОНОВ</b>", ""]
    for row in rows:
        if row["status"] == "active":
            lines.append(f"🟢 <b>Сезон #{row['id']}</b> — идёт")
        else:
            winner = html.escape(row["winner_name"] or "нет победителя")
            reward = f"{row['reward']:,}".replace(",", " ") if row["reward"] else "—"
            lines.append(
                f"🏁 <b>Сезон #{row['id']}</b>\n"
                f"Победитель: {winner}\n"
                f"Награда: <b>{reward} GOLD</b>"
            )
    return "\n\n".join(lines)


@router.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "👑 <b>КОРОЛЬ ГОРЫ</b>\n\n"
        "Соревнуйся за первое место активностью в канале и его чате. "
        "Пиши сообщения, комментируй публикации и ставь реакции — получай очки!\n\n"
        "Сезон длится 14 дней. Победитель получает случайную награду от 5 000 до 10 000 GOLD. "
        "Награда начисляется администрацией вручную в игре.",
        reply_markup=keyboard(),
    )


@router.message(Command("leaderboard"))
async def leaderboard_command(message: Message):
    await message.answer(await format_leaderboard(await db.ensure_season()))


@router.message(Command("me"))
async def me_command(message: Message):
    if not message.from_user:
        return
    season = await db.ensure_season()
    score = await db.my_score(season["id"], message.from_user.id)
    if not score:
        await message.answer("Пока у тебя нет очков в этом сезоне.")
        return
    await message.answer(
        f"📊 <b>ТВОЯ СТАТИСТИКА</b>\n\n"
        f"⭐ Всего очков: <b>{score['points']}</b>\n"
        f"💬 Сообщений в чате: {score['chat_messages']}\n"
        f"🗨 Комментариев: {score['comments']}\n"
        f"❤️ Реакций: {score['reactions']}"
    )


@router.message(Command("resetpoints"))
async def reset_points_command(message: Message):
    if not message.from_user or not is_owner(message.from_user.id):
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].strip().startswith("@"):
        await message.answer("Использование: <code>/resetpoints @username</code>")
        return
    username = parts[1].strip().split()[0]
    member = await db.reset_points_by_username(username)
    if not member:
        await message.answer(
            f"Не нашёл участника {html.escape(username)} с очками в активном сезоне."
        )
        return
    display = html.escape("@" + member["username"] if member["username"] else member["full_name"])
    await message.answer(f"✅ Очки участника {display} обнулены.")

@router.message(Command("admin"))
async def admin_command(message: Message):
    if not message.from_user or not is_admin(message.from_user.id):
        return
    await message.answer(await admin_overview_text(), reply_markup=admin_keyboard())


@router.callback_query(F.data == "leaderboard")
async def leaderboard_callback(call: CallbackQuery):
    season = await db.ensure_season()
    await call.message.edit_text(await format_leaderboard(season), reply_markup=keyboard())
    await call.answer()


@router.callback_query(F.data == "my_stats")
async def my_stats_callback(call: CallbackQuery):
    season = await db.ensure_season()
    score = await db.my_score(season["id"], call.from_user.id)
    if not score:
        text = "Пока у тебя нет очков в этом сезоне."
    else:
        text = (
            f"📊 <b>ТВОЯ СТАТИСТИКА</b>\n\n"
            f"⭐ Всего очков: <b>{score['points']}</b>\n"
            f"💬 Сообщений в чате: {score['chat_messages']}\n"
            f"🗨 Комментариев: {score['comments']}\n"
            f"❤️ Реакций: {score['reactions']}"
        )
    await call.message.edit_text(text, reply_markup=keyboard())
    await call.answer()


@router.callback_query(F.data == "rules")
async def rules_callback(call: CallbackQuery):
    await call.message.edit_text(
        "📜 <b>ПРАВИЛА</b>\n\n"
        "• Каждое сообщение в привязанном чате приносит случайно 1–5 очков.\n"
        "• Участие начинается с первого сообщения в чате: публикации канала, комментарии и реакции на посты, вышедшие раньше, не приносят очков.\n"
        "• Комментарий к более позднему посту канала дополнительно приносит 1 очко.\n"
        "• Первая реакция на пост, опубликованный после начала участия, приносит 1 очко; повторное снятие/добавление не фармится.\n"
        "• Просмотры не учитываются: Telegram не раскрывает боту список зрителей.\n"
        "• Сезон длится 14 дней. Победитель получает случайно 5 000–10 000 GOLD.",
        reply_markup=keyboard(),
    )
    await call.answer()


@router.callback_query(F.data.in_({"admin_overview", "admin_history", "admin_back"}))
async def admin_navigation(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        await call.answer("Нет доступа.", show_alert=True)
        return
    if call.data == "admin_history":
        text = await admin_history_text()
    else:
        text = await admin_overview_text()
    markup = admin_keyboard() if call.data != "admin_back" else keyboard()
    await call.message.edit_text(text, reply_markup=markup)
    await call.answer()
