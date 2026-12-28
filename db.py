import os
from datetime import datetime, timedelta, timezone
import aiosqlite
from config import settings

def now_iso():
    return datetime.now(timezone.utc).isoformat()

class Database:
    def __init__(self):
        self.path = settings.database_path

    async def connect(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        db = await aiosqlite.connect(self.path)
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA foreign_keys=ON")
        return db

    async def init(self):
        async with await self.connect() as db:
            await db.executescript("""
            CREATE TABLE IF NOT EXISTS seasons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                starts_at TEXT NOT NULL, ends_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                winner_id INTEGER, winner_name TEXT, reward INTEGER
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_season
                ON seasons(status) WHERE status='active';
            CREATE TABLE IF NOT EXISTS members (
                user_id INTEGER PRIMARY KEY, username TEXT,
                full_name TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS scores (
                season_id INTEGER NOT NULL REFERENCES seasons(id),
                user_id INTEGER NOT NULL REFERENCES members(user_id),
                points INTEGER NOT NULL DEFAULT 0,
                chat_messages INTEGER NOT NULL DEFAULT 0,
                comments INTEGER NOT NULL DEFAULT 0,
                reactions INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(season_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS counted_reactions (
                season_id INTEGER NOT NULL REFERENCES seasons(id),
                user_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
                PRIMARY KEY(season_id,user_id,message_id)
            );
            """)
            await db.commit()

    async def active_season(self, db):
        cur = await db.execute("SELECT * FROM seasons WHERE status='active' ORDER BY id DESC LIMIT 1")
        return await cur.fetchone()

    async def ensure_season(self):
        async with await self.connect() as db:
            season = await self.active_season(db)
            if season:
                return season
            start = datetime.now(timezone.utc)
            end = start + timedelta(days=settings.season_days)
            cur = await db.execute(
                "INSERT INTO seasons(starts_at,ends_at,status) VALUES(?,?,'active')",
                (start.isoformat(), end.isoformat()))
            await db.commit()
            return await (await db.execute("SELECT * FROM seasons WHERE id=?", (cur.lastrowid,))).fetchone()

    async def start_new_season(self):
        async with await self.connect() as db:
            if await self.active_season(db):
                raise RuntimeError("Сезон уже идёт.")
            start = datetime.now(timezone.utc)
            end = start + timedelta(days=settings.season_days)
            cur = await db.execute(
                "INSERT INTO seasons(starts_at,ends_at,status) VALUES(?,?,'active')",
                (start.isoformat(), end.isoformat()))
            await db.commit()
            return await (await db.execute("SELECT * FROM seasons WHERE id=?", (cur.lastrowid,))).fetchone()

    async def add_points(self, user, points, kind):
        if user.is_bot:
            return False
        async with await self.connect() as db:
            season = await self.active_season(db)
            if not season:
                return False
            await db.execute(
                """INSERT INTO members VALUES(?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,
                   full_name=excluded.full_name,updated_at=excluded.updated_at""",
                (user.id,user.username,user.full_name,now_iso()))
            await db.execute(
                """INSERT INTO scores(season_id,user_id,points,chat_messages,comments,reactions)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(season_id,user_id) DO UPDATE SET
                   points=points+excluded.points,
                   chat_messages=chat_messages+excluded.chat_messages,
                   comments=comments+excluded.comments,
                   reactions=reactions+excluded.reactions""",
                (season["id"],user.id,points,int(kind=="chat"),int(kind=="comment"),int(kind=="reaction")))
            await db.commit()
            return True

    async def add_reaction_once(self, user, message_id):
        if user.is_bot:
            return False
        async with await self.connect() as db:
            season = await self.active_season(db)
            if not season:
                return False
            await db.execute(
                """INSERT INTO members VALUES(?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET username=excluded.username,
                   full_name=excluded.full_name,updated_at=excluded.updated_at""",
                (user.id,user.username,user.full_name,now_iso()))
            cur = await db.execute(
                "INSERT OR IGNORE INTO counted_reactions VALUES(?,?,?)",
                (season["id"],user.id,message_id))
            if cur.rowcount == 0:
                return False
            await db.execute(
                """INSERT INTO scores(season_id,user_id,points,reactions) VALUES(?,?,1,1)
                   ON CONFLICT(season_id,user_id) DO UPDATE SET points=points+1,reactions=reactions+1""",
                (season["id"],user.id))
            await db.commit()
            return True

    async def leaderboard(self, season_id, limit=10):
        async with await self.connect() as db:
            cur = await db.execute(
                """SELECT m.user_id,m.username,m.full_name,s.points,s.chat_messages,s.comments,s.reactions
                   FROM scores s JOIN members m ON m.user_id=s.user_id WHERE s.season_id=?
                   ORDER BY s.points DESC,s.chat_messages DESC,m.user_id ASC LIMIT ?""",
                (season_id,limit))
            return await cur.fetchall()

    async def my_score(self, season_id, user_id):
        async with await self.connect() as db:
            cur = await db.execute(
                "SELECT points,chat_messages,comments,reactions FROM scores WHERE season_id=? AND user_id=?",
                (season_id,user_id))
            return await cur.fetchone()

    async def finish_expired_season(self):
        async with await self.connect() as db:
            season = await self.active_season(db)
            if not season or datetime.fromisoformat(season["ends_at"]) > datetime.now(timezone.utc):
                return None
            cur = await db.execute(
                """SELECT m.user_id,m.username,m.full_name,s.points FROM scores s
                   JOIN members m ON m.user_id=s.user_id WHERE s.season_id=?
                   ORDER BY s.points DESC,s.chat_messages DESC,m.user_id ASC LIMIT 1""",
                (season["id"],))
            winner = await cur.fetchone()
            import random
            reward = random.randint(5000,10000) if winner else None
            winner_name = (winner["username"] or winner["full_name"]) if winner else None
            await db.execute(
                "UPDATE seasons SET status='finished',winner_id=?,winner_name=?,reward=? WHERE id=?",
                (winner["user_id"] if winner else None,winner_name,reward,season["id"]))
            await db.commit()
            return {"season":dict(season),"winner":dict(winner) if winner else None,"reward":reward}

db = Database()
