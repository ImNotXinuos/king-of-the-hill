# 👑 King of the Hill

Telegram activity competition bot for one channel and its linked discussion group.

## Mechanics
- Every new message in the configured group earns random 1–5 points.
- A participant's activity starts with their first message in the group. Channel posts published before or at the same timestamp as that message, comments on those older posts, and reactions to them do not earn that participant points.
- Probability: 1 point 50%, 2 points 25%, 3 points 15%, 4 points 8%, 5 points 2%.
- A message automatically forwarded from a channel post to the discussion group earns +1 extra comment point.
- A user's first reaction to each channel post per season earns +1 point. Removing/re-adding cannot farm points.
- Seasons last 14 days. The winner and random 5,000–10,000 GOLD reward are published automatically. A new season starts immediately after rollover; failed result announcements remain queued and are retried.
- GOLD is not transferred by this bot; the administrator credits it manually in the game.
- Commands: /start, /leaderboard, /me, /admin. The bot owner can use /resetpoints @username to reset a participant's total points in the active season.

## Telegram limitations
Telegram Bot API does not expose a list of individual viewers of a channel post, so per-user views cannot be awarded. Reaction updates are only available after the bot is configured; old reactions cannot be reconstructed.

## Setup
1. Create a bot with @BotFather.
2. Copy .env.example to .env and configure BOT_TOKEN, ADMIN_IDS, OWNER_ID (or leave it blank when ADMIN_IDS contains exactly one ID), CHANNEL_ID and CHAT_ID. Both numeric chat IDs are required; the bot will refuse to start if either is missing.
3. Add the bot as an administrator of the channel so Telegram sends it reaction updates.
4. Add the bot to the linked discussion group. Disable privacy mode in @BotFather or make it a group administrator so it receives all group messages.
5. Install dependencies with pip install -r requirements.txt and run python app.py.
6. Persist the data directory on the host. Do not use ephemeral storage for the SQLite database.

## BotHost
Create a Python worker/service, set environment variables from .env.example in BotHost settings, and use python app.py as the start command. Never commit the real bot token.
