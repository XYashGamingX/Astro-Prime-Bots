"""Shared SQLite helpers for the Astro Prime Server List.

Both the Discord bot commands and the FastAPI routes use this module, so they
read and write the same database file (db/serverlist.db).
"""

from __future__ import annotations

import re
import time
from contextlib import asynccontextmanager
from typing import Any

import aiosqlite

DB_PATH = "db/serverlist.db"
SITE_URL = "https://astroprime.xnetsite.xyz"
VOTE_COOLDOWN = 12 * 3600
BUMP_COOLDOWN = 2 * 3600

# Points per action: voting on the website gives the most points.
POINTS_DISCORD_BUMP = 1
POINTS_WEB_BUMP = 3
POINTS_WEB_VOTE = 5

SORT_MAP = {
    "trending": "points DESC, bumped_at DESC, guild_id ASC",
    "bumps": "bumps DESC, bumped_at DESC",
    "votes": "votes DESC, points DESC, bumped_at DESC",
    "new": "created_at DESC",
    "members": "member_count DESC, bumps DESC",
}


async def _connect() -> aiosqlite.Connection:
    db = await aiosqlite.connect(DB_PATH, timeout=30)
    db.row_factory = aiosqlite.Row
    return db


@asynccontextmanager
async def _db():
    db = await _connect()
    try:
        yield db
    finally:
        await db.close()


async def init_db() -> None:
    async with _db() as db:
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS servers (
                guild_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                icon TEXT,
                description TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '',
                invite_url TEXT NOT NULL,
                invite_code TEXT,
                owner_id INTEGER,
                member_count INTEGER NOT NULL DEFAULT 0,
                bumps INTEGER NOT NULL DEFAULT 0,
                votes INTEGER NOT NULL DEFAULT 0,
                points INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                bumped_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS votes (
                guild_id INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                voted_at INTEGER NOT NULL,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS bumps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                bumped_at INTEGER NOT NULL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS reminders (
                guild_id INTEGER NOT NULL,
                user_id TEXT NOT NULL,
                bump INTEGER NOT NULL DEFAULT 0,
                vote INTEGER NOT NULL DEFAULT 0,
                last_bump_cycle INTEGER NOT NULL DEFAULT 0,
                last_vote_cycle INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (guild_id, user_id)
            )
            """
        )
        # Migration for databases created before the points column existed.
        cursor = await db.execute("PRAGMA table_info(servers)")
        cols = {r["name"] for r in await cursor.fetchall()}
        if "points" not in cols:
            await db.execute("ALTER TABLE servers ADD COLUMN points INTEGER NOT NULL DEFAULT 0")
            await db.execute("UPDATE servers SET points = bumps * 3 + votes")
        await db.commit()


def clean_tags(raw: str | None) -> str:
    """Turn free text into up to 5 clean, lowercase tags."""
    if not raw:
        return ""
    parts = [p.strip().lower().lstrip("#") for p in re.split(r"[,\s]+", raw) if p.strip()]
    result: list[str] = []
    for part in parts:
        part = re.sub(r"[^a-z0-9_-]", "", part)[:20]
        if part and part not in result:
            result.append(part)
    return ",".join(result[:5])


def server_to_dict(row: Any) -> dict[str, Any]:
    tags = [t for t in (row["tags"] or "").split(",") if t]
    return {
        "id": str(row["guild_id"]),
        "name": row["name"],
        "icon": row["icon"],
        "description": row["description"],
        "tags": tags,
        "invite_url": row["invite_url"],
        "member_count": row["member_count"],
        "bumps": row["bumps"],
        "votes": row["votes"],
        "points": row["points"],
        "score": row["points"],
        "created_at": row["created_at"],
        "bumped_at": row["bumped_at"],
    }


async def save_server(
    *,
    guild_id: int,
    name: str,
    icon: str | None,
    description: str,
    tags: str,
    invite_url: str,
    invite_code: str | None,
    owner_id: int | None,
    member_count: int,
) -> dict[str, Any]:
    await init_db()
    now = int(time.time())
    tags = clean_tags(tags)
    async with _db() as db:
        await db.execute(
            """
            INSERT INTO servers (
                guild_id, name, icon, description, tags, invite_url, invite_code,
                owner_id, member_count, bumps, votes, created_at, bumped_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                name = excluded.name,
                icon = excluded.icon,
                description = excluded.description,
                tags = excluded.tags,
                invite_url = excluded.invite_url,
                invite_code = excluded.invite_code,
                owner_id = excluded.owner_id,
                member_count = excluded.member_count,
                updated_at = excluded.updated_at
            """,
            (
                guild_id,
                name,
                icon,
                description,
                tags,
                invite_url,
                invite_code,
                owner_id,
                member_count,
                now,
                now,
                now,
            ),
        )
        await db.commit()
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        row = await cursor.fetchone()
        return server_to_dict(row)


async def get_server(guild_id: int) -> dict[str, Any] | None:
    await init_db()
    async with _db() as db:
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        row = await cursor.fetchone()
        return server_to_dict(row) if row else None


async def list_servers(
    *,
    sort: str = "trending",
    search: str = "",
    tag: str = "",
    limit: int = 60,
    offset: int = 0,
) -> dict[str, Any]:
    await init_db()
    order = SORT_MAP.get((sort or "trending").lower(), SORT_MAP["trending"])
    limit = max(1, min(int(limit or 60), 100))
    offset = max(0, int(offset or 0))
    search = (search or "").strip().lower()[:80]
    tag = re.sub(r"[^a-z0-9_-]", "", (tag or "").strip().lower().lstrip("#"))[:20]

    where: list[str] = []
    params: list[Any] = []
    if search:
        where.append("(lower(name) LIKE ? OR lower(description) LIKE ? OR lower(tags) LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])
    if tag:
        where.append("(',' || lower(tags) || ',') LIKE ?")
        params.append(f"%,{tag},%")
    clause = f"WHERE {' AND '.join(where)}" if where else ""

    async with _db() as db:
        cursor = await db.execute(
            f"SELECT * FROM servers {clause} ORDER BY {order} LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        rows = await cursor.fetchall()
        servers = [server_to_dict(r) for r in rows]

        cursor = await db.execute(
            f"SELECT COUNT(*) AS total, COALESCE(SUM(member_count), 0) AS members, "
            f"COALESCE(SUM(votes), 0) AS votes, COALESCE(SUM(bumps), 0) AS bumps "
            f"FROM servers {clause}",
            tuple(params),
        )
        agg = await cursor.fetchone()

        # Tag counts across all listed servers.
        cursor = await db.execute("SELECT tags FROM servers")
        tag_rows = await cursor.fetchall()
        counts: dict[str, int] = {}
        for r in tag_rows:
            for t in (r["tags"] or "").split(","):
                if t:
                    counts[t] = counts.get(t, 0) + 1
        tags = [
            {"name": name, "count": count}
            for name, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        ]

    return {
        "servers": servers,
        "stats": {
            "total_servers": agg["total"] if agg else 0,
            "total_members": agg["members"] if agg else 0,
            "total_votes": agg["votes"] if agg else 0,
            "total_bumps": agg["bumps"] if agg else 0,
        },
        "tags": tags,
    }


async def top_voters(limit: int = 10) -> list[dict[str, Any]]:
    """Users who voted for the most listed servers, most votes first."""
    await init_db()
    limit = max(1, min(int(limit or 10), 25))
    async with _db() as db:
        cursor = await db.execute(
            "SELECT user_id, COUNT(*) AS votes, MAX(voted_at) AS last_voted_at "
            "FROM votes GROUP BY user_id ORDER BY votes DESC, last_voted_at ASC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
    return [
        {
            "user_id": str(r["user_id"]),
            "votes": int(r["votes"] or 0),
            "last_voted_at": int(r["last_voted_at"] or 0),
        }
        for r in rows
        if r["user_id"]
    ]


async def get_reminder(guild_id: int, user_id: str) -> dict[str, int]:
    await init_db()
    async with _db() as db:
        cursor = await db.execute(
            "SELECT bump, vote FROM reminders WHERE guild_id = ? AND user_id = ?",
            (guild_id, str(user_id)),
        )
        row = await cursor.fetchone()
    if not row:
        return {"bump": 0, "vote": 0}
    return {"bump": int(row["bump"] or 0), "vote": int(row["vote"] or 0)}


async def set_reminder(guild_id: int, user_id: str, kind: str, enabled: bool) -> dict[str, int]:
    """Turn a bump or vote DM reminder on or off for one user in one server."""
    if kind not in ("bump", "vote"):
        return await get_reminder(guild_id, user_id)
    await init_db()
    flag = 1 if enabled else 0
    bump_flag = flag if kind == "bump" else 0
    vote_flag = flag if kind == "vote" else 0
    async with _db() as db:
        await db.execute(
            "INSERT INTO reminders (guild_id, user_id, bump, vote) VALUES (?, ?, ?, ?) "
            f"ON CONFLICT(guild_id, user_id) DO UPDATE SET {kind} = excluded.{kind}",
            (guild_id, str(user_id), bump_flag, vote_flag),
        )
        await db.commit()
    return await get_reminder(guild_id, user_id)


async def get_due_reminders(now: int) -> list[dict[str, Any]]:
    """Reminders whose cooldown has ended and that were not sent for this cycle."""
    await init_db()
    due: list[dict[str, Any]] = []
    async with _db() as db:
        cursor = await db.execute(
            """
            SELECT r.guild_id, r.user_id, r.last_bump_cycle, s.name,
                   MAX(b.bumped_at) AS last_bump
            FROM reminders r
            JOIN servers s ON s.guild_id = r.guild_id
            JOIN bumps b ON b.guild_id = r.guild_id
            WHERE r.bump = 1
            GROUP BY r.guild_id, r.user_id
            """
        )
        for row in await cursor.fetchall():
            last_bump = int(row["last_bump"] or 0)
            if (
                last_bump
                and now - last_bump >= BUMP_COOLDOWN
                and int(row["last_bump_cycle"] or 0) < last_bump
            ):
                due.append(
                    {
                        "kind": "bump",
                        "guild_id": int(row["guild_id"]),
                        "user_id": str(row["user_id"]),
                        "cycle": last_bump,
                        "server_name": row["name"],
                    }
                )
        cursor = await db.execute(
            """
            SELECT r.guild_id, r.user_id, r.last_vote_cycle, s.name, v.voted_at
            FROM reminders r
            JOIN servers s ON s.guild_id = r.guild_id
            JOIN votes v ON v.guild_id = r.guild_id AND v.user_id = r.user_id
            WHERE r.vote = 1
            """
        )
        for row in await cursor.fetchall():
            voted_at = int(row["voted_at"] or 0)
            if (
                voted_at
                and now - voted_at >= VOTE_COOLDOWN
                and int(row["last_vote_cycle"] or 0) < voted_at
            ):
                due.append(
                    {
                        "kind": "vote",
                        "guild_id": int(row["guild_id"]),
                        "user_id": str(row["user_id"]),
                        "cycle": voted_at,
                        "server_name": row["name"],
                    }
                )
    return due


async def mark_reminder_sent(guild_id: int, user_id: str, kind: str, cycle: int) -> None:
    if kind not in ("bump", "vote"):
        return
    await init_db()
    column = "last_bump_cycle" if kind == "bump" else "last_vote_cycle"
    async with _db() as db:
        await db.execute(
            f"UPDATE reminders SET {column} = ? WHERE guild_id = ? AND user_id = ?",
            (int(cycle), guild_id, str(user_id)),
        )
        await db.commit()


async def disable_reminder(guild_id: int, user_id: str, kind: str) -> None:
    if kind not in ("bump", "vote"):
        return
    await init_db()
    async with _db() as db:
        await db.execute(
            f"UPDATE reminders SET {kind} = 0 WHERE guild_id = ? AND user_id = ?",
            (guild_id, str(user_id)),
        )
        await db.commit()


async def vote_server(guild_id: int, user_id: str) -> dict[str, Any]:
    await init_db()
    now = int(time.time())
    async with _db() as db:
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        row = await cursor.fetchone()
        if not row:
            return {"ok": False, "error": "not_listed", "remaining": 0}
        # The server owner cannot vote for their own server.
        if row["owner_id"] is not None and str(row["owner_id"]) == str(user_id):
            return {"ok": False, "error": "owner", "remaining": 0}

        cursor = await db.execute(
            "SELECT voted_at FROM votes WHERE guild_id = ? AND user_id = ?",
            (guild_id, str(user_id)),
        )
        vote_row = await cursor.fetchone()
        if vote_row and now - int(vote_row["voted_at"]) < VOTE_COOLDOWN:
            remaining = VOTE_COOLDOWN - (now - int(vote_row["voted_at"]))
            return {"ok": False, "error": "cooldown", "remaining": remaining}

        await db.execute(
            "INSERT INTO votes (guild_id, user_id, voted_at) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id, user_id) DO UPDATE SET voted_at = excluded.voted_at",
            (guild_id, str(user_id), now),
        )
        await db.execute(
            "UPDATE servers SET votes = votes + 1, points = points + ?, updated_at = ? WHERE guild_id = ?",
            (POINTS_WEB_VOTE, now, guild_id),
        )
        await db.commit()
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        updated = await cursor.fetchone()
        return {
            "ok": True,
            "remaining": VOTE_COOLDOWN,
            "points_awarded": POINTS_WEB_VOTE,
            "server": server_to_dict(updated),
        }


async def bump_server(guild_id: int, user_id: str, source: str = "discord") -> dict[str, Any]:
    await init_db()
    now = int(time.time())
    async with _db() as db:
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        row = await cursor.fetchone()
        if not row:
            return {"ok": False, "error": "not_listed", "remaining": 0}

        cursor = await db.execute(
            "SELECT MAX(bumped_at) AS last_bump FROM bumps WHERE guild_id = ?",
            (guild_id,),
        )
        bump_row = await cursor.fetchone()
        last = int(bump_row["last_bump"] or 0) if bump_row else 0
        if last and now - last < BUMP_COOLDOWN:
            remaining = BUMP_COOLDOWN - (now - last)
            return {"ok": False, "error": "cooldown", "remaining": remaining}

        awarded = POINTS_WEB_BUMP if source == "web" else POINTS_DISCORD_BUMP
        await db.execute(
            "INSERT INTO bumps (guild_id, user_id, bumped_at) VALUES (?, ?, ?)",
            (guild_id, str(user_id), now),
        )
        await db.execute(
            "UPDATE servers SET bumps = bumps + 1, points = points + ?, bumped_at = ?, updated_at = ? WHERE guild_id = ?",
            (awarded, now, now, guild_id),
        )
        await db.commit()
        cursor = await db.execute("SELECT * FROM servers WHERE guild_id = ?", (guild_id,))
        updated = await cursor.fetchone()
        return {
            "ok": True,
            "remaining": BUMP_COOLDOWN,
            "points_awarded": awarded,
            "server": server_to_dict(updated),
        }


async def create_unlimited_invite(bot, guild) -> dict[str, Any] | None:
    """Create an invite with no expiry and no use limit for a server."""
    candidates = []
    if getattr(guild, "system_channel", None) is not None:
        candidates.append(guild.system_channel)
    for ch in getattr(guild, "text_channels", []):
        if ch not in candidates:
            candidates.append(ch)
    candidates.sort(key=lambda c: 0 if getattr(c, "name", "").lower() == "general" else 1)
    for channel in candidates:
        try:
            if not channel.permissions_for(guild.me).create_instant_invite:
                continue
        except Exception:
            continue
        try:
            invite = await channel.create_invite(
                max_age=0,
                max_uses=0,
                unique=True,
                reason="Astro Prime Server List invite",
            )
            return {
                "url": invite.url,
                "code": invite.code,
                "channel_id": str(channel.id),
                "channel_name": getattr(channel, "name", ""),
            }
        except Exception:
            continue
    return None


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"
