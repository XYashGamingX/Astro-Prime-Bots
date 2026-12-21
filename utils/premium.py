# Premium checks and perk limits shared by all bot cogs.
# Premium is stored in db/np.db: id with expiry_time NULL or in the future.

import aiosqlite
from datetime import datetime

from utils.config import OWNER_IDS

NP_DB = "db/np.db"

# Always allow the bot owner and the dashboard owner.
OWNER_FALLBACK_IDS = {1536715008220856350, 553460130558246912}

# Perk limits (free -> premium)
AUTOREACT_FREE = 10
AUTOREACT_PREMIUM = 30

CUSTOMROLE_FREE = 56
CUSTOMROLE_PREMIUM = 100

J2C_FREE = 1
J2C_PREMIUM = 3

AI_FREE_DAILY = 10
AI_PREMIUM_DAILY = 30

AUTORESPONDER_FREE = 20
AUTORESPONDER_PREMIUM = 60

IGNORE_FREE = 30
IGNORE_PREMIUM = 100

IGNORED_COMMANDS_FREE = 25
IGNORED_COMMANDS_PREMIUM = 100

AUTOMOD_IGNORE_FREE = 10
AUTOMOD_IGNORE_PREMIUM = 50


async def has_premium(user_id: int, guild_id: int = None) -> bool:
    """Return True if the user has active premium, is an owner,
    or the guild has active server premium (shared by the premium redeemer)."""
    if not user_id:
        return False
    owner_ids = set(OWNER_IDS) | OWNER_FALLBACK_IDS
    try:
        is_owner = int(user_id) in owner_ids
    except Exception:
        is_owner = False
    now = datetime.utcnow().isoformat()
    owner_removed = False
    try:
        async with aiosqlite.connect(NP_DB) as db:
            async with db.execute(
                "SELECT 1 FROM np WHERE id = ? AND (expiry_time IS NULL OR expiry_time > ?)",
                (int(user_id), now),
            ) as cursor:
                if await cursor.fetchone() is not None:
                    return True
            if is_owner:
                try:
                    async with db.execute(
                        "SELECT 1 FROM premium_removed WHERE user_id = ?",
                        (int(user_id),),
                    ) as cursor:
                        owner_removed = await cursor.fetchone() is not None
                except Exception:
                    owner_removed = False
    except Exception:
        pass
    if is_owner and not owner_removed:
        return True
    if guild_id:
        try:
            async with aiosqlite.connect(NP_DB) as db:
                async with db.execute(
                    "SELECT owner_id, expiry_time FROM server_premium WHERE guild_id = ?",
                    (int(guild_id),),
                ) as cursor:
                    row = await cursor.fetchone()
                if row is not None:
                    owner_id, expiry = row
                    if expiry is None or expiry > now:
                        if int(owner_id) in set(OWNER_IDS) | OWNER_FALLBACK_IDS:
                            return True
                        async with db.execute(
                            "SELECT 1 FROM np WHERE id = ? AND (expiry_time IS NULL OR expiry_time > ?)",
                            (int(owner_id), now),
                        ) as owner_cursor:
                            if await owner_cursor.fetchone() is not None:
                                return True
        except Exception:
            return False
    return False
