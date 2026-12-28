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
        [InlineKeyboardButton(text="🏆 Рейтинг",callback_data="leaderboard"),
         InlineKeyboardButton(text="📊 Моя статистика",callback_data="my_stats")],
        [InlineKeyboardButton(text="ℹ️ Правила",callback_data="rules")]
    ])

async def format_leaderboard(season):
    rows = await db.leaderboard(season["id"],10)
    if not rows:
        return "👑 <b>КОРОЛЬ ГОРЫ</b>\n\nПока очков нет. Будь первым!"
    medals = ["🥇","🥈","🥉"]
    lines = ["👑 <b>КОРОЛЬ ГОРЫ — РЕЙТИНГ</b>",""]
    for i,row in enumerate(rows):
        prefix = medals[i] if i < 3 else f"{i+1}."
        lines.append(f"{prefix} {display_name(row)} — <b>{row['points']}</b> очк.")
    lines += ["",f"Завершение: <code>{season['ends_at'][:16].replace('T',' ')} UTC</code>"]
    return "\n".join(lines)

@router.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "👑 <b>КОРОЛЬ ГОРЫ</b>\n\n"
        "Соревнуйся за первое место активностью в канале и его чате. "
        "Пиши сообщения, комментируй публикации и ставь реакции — получай очки!\n\n"
        "Сезон длится 14 дней. Победитель получает случайную награду от 5 000 до 10 000 GOLD. "
        "Награда начисляется администрацией вручную в игре.",
        reply_markup=keyboard())

@router.message(Command("leaderboard"))
async def leaderboard_command(message: Message):
    await message.answer(await format_leaderboard(await db.ensure_season()))

@router.message(Command("me"))
async def me_command(message: Message):
    season = await db.ensure_season()
    score = await db.my_score(season["id"],message.from_user.id)
    if not score:
        await message.answer("Пока у тебя нет очков в этом сезоне.")
        return
    await message.answer(
        f"📊 <b>Твоя статистика</b>\n\nВсего очков: <b>{score['points']}</b>\n"
        f"Сообщений в чате: {score['chat_messages']}\nКомментариев: {score['comments']}\nРеакций: {score['reactions']}")

@router.message(Command("admin"))
async def admin_command(message: Message):
    if message.from_user.id not in settings.admin_ids:
        return
    season = await db.ensure_season()
    await message.answer(
        "⚙️ <b>Панель администратора</b>\n\n"
        f"Сезон: #{season['id']}\nНачало: {season['starts_at']}\nОкончание: {season['ends_at']}\n"
        f"Канал: <code>{settings.channel_id or 'не задан'}</code>\n"
        f"Чат: <code>{settings.chat_id or 'не задан'}</code>\n\n"
        "Новый сезон запускается автоматически после завершения текущего.",
        reply_markup=keyboard())

@router.callback_query(F.data == "leaderboard")
async def leaderboard_callback(call: CallbackQuery):
    season = await db.ensure_season()
    await call.message.edit_text(await format_leaderboard(season),reply_markup=keyboard())
    await call.answer()

@router.callback_query(F.data == "my_stats")
async def my_stats_callback(call: CallbackQuery):
    season = await db.ensure_season()
    score = await db.my_score(season["id"],call.from_user.id)
    if not score:
        text = "Пока у тебя нет очков в этом сезоне."
    else:
        text = (f"📊 <b>Твоя статистика</b>\n\nВсего очков: <b>{score['points']}</b>\n"
                f"Сообщений в чате: {score['chat_messages']}\nКомментариев: {score['comments']}\nРеакций: {score['reactions']}")
    await call.message.edit_text(text,reply_markup=keyboard())
    await call.answer()

@router.callback_query(F.data == "rules")
async def rules_callback(call: CallbackQuery):
    await call.message.edit_text(
        "📜 <b>Правила</b>\n\n"
        "• Каждое сообщение в привязанном чате приносит случайно 1–5 очков.\n"
        "• Комментарий к посту канала дополнительно приносит 1 очко.\n"
        "• Первая реакция на каждый пост приносит 1 очко; повторное снятие/добавление не фармится.\n"
        "• Просмотры не учитываются: Telegram не раскрывает боту список зрителей.\n"
        "• Сезон длится 14 дней. Победитель получает случайно 5 000–10 000 GOLD.",
        reply_markup=keyboard())
    await call.answer()
