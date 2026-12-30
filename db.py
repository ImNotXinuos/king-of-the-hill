import os
import random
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
        # Return an unstarted connection. The async context manager starts it
        # exactly once; row_factory is configured after entering the context.
        return aiosqlite.connect(self.path)

    async def init(self):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.executescript("""
            CREATE TABLE IF NOT EXISTS seasons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                winner_id INTEGER,
                winner_name TEXT,
                reward INTEGER,
                published_at TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_season
                ON seasons(status) WHERE status='active';
            CREATE TABLE IF NOT EXISTS members (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL,
                updated_at TEXT NOT NULL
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
                user_id INTEGER NOT NULL,
                message_id INTEGER NOT NULL,
                PRIMARY KEY(season_id,user_id,message_id)
            );
            CREATE TABLE IF NOT EXISTS participation_starts (
                season_id INTEGER NOT NULL REFERENCES seasons(id),
                user_id INTEGER NOT NULL,
                started_at TEXT NOT NULL,
                PRIMARY KEY(season_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS channel_posts (
                message_id INTEGER PRIMARY KEY,
                posted_at TEXT NOT NULL
            );
            """)
            # Upgrade databases created by earlier versions.
            columns = await (await conn.execute("PRAGMA table_info(seasons)")).fetchall()
            if "published_at" not in {row["name"] for row in columns}:
                await conn.execute("ALTER TABLE seasons ADD COLUMN published_at TEXT")
            # Existing participants keep their earned points; from this deployment onward,
            # only posts published after their participation baseline can earn new points.
            season = await self.active_season(conn)
            if season:
                baseline = now_iso()
                await conn.execute(
                    """INSERT OR IGNORE INTO participation_starts(season_id,user_id,started_at)
                       SELECT ?,user_id,? FROM scores
                       WHERE season_id=? AND chat_messages>0""",
                    (season["id"], baseline, season["id"]),
                )
            await conn.commit()

    async def active_season(self, conn):
        cur = await conn.execute(
            "SELECT * FROM seasons WHERE status='active' ORDER BY id DESC LIMIT 1"
        )
        return await cur.fetchone()

    async def ensure_season(self):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            season = await self.active_season(conn)
            if season:
                return season
            start = datetime.now(timezone.utc)
            end = start + timedelta(days=settings.season_days)
            cur = await conn.execute(
                "INSERT INTO seasons(starts_at,ends_at,status) VALUES(?,?,'active')",
                (start.isoformat(), end.isoformat()),
            )
            await conn.commit()
            return await (await conn.execute(
                "SELECT * FROM seasons WHERE id=?", (cur.lastrowid,)
            )).fetchone()

    async def ensure_participation_start(self, user, started_at):
        """Set the participant baseline at their first group message in this season."""
        if user.is_bot:
            return None
        timestamp = started_at.astimezone(timezone.utc).isoformat()
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            season = await self.active_season(conn)
            if not season:
                return None
            await conn.execute(
                "INSERT OR IGNORE INTO participation_starts(season_id,user_id,started_at) VALUES(?,?,?)",
                (season["id"], user.id, timestamp),
            )
            row = await (await conn.execute(
                "SELECT started_at FROM participation_starts WHERE season_id=? AND user_id=?",
                (season["id"], user.id),
            )).fetchone()
            await conn.commit()
            return datetime.fromisoformat(row["started_at"]) if row else None

    async def save_channel_post(self, message_id, posted_at):
        timestamp = posted_at.astimezone(timezone.utc).isoformat()
        async with await self.connect() as conn:
            await conn.execute(
                "INSERT OR REPLACE INTO channel_posts(message_id,posted_at) VALUES(?,?)",
                (message_id, timestamp),
            )
            await conn.commit()

    async def add_points(self, user, points, kind):
        if user.is_bot:
            return False
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            season = await self.active_season(conn)
            if not season or datetime.fromisoformat(season["ends_at"]) <= datetime.now(timezone.utc):
                return False
            await conn.execute(
                """INSERT INTO members VALUES(?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   username=excluded.username,
                   full_name=excluded.full_name,
                   updated_at=excluded.updated_at""",
                (user.id, user.username, user.full_name, now_iso()),
            )
            await conn.execute(
                """INSERT INTO scores(season_id,user_id,points,chat_messages,comments,reactions)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(season_id,user_id) DO UPDATE SET
                   points=points+excluded.points,
                   chat_messages=chat_messages+excluded.chat_messages,
                   comments=comments+excluded.comments,
                   reactions=reactions+excluded.reactions""",
                (
                    season["id"], user.id, points,
                    int(kind == "chat"), int(kind == "comment"), int(kind == "reaction"),
                ),
            )
            await conn.commit()
            return True

    async def add_reaction_once(self, user, message_id):
        if user.is_bot:
            return False
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            season = await self.active_season(conn)
            if not season or datetime.fromisoformat(season["ends_at"]) <= datetime.now(timezone.utc):
                return False
            baseline = await (await conn.execute(
                "SELECT started_at FROM participation_starts WHERE season_id=? AND user_id=?",
                (season["id"], user.id),
            )).fetchone()
            post = await (await conn.execute(
                "SELECT posted_at FROM channel_posts WHERE message_id=?", (message_id,)
            )).fetchone()
            # No points for reactions on posts from before the participant's first chat message.
            if not baseline or not post:
                return False
            if datetime.fromisoformat(post["posted_at"]) <= datetime.fromisoformat(baseline["started_at"]):
                return False
            await conn.execute(
                """INSERT INTO members VALUES(?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET
                   username=excluded.username,
                   full_name=excluded.full_name,
                   updated_at=excluded.updated_at""",
                (user.id, user.username, user.full_name, now_iso()),
            )
            cur = await conn.execute(
                "INSERT OR IGNORE INTO counted_reactions VALUES(?,?,?)",
                (season["id"], user.id, message_id),
            )
            if cur.rowcount == 0:
                return False
            await conn.execute(
                """INSERT INTO scores(season_id,user_id,points,reactions)
                   VALUES(?,?,1,1)
                   ON CONFLICT(season_id,user_id) DO UPDATE SET
                   points=points+1,reactions=reactions+1""",
                (season["id"], user.id),
            )
            await conn.commit()
            return True

    async def reset_points_by_username(self, username):
        """Reset only the total points for a member in the active season."""
        normalized = username.strip().lstrip("@").casefold()
        if not normalized:
            return None
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            season = await self.active_season(conn)
            if not season:
                return None
            member = await (await conn.execute(
                "SELECT user_id,username,full_name FROM members WHERE lower(username)=?",
                (normalized,),
            )).fetchone()
            if not member:
                return None
            cur = await conn.execute(
                "UPDATE scores SET points=0 WHERE season_id=? AND user_id=?",
                (season["id"], member["user_id"]),
            )
            await conn.commit()
            if cur.rowcount == 0:
                return None
            return dict(member)

    async def leaderboard(self, season_id, limit=10):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            cur = await conn.execute(
                """SELECT m.user_id,m.username,m.full_name,s.points,s.chat_messages,
                          s.comments,s.reactions
                   FROM scores s JOIN members m ON m.user_id=s.user_id
                   WHERE s.season_id=?
                   ORDER BY s.points DESC,s.chat_messages DESC,m.user_id ASC LIMIT ?""",
                (season_id, limit),
            )
            return await cur.fetchall()

    async def my_score(self, season_id, user_id):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            cur = await conn.execute(
                """SELECT points,chat_messages,comments,reactions
                   FROM scores WHERE season_id=? AND user_id=?""",
                (season_id, user_id),
            )
            return await cur.fetchone()

    async def finish_expired_season(self):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            # BEGIN IMMEDIATE prevents two workers from finishing the same season.
            await conn.execute("BEGIN IMMEDIATE")
            season = await self.active_season(conn)
            if not season or datetime.fromisoformat(season["ends_at"]) > datetime.now(timezone.utc):
                await conn.commit()
                return None

            cur = await conn.execute(
                """SELECT m.user_id,m.username,m.full_name,s.points
                   FROM scores s JOIN members m ON m.user_id=s.user_id
                   WHERE s.season_id=?
                   ORDER BY s.points DESC,s.chat_messages DESC,m.user_id ASC LIMIT 1""",
                (season["id"],),
            )
            winner = await cur.fetchone()
            reward = random.randint(5000, 10000) if winner else None
            winner_name = ("@" + winner["username"] if winner["username"] else winner["full_name"]) if winner else None

            await conn.execute(
                """UPDATE seasons SET status='finished',winner_id=?,winner_name=?,reward=?
                   WHERE id=? AND status='active'""",
                (winner["user_id"] if winner else None, winner_name, reward, season["id"]),
            )

            # Create the next season in the same transaction. It cannot be lost
            # if publishing the previous season's results temporarily fails.
            start = datetime.now(timezone.utc)
            end = start + timedelta(days=settings.season_days)
            await conn.execute(
                "INSERT INTO seasons(starts_at,ends_at,status) VALUES(?,?,'active')",
                (start.isoformat(), end.isoformat()),
            )
            await conn.commit()
            return {"season": dict(season), "winner": dict(winner) if winner else None, "reward": reward}


    async def season_stats(self, season_id):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            cur = await conn.execute(
                """SELECT COUNT(*) AS participants,
                          COALESCE(SUM(points),0) AS points,
                          COALESCE(SUM(chat_messages),0) AS chat_messages,
                          COALESCE(SUM(comments),0) AS comments,
                          COALESCE(SUM(reactions),0) AS reactions
                   FROM scores WHERE season_id=?""",
                (season_id,),
            )
            return await cur.fetchone()

    async def season_history(self, limit=10):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            cur = await conn.execute(
                """SELECT id,starts_at,ends_at,status,winner_id,winner_name,reward
                   FROM seasons ORDER BY id DESC LIMIT ?""",
                (limit,),
            )
            return await cur.fetchall()

    async def pending_results(self):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            cur = await conn.execute(
                """SELECT * FROM seasons
                   WHERE status='finished' AND published_at IS NULL
                   ORDER BY id ASC"""
            )
            return await cur.fetchall()

    async def mark_result_published(self, season_id):
        async with await self.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA foreign_keys=ON")
            await conn.execute(
                "UPDATE seasons SET published_at=? WHERE id=? AND published_at IS NULL",
                (now_iso(), season_id),
            )
            await conn.commit()


db = Database()
