from fastapi import APIRouter, Depends, HTTPException
from api.dependencies import get_bot, run_on_bot_loop
from api.schemas import AdminStats, AdminNodeStatus, AdminConfig, AdminConfigUpdate
from typing import TYPE_CHECKING, List
import os
import asyncio
import aiosqlite

if TYPE_CHECKING:
    from core.astroprime import astroprime

router = APIRouter()

CONFIG_DB = "db/admin_config.db"

async def init_db():
    async with aiosqlite.connect(CONFIG_DB) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT)")
        # Default values
        await db.execute("INSERT OR IGNORE INTO config (key, value) VALUES ('maintenance_mode', 'false')")
        await db.execute("INSERT OR IGNORE INTO config (key, value) VALUES ('global_notification', '')")
        await db.commit()

import psutil
import time

@router.get("/stats", response_model=AdminStats)
async def get_admin_stats(bot: "astroprime" = Depends(get_bot)):
    # Calculate DB size and shard info
    total_size: float = 0.0
    db_count = 0
    db_dir = "db"
    if os.path.exists(db_dir):
        for f in os.listdir(db_dir):
            if f.endswith(".db"):
                total_size += float(os.path.getsize(os.path.join(db_dir, f)))
                db_count += 1
    
    mb_size = total_size / (1024 * 1024)
    db_size_str = f"{mb_size:.2f} MB"
    if mb_size > 1024:
        db_size_str = f"{(mb_size / 1024):.2f} GB"

    # System Metrics
    process = psutil.Process(os.getpid())
    # Use a non-blocking interval check or global state for CPU
    cpu_usage = psutil.cpu_percent() 
    ram_raw = process.memory_info().rss
    ram_mb = ram_raw / (1024 * 1024)
    
    total_commands = len(bot.commands)
    loaded_cogs = len(bot.cogs or {})

    # Node Healths
    nodes = [
        AdminNodeStatus(
            name="Primary API Cluster", 
            status="Healthy", 
            load=f"CPU: {cpu_usage}% | RAM: {ram_mb:.1f}MB", 
            icon="Globe"
        ),
        AdminNodeStatus(
            name="Database Shards", 
            status="Healthy" if db_count > 0 else "Warning", 
            load=f"{db_count} SQLite DBs | {db_size_str}", 
            icon="Database"
        ),
        AdminNodeStatus(
            name="Bot Microservices", 
            status="Healthy" if bot.is_ready() else "Booting", 
            load=f"{loaded_cogs} Modules", 
            icon="Cpu"
        ),
        AdminNodeStatus(
            name="Auth Sockets", 
            status="Healthy", 
            load=f"Shard: {bot.shard_count} | Latency: {round(bot.latency * 1000)}ms", 
            icon="Lock"
        )
    ]

    total_members = sum(g.member_count or 0 for g in bot.guilds)

    return AdminStats(
        total_users=str(total_members),
        active_servers=str(len(bot.guilds)),
        api_latency=f"{round(bot.latency * 1000, 2)}ms",
        db_size=db_size_str,
        nodes=nodes
    )

@router.get("/config", response_model=AdminConfig)
async def get_admin_config():
    await init_db()
    async with aiosqlite.connect(CONFIG_DB) as db:
        async with db.execute("SELECT value FROM config WHERE key = 'maintenance_mode'") as cursor:
            mm = await cursor.fetchone()
        async with db.execute("SELECT value FROM config WHERE key = 'global_notification'") as cursor:
            gn = await cursor.fetchone()
            
    return AdminConfig(
        maintenance_mode=mm[0].lower() == 'true' if mm else False,
        global_notification=gn[0] if gn else None
    )

@router.patch("/config")
async def patch_admin_config(data: AdminConfigUpdate):
    await init_db()
    async with aiosqlite.connect(CONFIG_DB) as db:
        if data.maintenance_mode is not None:
            await db.execute("UPDATE config SET value = ? WHERE key = 'maintenance_mode'", (str(data.maintenance_mode).lower(),))
        if data.global_notification is not None:
            await db.execute("UPDATE config SET value = ? WHERE key = 'global_notification'", (data.global_notification,))
        await db.commit()
    return {"status": "success"}


# ---------------------------------------------------------------------------
# Premium keys — free no-prefix keys.
# The owner makes a key in the dashboard, sets the time, and gives it out.
# One key works for one user. A redeemed key writes the no-prefix expiry into
# the same table the bot already reads (db/np.db), so no other code changes.
# ---------------------------------------------------------------------------

import secrets
import discord
from datetime import datetime, timedelta
from typing import Optional
from pydantic import BaseModel

KEYS_DB = "db/keys.db"
NP_DB = "db/np.db"
WEBSITE_URL = os.environ.get("WEBSITE_URL", "https://astroprime.xnetsite.xyz").rstrip("/")
PREMIUM_URL = f"{WEBSITE_URL}/dashboard/premium"
OWNER_DASHBOARD_ID = 1536715008220856350
OWNER_DISCORD_ID = 553460130558246912
KEY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
NO_PREFIX_GUILD_ID = 1401125905677553716
NO_PREFIX_ROLE_ID = 1401134167873290311
NO_PREFIX_LOG_CHANNEL_ID = 1396794297386532978
# Owner server and the Premium role. The bot finds the user in this server
# and gives this role when the user gets Premium.
PREMIUM_ROLE_GUILD_ID = 1537735361852346378
PREMIUM_ROLE_ID = 1583316257820774500


class KeyCreate(BaseModel):
    duration_minutes: Optional[int] = None  # None = lifetime
    count: int = 1
    note: Optional[str] = None


class KeyRedeem(BaseModel):
    key: str
    user_id: int


def _new_key() -> str:
    groups = ["".join(secrets.choice(KEY_ALPHABET) for _ in range(4)) for _ in range(3)]
    return "AP-" + "-".join(groups)


async def init_keys_db():
    async with aiosqlite.connect(KEYS_DB) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS premium_keys (
                key TEXT PRIMARY KEY,
                duration_minutes INTEGER,
                note TEXT,
                created_at TEXT NOT NULL,
                used_by INTEGER,
                used_at TEXT
            )
            """
        )
        await db.commit()


async def init_np_db():
    async with aiosqlite.connect(NP_DB) as db:
        await db.execute("CREATE TABLE IF NOT EXISTS np (id INTEGER PRIMARY KEY)")
        async with db.execute("PRAGMA table_info(np)") as cursor:
            cols = [row[1] for row in await cursor.fetchall()]
        if "expiry_time" not in cols:
            await db.execute("ALTER TABLE np ADD COLUMN expiry_time TEXT NULL")
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS server_premium (
                guild_id INTEGER PRIMARY KEY,
                owner_id INTEGER NOT NULL,
                expiry_time TEXT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        # Owners have Premium by default. A row here means an owner used
        # "Remove Premium" on their own account, so Premium stays off.
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS premium_removed (
                user_id INTEGER PRIMARY KEY,
                removed_at TEXT NOT NULL
            )
            """
        )
        await db.commit()


def _is_owner_user(user_id: int) -> bool:
    return int(user_id) in (OWNER_DASHBOARD_ID, OWNER_DISCORD_ID)


async def _discord_user(bot: "astroprime", user_id: int):
    user = bot.get_user(int(user_id))
    if user is None:
        try:
            user = await run_on_bot_loop(bot, lambda: bot.fetch_user(int(user_id)))
        except Exception:
            user = None
    return user


async def _send_dm(bot: "astroprime", user_id: int, content: str) -> bool:
    user = await _discord_user(bot, user_id)
    if user is None:
        print(f"[premium] DM failed for {user_id}: user not found")
        return False
    try:
        await run_on_bot_loop(bot, lambda: user.send(content))
        return True
    except Exception as exc:
        print(f"[premium] DM failed for {user_id}: {type(exc).__name__}: {exc}")
        return False


async def _get_guild_member(bot, guild, user_id: int):
    member = guild.get_member(int(user_id))
    if member is None:
        try:
            member = await run_on_bot_loop(bot, lambda: guild.fetch_member(int(user_id)))
        except Exception:
            member = None
    return member


async def _get_guild(bot, guild_id: int):
    guild = bot.get_guild(int(guild_id))
    if guild is None:
        try:
            guild = await run_on_bot_loop(bot, lambda: bot.fetch_guild(int(guild_id)))
        except Exception:
            guild = None
    return guild


async def _add_role_in_guild(bot, guild_id: int, role_id: int, user_id: int, reason: str) -> bool:
    """Give one role to a user, fetching the guild, member and role when needed."""
    try:
        guild = await _get_guild(bot, guild_id)
        if guild is None:
            print(f"[premium] role guild {guild_id} not found")
            return False
        member = await _get_guild_member(bot, guild, user_id)
        if member is None:
            print(f"[premium] user {user_id} not found in guild {guild_id}")
            return False
        role = guild.get_role(role_id)
        if role is None:
            try:
                role = await run_on_bot_loop(bot, lambda: guild.fetch_role(role_id))
            except Exception:
                role = None
        if role is None:
            print(f"[premium] role {role_id} not found in guild {guild_id}")
            return False
        if role in member.roles:
            return True
        await run_on_bot_loop(bot, lambda: member.add_roles(role, reason=reason))
        return True
    except Exception as exc:
        print(f"[premium] role add failed for {user_id}: {type(exc).__name__}: {exc}")
        return False


async def _remove_role_in_guild(bot, guild_id: int, role_id: int, user_id: int, reason: str) -> bool:
    """Remove one role from a user, fetching the guild, member and role when needed."""
    try:
        guild = await _get_guild(bot, guild_id)
        if guild is None:
            print(f"[premium] role guild {guild_id} not found")
            return False
        member = await _get_guild_member(bot, guild, user_id)
        if member is None:
            return False
        role = guild.get_role(role_id)
        if role is None:
            try:
                role = await run_on_bot_loop(bot, lambda: guild.fetch_role(role_id))
            except Exception:
                role = None
        if role is None or role not in member.roles:
            return True
        await run_on_bot_loop(bot, lambda: member.remove_roles(role, reason=reason))
        return True
    except Exception as exc:
        print(f"[premium] role remove failed for {user_id}: {type(exc).__name__}: {exc}")
        return False


async def _give_premium_role(bot, user_id: int) -> bool:
    """Find the user in the owner server and give the Premium role."""
    return await _add_role_in_guild(
        bot, PREMIUM_ROLE_GUILD_ID, PREMIUM_ROLE_ID, user_id, "Premium activated"
    )


async def _remove_premium_role(bot, user_id: int) -> bool:
    """Remove the Premium role in the owner server."""
    return await _remove_role_in_guild(
        bot, PREMIUM_ROLE_GUILD_ID, PREMIUM_ROLE_ID, user_id, "Premium removed"
    )


async def _active_np_premium(user_id: int):
    """Return (active, expiry_time) from db/np.db. Owners have Premium by default."""
    await init_np_db()
    now = datetime.utcnow().isoformat()
    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT expiry_time FROM np WHERE id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
        removed = False
        if _is_owner_user(user_id):
            async with db.execute(
                "SELECT 1 FROM premium_removed WHERE user_id = ?", (user_id,)
            ) as cursor:
                removed = await cursor.fetchone() is not None
    if row is not None:
        expiry = row[0]
        if expiry is None or expiry > now:
            return True, expiry
    if _is_owner_user(user_id) and not removed:
        return True, None
    return False, (row[0] if row is not None else None)


@router.get("/keys", summary="List premium keys")
async def list_keys():
    await init_keys_db()
    async with aiosqlite.connect(KEYS_DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT key, duration_minutes, note, created_at, used_by, used_at FROM premium_keys ORDER BY created_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
    out = []
    for row in rows:
        item = dict(row)
        if item.get("used_by") is not None:
            item["used_by"] = str(item["used_by"])
        out.append(item)
    return out


@router.post("/keys", summary="Create premium keys")
async def create_keys(data: KeyCreate):
    await init_keys_db()
    count = max(1, min(int(data.count or 1), 25))
    created_at = datetime.utcnow().isoformat()
    created = []
    async with aiosqlite.connect(KEYS_DB) as db:
        for _ in range(count):
            key = _new_key()
            while True:
                async with db.execute("SELECT 1 FROM premium_keys WHERE key = ?", (key,)) as cursor:
                    if not await cursor.fetchone():
                        break
                key = _new_key()
            await db.execute(
                "INSERT INTO premium_keys (key, duration_minutes, note, created_at) VALUES (?, ?, ?, ?)",
                (key, data.duration_minutes, data.note, created_at),
            )
            created.append(
                {
                    "key": key,
                    "duration_minutes": data.duration_minutes,
                    "note": data.note,
                    "created_at": created_at,
                    "used_by": None,
                    "used_at": None,
                }
            )
        await db.commit()
    await add_log(
        "key_create",
        f"Created {count} key(s), time: {_duration_text(data.duration_minutes)}"
        + (f", note: {data.note}" if data.note else ""),
        actor="dashboard",
    )
    return {"keys": created}


@router.delete("/keys/{key}", summary="Delete a premium key")
async def delete_key(key: str):
    await init_keys_db()
    clean = key.strip().upper()
    async with aiosqlite.connect(KEYS_DB) as db:
        async with db.execute("SELECT 1 FROM premium_keys WHERE key = ?", (clean,)) as cursor:
            if not await cursor.fetchone():
                raise HTTPException(status_code=404, detail="Key not found")
        await db.execute("DELETE FROM premium_keys WHERE key = ?", (clean,))
        await db.commit()
    await add_log("key_delete", f"Removed key {clean}", actor="dashboard")
    return {"status": "deleted", "key": clean}


@router.post("/keys/redeem", summary="Redeem a premium key for one user")
async def redeem_key(data: KeyRedeem, bot: "astroprime" = Depends(get_bot)):
    clean = data.key.strip().upper()
    await init_keys_db()
    await init_np_db()

    async with aiosqlite.connect(KEYS_DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM premium_keys WHERE key = ?", (clean,)) as cursor:
            row = await cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Key not found")
        if row["used_by"]:
            raise HTTPException(status_code=409, detail="This key is already used")

        already_active, _ = await _active_np_premium(data.user_id)
        if already_active:
            raise HTTPException(
                status_code=409,
                detail="You already have premium. This key cannot be redeemed.",
            )

        now = datetime.utcnow()
        duration = row["duration_minutes"]
        new_expiry = None if duration is None else (now + timedelta(minutes=int(duration))).isoformat()

        async with aiosqlite.connect(NP_DB) as np_db:
            async with np_db.execute("SELECT expiry_time FROM np WHERE id = ?", (data.user_id,)) as cursor:
                current = await cursor.fetchone()
            if current is None:
                final_expiry = new_expiry
                await np_db.execute(
                    "INSERT INTO np (id, expiry_time) VALUES (?, ?)",
                    (data.user_id, final_expiry),
                )
            else:
                existing = current[0]
                if existing is None or new_expiry is None:
                    final_expiry = None  # already, or now, lifetime
                elif existing > new_expiry:
                    final_expiry = existing
                else:
                    final_expiry = new_expiry
                await np_db.execute(
                    "UPDATE np SET expiry_time = ? WHERE id = ?",
                    (final_expiry, data.user_id),
                )
            # Keep the chosen server active when premium is renewed.
            await np_db.execute(
                "UPDATE server_premium SET expiry_time = ? WHERE owner_id = ?",
                (final_expiry, data.user_id),
            )
            # A redeemed key turns Premium back on for an owner who removed it.
            await np_db.execute("DELETE FROM premium_removed WHERE user_id = ?", (data.user_id,))
            await np_db.commit()

        await db.execute(
            "UPDATE premium_keys SET used_by = ?, used_at = ? WHERE key = ?",
            (data.user_id, now.isoformat(), clean),
        )
        await db.commit()

    # Give the no-prefix role in the support server and the Premium role in the owner server.
    await _add_role_in_guild(
        bot, NO_PREFIX_GUILD_ID, NO_PREFIX_ROLE_ID, data.user_id, "No-prefix key redeemed"
    )
    await _give_premium_role(bot, data.user_id)

    # Best effort: tell the log channel who redeemed the key and when it ends.
    try:
        log_channel = bot.get_channel(NO_PREFIX_LOG_CHANNEL_ID)
        if log_channel:
            user = bot.get_user(data.user_id)
            if user is None:
                try:
                    user = await run_on_bot_loop(bot, lambda: bot.fetch_user(data.user_id))
                except Exception:
                    user = None

            if final_expiry is None:
                ends_text = "Lifetime"
            else:
                ends_dt = datetime.fromisoformat(final_expiry)
                ends_text = f"<t:{int(ends_dt.timestamp())}:F> (<t:{int(ends_dt.timestamp())}:R>)"

            embed = discord.Embed(title="No Prefix Key Redeemed", color=0x7C3AED)
            if user:
                embed.add_field(name="User", value=f"{user.mention}\n`{user}`", inline=False)
            embed.add_field(name="User ID", value=f"`{data.user_id}`", inline=True)
            embed.add_field(name="Key", value=f"`{clean}`", inline=True)
            embed.add_field(name="Time", value=ends_text, inline=False)
            embed.set_footer(text="Premium key redeemed from the dashboard")
            if user and user.display_avatar:
                embed.set_thumbnail(url=user.display_avatar.url)
            await run_on_bot_loop(bot, lambda: log_channel.send(embed=embed))
    except Exception:
        pass

    await _send_dm(
        bot,
        data.user_id,
        "You got Premium!\n\n"
        f"Check it here: {PREMIUM_URL}\n"
        "You can use Premium in every server. "
        "You can also pick one server you own to give Premium to all members there.",
    )

    await add_log(
        "key_redeem",
        f"Key {clean} used. Time: {'Lifetime' if final_expiry is None else final_expiry}",
        user_id=data.user_id,
        actor="dashboard",
    )

    return {
        "status": "ok",
        "key": clean,
        "user_id": data.user_id,
        "expiry_time": final_expiry,
        "lifetime": final_expiry is None,
    }


@router.get("/keys/status", summary="Premium status for one user")
async def key_status(user_id: int):
    await init_np_db()
    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT expiry_time FROM np WHERE id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
        removed = False
        if _is_owner_user(user_id):
            async with db.execute(
                "SELECT 1 FROM premium_removed WHERE user_id = ?", (user_id,)
            ) as cursor:
                removed = await cursor.fetchone() is not None
    if row is None:
        if _is_owner_user(user_id) and not removed:
            return {"active": True, "expiry_time": None, "lifetime": True}
        return {"active": False, "expiry_time": None, "lifetime": False}
    expiry = row[0]
    if expiry is None:
        return {"active": True, "expiry_time": None, "lifetime": True}
    return {
        "active": expiry > datetime.utcnow().isoformat(),
        "expiry_time": expiry,
        "lifetime": False,
    }


# ---------------------------------------------------------------------------
# Website logs — every key action is written here and shown in the dashboard.
# ---------------------------------------------------------------------------

LOGS_DB = "db/logs.db"


def _duration_text(minutes) -> str:
    if minutes is None:
        return "Lifetime"
    total = int(minutes)
    days, rem = divmod(total, 1440)
    hours, mins = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins:
        parts.append(f"{mins}m")
    return " ".join(parts) or "0m"


async def init_logs_db():
    async with aiosqlite.connect(LOGS_DB) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                action TEXT NOT NULL,
                message TEXT NOT NULL,
                user_id INTEGER,
                actor TEXT
            )
            """
        )
        await db.commit()


async def add_log(action: str, message: str, user_id=None, actor=None):
    try:
        await init_logs_db()
        async with aiosqlite.connect(LOGS_DB) as db:
            await db.execute(
                "INSERT INTO logs (created_at, action, message, user_id, actor) VALUES (?, ?, ?, ?, ?)",
                (datetime.utcnow().isoformat(), action, message, user_id, actor),
            )
            await db.commit()
    except Exception:
        pass


@router.get("/logs", summary="Recent website logs")
async def list_logs(limit: int = 100):
    await init_logs_db()
    safe_limit = max(1, min(int(limit), 500))
    async with aiosqlite.connect(LOGS_DB) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, created_at, action, message, user_id, actor FROM logs ORDER BY id DESC LIMIT ?",
            (safe_limit,),
        ) as cursor:
            rows = await cursor.fetchall()
    out = []
    for row in rows:
        item = dict(row)
        if item.get("user_id") is not None:
            item["user_id"] = str(item["user_id"])
        out.append(item)
    return out


@router.delete("/logs", summary="Clear website logs")
async def clear_logs():
    await init_logs_db()
    async with aiosqlite.connect(LOGS_DB) as db:
        async with db.execute("SELECT COUNT(*) FROM logs") as cursor:
            row = await cursor.fetchone()
        count = row[0] if row else 0
        await db.execute("DELETE FROM logs")
        await db.commit()
    return {"status": "cleared", "deleted": count}


# ---------------------------------------------------------------------------
# No-prefix users — who has it, when it ends, and which key they used.
# ---------------------------------------------------------------------------


@router.get("/noprefix", summary="List no-prefix users")
async def list_no_prefix():
    await init_np_db()
    now = datetime.utcnow().isoformat()
    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT id, expiry_time FROM np ORDER BY id") as cursor:
            rows = await cursor.fetchall()

    used_keys = {}
    try:
        await init_keys_db()
        async with aiosqlite.connect(KEYS_DB) as db:
            async with db.execute(
                "SELECT used_by, key, used_at, duration_minutes FROM premium_keys WHERE used_by IS NOT NULL"
            ) as cursor:
                for used_by, key, used_at, minutes in await cursor.fetchall():
                    used_keys[used_by] = {
                        "key": key,
                        "used_at": used_at,
                        "duration_minutes": minutes,
                    }
    except Exception:
        pass

    users = []
    for user_id, expiry in rows:
        if expiry is None:
            status = "lifetime"
        elif expiry > now:
            status = "active"
        else:
            status = "expired"
        info = used_keys.get(user_id, {})
        users.append(
            {
                "user_id": str(user_id),
                "expiry_time": expiry,
                "status": status,
                "key": info.get("key"),
                "used_at": info.get("used_at"),
                "duration_minutes": info.get("duration_minutes"),
            }
        )
    return users


@router.delete("/noprefix/{user_id}", summary="Remove no-prefix from one user")
async def remove_no_prefix(user_id: int, bot: "astroprime" = Depends(get_bot)):
    await init_np_db()
    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT 1 FROM np WHERE id = ?", (user_id,)) as cursor:
            if not await cursor.fetchone():
                raise HTTPException(status_code=404, detail="User has no prefix? No record found.")
        await db.execute("DELETE FROM np WHERE id = ?", (user_id,))
        await db.commit()

    await _remove_role_in_guild(
        bot, NO_PREFIX_GUILD_ID, NO_PREFIX_ROLE_ID, user_id, "No-prefix removed from the dashboard"
    )

    await add_log("noprefix_remove", "No prefix removed from the dashboard", user_id=user_id, actor="dashboard")
    return {"status": "removed", "user_id": user_id}


# ---------------------------------------------------------------------------
# Admin: users in bot servers, premium control, and server invites.
# ---------------------------------------------------------------------------

class UserPremiumGrant(BaseModel):
    duration_minutes: Optional[int] = None  # None = lifetime


class GiftPremiumRequest(BaseModel):
    duration_minutes: Optional[int] = None  # None = lifetime
    note: Optional[str] = None


class ServerPremiumSelect(BaseModel):
    user_id: int
    guild_id: int


async def _np_rows():
    """Return {user_id: expiry_time or None} from db/np.db."""
    await init_np_db()
    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT id, expiry_time FROM np") as cursor:
            return {row[0]: row[1] for row in await cursor.fetchall()}


def _premium_state(expiry, now_iso: str):
    # A row in np.db with expiry=None is a lifetime premium.
    if expiry is None:
        return {"status": "lifetime", "active": True, "lifetime": True, "expiry_time": None}
    if expiry > now_iso:
        return {"status": "active", "active": True, "lifetime": False, "expiry_time": expiry}
    return {"status": "expired", "active": False, "lifetime": False, "expiry_time": expiry}


async def _members_for_guild(guild):
    """Load every member of one guild: cache first, then chunk, then fetch."""
    members = {m.id: m for m in guild.members}
    expected = guild.member_count or 0
    if expected and len(members) < expected:
        try:
            await asyncio.wait_for(guild.chunk(cache=True), timeout=15)
            members = {m.id: m for m in guild.members}
        except Exception:
            pass
    if expected and len(members) < expected:
        async def _fetch_all():
            async for member in guild.fetch_members(limit=None):
                members[member.id] = member
        try:
            await asyncio.wait_for(_fetch_all(), timeout=30)
        except Exception:
            pass
    return list(members.values())


@router.get("/users", summary="List all users in bot servers")
async def list_bot_users(bot: "astroprime" = Depends(get_bot)):
    """Every non-bot member of every server the bot is in, merged with premium status."""
    await init_np_db()
    np_map = await _np_rows()
    now_iso = datetime.utcnow().isoformat()
    found = {}

    server_premium = {}
    try:
        async with aiosqlite.connect(NP_DB) as db:
            async with db.execute("SELECT guild_id, owner_id, expiry_time FROM server_premium") as cursor:
                for guild_id, owner_id, expiry in await cursor.fetchall():
                    if expiry is None or expiry > now_iso:
                        server_premium[guild_id] = {
                            "owner_id": owner_id,
                            "expiry_time": expiry,
                            "lifetime": expiry is None,
                        }
    except Exception:
        pass

    guilds = list(bot.guilds)
    member_lists = await asyncio.gather(
        *[run_on_bot_loop(bot, lambda g=g: _members_for_guild(g)) for g in guilds],
        return_exceptions=True,
    )
    for guild, members in zip(guilds, member_lists):
        sp = server_premium.get(guild.id)
        ginfo = {
            "id": str(guild.id),
            "name": guild.name,
            "icon_url": str(guild.icon.url) if guild.icon else None,
            "server_premium": sp is not None,
            "server_premium_expiry": sp["expiry_time"] if sp else None,
        }
        if isinstance(members, Exception):
            members = list(guild.members)
        for member in members:
            if member.bot:
                continue
            uid = str(member.id)
            entry = found.get(uid)
            if entry is None:
                entry = {
                    "id": uid,
                    "name": member.display_name or member.name,
                    "username": member.name,
                    "avatar_url": str(member.display_avatar.url) if member.display_avatar else None,
                    "guilds": [],
                    "owned_servers": [],
                    "is_server_owner": False,
                }
                found[uid] = entry
            if all(g["id"] != ginfo["id"] for g in entry["guilds"]):
                entry["guilds"].append(ginfo)
            if member.id == guild.owner_id:
                entry["is_server_owner"] = True
                if all(g["id"] != ginfo["id"] for g in entry["owned_servers"]):
                    entry["owned_servers"].append(ginfo)

    # Premium users who are not in any bot server (e.g. a gifted key not redeemed yet is not included).
    for uid_int, expiry in np_map.items():
        uid = str(uid_int)
        if uid in found:
            continue
        state = _premium_state(expiry, now_iso)
        if not state["active"]:
            continue
        user = await _discord_user(bot, uid_int)
        if user is None:
            continue
        found[uid] = {
            "id": uid,
            "name": getattr(user, "display_name", None) or user.name,
            "username": user.name,
            "avatar_url": str(user.display_avatar.url) if getattr(user, "display_avatar", None) else None,
            "guilds": [],
            "owned_servers": [],
            "is_server_owner": False,
        }

    removed_owners = set()
    try:
        async with aiosqlite.connect(NP_DB) as db:
            async with db.execute("SELECT user_id FROM premium_removed") as cursor:
                removed_owners = {row[0] for row in await cursor.fetchall()}
    except Exception:
        pass

    users = []
    for uid, entry in found.items():
        uid_int = int(uid)
        if uid_int in np_map:
            premium = _premium_state(np_map[uid_int], now_iso)
        elif uid_int in (OWNER_DASHBOARD_ID, OWNER_DISCORD_ID) and uid_int not in removed_owners:
            premium = {"status": "lifetime", "active": True, "lifetime": True, "expiry_time": None}
        else:
            premium = {"status": "none", "active": False, "lifetime": False, "expiry_time": None}
        entry["premium"] = premium
        entry["is_owner"] = uid_int in (OWNER_DASHBOARD_ID, OWNER_DISCORD_ID)
        entry["is_server_owner"] = bool(entry.get("is_server_owner"))
        entry["owned_servers"] = entry.get("owned_servers", [])
        entry["has_server_premium"] = (
            any(g.get("server_premium") for g in entry["owned_servers"])
            or any(sp["owner_id"] == uid_int for sp in server_premium.values())
        )
        users.append(entry)

    users.sort(key=lambda u: (not (u["is_server_owner"] or u["premium"]["active"] or u["is_owner"]), u["name"].lower()))
    return users


@router.post("/users/{user_id}/premium", summary="Give premium to one user")
async def grant_user_premium(user_id: int, data: UserPremiumGrant, bot: "astroprime" = Depends(get_bot)):
    await init_np_db()
    now = datetime.utcnow()
    new_expiry = None if data.duration_minutes is None else (now + timedelta(minutes=int(data.duration_minutes))).isoformat()

    async with aiosqlite.connect(NP_DB) as db:
        async with db.execute("SELECT expiry_time FROM np WHERE id = ?", (user_id,)) as cursor:
            current = await cursor.fetchone()
        if current is None:
            final_expiry = new_expiry
            await db.execute("INSERT INTO np (id, expiry_time) VALUES (?, ?)", (user_id, final_expiry))
        else:
            existing = current[0]
            if existing is None or new_expiry is None:
                final_expiry = None
            elif existing > new_expiry:
                final_expiry = existing
            else:
                final_expiry = new_expiry
            await db.execute("UPDATE np SET expiry_time = ? WHERE id = ?", (final_expiry, user_id))
        # Keep the chosen server active when premium is extended.
        await db.execute(
            "UPDATE server_premium SET expiry_time = ? WHERE owner_id = ?",
            (final_expiry, user_id),
        )
        # Giving Premium turns it back on for an owner who removed it.
        await db.execute("DELETE FROM premium_removed WHERE user_id = ?", (user_id,))
        await db.commit()

    await _add_role_in_guild(
        bot, NO_PREFIX_GUILD_ID, NO_PREFIX_ROLE_ID, user_id, "Premium given from the dashboard"
    )
    # Give the Premium role in the owner server.
    await _give_premium_role(bot, user_id)

    await _send_dm(
        bot,
        user_id,
        "You got Premium!\n\n"
        f"Check it here: {PREMIUM_URL}\n"
        "You can use Premium in every server. "
        "You can also pick one server you own to give Premium to all members there.",
    )

    await add_log(
        "premium_grant",
        f"Premium given. Time: {'Lifetime' if final_expiry is None else final_expiry}",
        user_id=user_id,
        actor="dashboard",
    )
    return {"status": "ok", "user_id": user_id, "expiry_time": final_expiry, "lifetime": final_expiry is None}


@router.delete("/users/{user_id}/premium", summary="Remove premium from one user")
async def remove_user_premium(user_id: int, bot: "astroprime" = Depends(get_bot)):
    await init_np_db()
    async with aiosqlite.connect(NP_DB) as db:
        await db.execute("DELETE FROM np WHERE id = ?", (user_id,))
        await db.execute("DELETE FROM server_premium WHERE owner_id = ?", (user_id,))
        if _is_owner_user(user_id):
            # Owners have Premium by default. Remember this removal so it stays off.
            await db.execute(
                "INSERT OR REPLACE INTO premium_removed (user_id, removed_at) VALUES (?, ?)",
                (user_id, datetime.utcnow().isoformat()),
            )
        await db.commit()

    # Remove every role that Premium gives: no-prefix role and the Premium role.
    await _remove_role_in_guild(
        bot, NO_PREFIX_GUILD_ID, NO_PREFIX_ROLE_ID, user_id, "Premium removed from the dashboard"
    )
    await _remove_premium_role(bot, user_id)

    await _send_dm(
        bot,
        user_id,
        "Your Premium was removed. Premium perks and roles are now off.",
    )

    await add_log("premium_remove", "Premium removed from the dashboard", user_id=user_id, actor="dashboard")
    return {"status": "removed", "user_id": user_id}


@router.post("/users/{user_id}/gift-premium", summary="Create a premium key and DM it to the user")
async def gift_user_premium(user_id: int, data: GiftPremiumRequest, bot: "astroprime" = Depends(get_bot)):
    await init_keys_db()
    if data.duration_minutes is not None and int(data.duration_minutes) <= 0:
        raise HTTPException(status_code=400, detail="Duration must be more than zero minutes.")
    created_at = datetime.utcnow().isoformat()
    note = (data.note or "").strip() or f"Gift to {user_id}"
    async with aiosqlite.connect(KEYS_DB) as db:
        key = _new_key()
        while True:
            async with db.execute("SELECT 1 FROM premium_keys WHERE key = ?", (key,)) as cursor:
                if not await cursor.fetchone():
                    break
            key = _new_key()
        await db.execute(
            "INSERT INTO premium_keys (key, duration_minutes, note, created_at) VALUES (?, ?, ?, ?)",
            (key, data.duration_minutes, note, created_at),
        )
        await db.commit()

    dm_text = (
        f"Here is your Premium key: `{key}`\n\n"
        f"Use it here: {PREMIUM_URL}\n"
        f"Premium time: {_duration_text(data.duration_minutes)}\n\n"
        "After you redeem it, pick a server you own to share Premium with all members there."
    )
    dm_sent = await _send_dm(bot, user_id, dm_text)
    await add_log(
        "premium_gift",
        f"Gift key {key} created ({_duration_text(data.duration_minutes)}), DM sent: {dm_sent}",
        user_id=user_id,
        actor="dashboard",
    )
    return {
        "status": "ok",
        "user_id": user_id,
        "key": key,
        "duration_minutes": data.duration_minutes,
        "dm_sent": dm_sent,
    }


@router.get("/premium/servers", summary="Servers where a user can put premium")
async def premium_servers(user_id: int, bot: "astroprime" = Depends(get_bot)):
    await init_np_db()
    now_iso = datetime.utcnow().isoformat()
    rows = []
    try:
        async with aiosqlite.connect(NP_DB) as db:
            async with db.execute("SELECT guild_id, owner_id, expiry_time FROM server_premium") as cursor:
                rows = await cursor.fetchall()
    except Exception:
        rows = []

    premium_guilds = {}
    chosen_guild_id = None
    current_guild_id = None
    current_expiry = None
    current_lifetime = False
    for guild_id, owner_id, expiry in rows:
        active = expiry is None or expiry > now_iso
        if active:
            premium_guilds[guild_id] = expiry
        if owner_id == user_id:
            chosen_guild_id = str(guild_id)
            if active:
                current_guild_id = str(guild_id)
                current_expiry = expiry
                current_lifetime = expiry is None

    servers = []
    for guild in bot.guilds:
        allowed = guild.owner_id == user_id
        if not allowed:
            member = await _get_guild_member(bot, guild, user_id)
            if member is not None:
                try:
                    allowed = bool(member.guild_permissions.manage_guild or member.guild_permissions.administrator)
                except Exception:
                    allowed = False
        if not allowed:
            continue
        sp_active = guild.id in premium_guilds
        servers.append(
            {
                "id": str(guild.id),
                "name": guild.name,
                "icon_url": str(guild.icon.url) if guild.icon else None,
                "member_count": guild.member_count or 0,
                "selected": current_guild_id == str(guild.id),
                "server_premium": sp_active,
                "server_premium_expiry": premium_guilds.get(guild.id) if sp_active else None,
            }
        )
    servers.sort(key=lambda s: s["name"].lower())
    return {
        "servers": servers,
        "current_guild_id": current_guild_id,
        "current_expiry_time": current_expiry,
        "current_lifetime": current_lifetime,
        "chosen_guild_id": chosen_guild_id,
    }


@router.post("/premium/server", summary="Put a user's premium on one server")
async def set_premium_server(data: ServerPremiumSelect, bot: "astroprime" = Depends(get_bot)):
    await init_np_db()
    guild = bot.get_guild(data.guild_id)
    if not guild:
        raise HTTPException(status_code=404, detail="The bot is not in this server.")

    allowed = guild.owner_id == data.user_id
    if not allowed:
        member = await _get_guild_member(bot, guild, data.user_id)
        if member is not None:
            try:
                allowed = bool(member.guild_permissions.manage_guild or member.guild_permissions.administrator)
            except Exception:
                allowed = False
    if not allowed:
        raise HTTPException(status_code=403, detail="You can only put premium on a server you own or manage.")

    active, expiry_time = await _active_np_premium(data.user_id)
    if not active:
        raise HTTPException(status_code=400, detail="You need active premium first.")

    now_iso = datetime.utcnow().isoformat()
    async with aiosqlite.connect(NP_DB) as db:
        await db.execute("DELETE FROM server_premium WHERE owner_id = ?", (data.user_id,))
        await db.execute(
            "INSERT OR REPLACE INTO server_premium (guild_id, owner_id, expiry_time, created_at) VALUES (?, ?, ?, ?)",
            (data.guild_id, data.user_id, expiry_time, now_iso),
        )
        await db.commit()

    await _send_dm(
        bot,
        data.user_id,
        f"Your Premium is now active in {guild.name} for every member of that server.",
    )
    await add_log(
        "server_premium_set",
        f"Premium set for server {guild.name} ({guild.id})",
        user_id=data.user_id,
        actor="dashboard",
    )
    return {
        "status": "ok",
        "guild_id": str(guild.id),
        "guild_name": guild.name,
        "expiry_time": expiry_time,
        "lifetime": expiry_time is None,
    }


@router.get("/servers", summary="List all servers with details")
async def list_bot_servers(bot: "astroprime" = Depends(get_bot)):
    servers = []
    for guild in bot.guilds:
        owner_name = None
        try:
            if guild.owner is not None:
                owner_name = str(guild.owner)
            else:
                owner = bot.get_user(guild.owner_id) or await run_on_bot_loop(bot, lambda: bot.fetch_user(guild.owner_id))
                owner_name = str(owner) if owner else None
        except Exception:
            owner_name = None
        servers.append(
            {
                "id": str(guild.id),
                "name": guild.name,
                "icon_url": str(guild.icon.url) if guild.icon else None,
                "owner_id": str(guild.owner_id),
                "owner_name": owner_name,
                "member_count": guild.member_count or 0,
                "channel_count": len(guild.channels),
                "role_count": len(guild.roles),
                "created_at": guild.created_at.isoformat() if guild.created_at else None,
                "joined_at": guild.me.joined_at.isoformat() if guild.me and guild.me.joined_at else None,
            }
        )
    servers.sort(key=lambda s: s["name"].lower())
    return servers


@router.post("/servers/{guild_id}/invite", summary="Create an invite for one server")
async def create_server_invite(guild_id: int, bot: "astroprime" = Depends(get_bot)):
    guild = bot.get_guild(guild_id)
    if not guild:
        raise HTTPException(status_code=404, detail="The bot is not in this server.")

    candidates = []
    if guild.system_channel is not None:
        candidates.append(guild.system_channel)
    for ch in guild.text_channels:
        if ch not in candidates:
            candidates.append(ch)
    # Try #general first after the system channel.
    candidates.sort(key=lambda c: 0 if c.name.lower() == "general" else 1)

    invite = None
    used_channel = None
    for channel in candidates:
        try:
            if not channel.permissions_for(guild.me).create_instant_invite:
                continue
        except Exception:
            continue
        try:
            invite = await run_on_bot_loop(
                bot,
                lambda c=channel: c.create_invite(
                    max_age=86400,
                    max_uses=0,
                    unique=True,
                    reason="Created from the Astro Prime dashboard",
                ),
            )
            used_channel = channel
            break
        except Exception:
            continue

    if invite is None:
        raise HTTPException(
            status_code=400,
            detail="The bot has no Create Invite permission in any channel of this server.",
        )

    await add_log(
        "server_invite",
        f"Invite created for {guild.name} (#{used_channel.name}): {invite.url}",
        actor="dashboard",
    )
    return {
        "guild_id": str(guild.id),
        "guild_name": guild.name,
        "invite_url": invite.url,
        "code": invite.code,
        "channel_id": str(used_channel.id),
        "channel_name": used_channel.name,
        "expires_at": invite.expires_at.isoformat() if invite.expires_at else None,
    }
