import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.dependencies import get_bot, run_on_bot_loop, verify_api_key
from utils.config import TOKEN
from utils.serverlist import (
    bump_server,
    clean_tags,
    create_unlimited_invite,
    get_server,
    list_servers,
    save_server,
    top_voters,
    vote_server,
)

router = APIRouter()


class ActionBody(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=40)


# Cached Discord names and avatars for the leaderboard (user_id -> info).
_VOTER_CACHE: dict[int, dict[str, str | None]] = {}


async def _voter_info(bot, user_id: str) -> dict[str, str | None]:
    if not str(user_id).isdigit():
        return {"name": f"User {str(user_id)[-4:]}", "avatar": None}
    uid = int(user_id)
    cached = _VOTER_CACHE.get(uid)
    if cached is not None:
        return cached
    user = bot.get_user(uid)
    if user is None:
        try:
            user = await run_on_bot_loop(bot, lambda: bot.fetch_user(uid))
        except Exception:
            user = None
    if user is None:
        # Do not cache failures: the next request can try again.
        return {"name": f"User {str(uid)[-4:]}", "avatar": None}
    info = {
        "name": user.display_name,
        "avatar": str(user.display_avatar.url) if user.display_avatar else None,
    }
    _VOTER_CACHE[uid] = info
    return info


class ListServerBody(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=40)
    # Accept a string or a number. Discord ids are too large for a JavaScript
    # number, so the website sends the id as a string.
    guild_id: str | int
    description: str = Field(..., min_length=1, max_length=400)
    tags: str = Field("", max_length=200)


async def _is_guild_member(guild_id: int, user_id: str) -> bool | None:
    """Check Discord membership. Returns None when the check cannot run."""
    if not TOKEN or not str(user_id).isdigit():
        return None
    url = f"https://discord.com/api/v10/guilds/{guild_id}/members/{user_id}"
    try:
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers={"Authorization": f"Bot {TOKEN}"}) as resp:
                if resp.status == 200:
                    return True
                if resp.status == 404:
                    return False
                return None
    except Exception:
        return None


async def _can_manage_guild(bot, guild, user_id: str) -> bool:
    """True when the user owns the server or has Manage Server permission."""
    if not str(user_id).isdigit():
        return False
    uid = int(user_id)
    if guild.owner_id == uid:
        return True
    member = guild.get_member(uid)
    if member is None:
        try:
            member = await run_on_bot_loop(bot, lambda: guild.fetch_member(uid))
        except Exception:
            member = None
    if member is None:
        return False
    try:
        perms = member.guild_permissions
        return bool(perms.administrator or perms.manage_guild)
    except Exception:
        return False


@router.get("/servers", summary="List Server List entries")
async def get_servers(
    sort: str = Query("trending"),
    search: str = Query(""),
    tag: str = Query(""),
    limit: int = Query(60, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await list_servers(sort=sort, search=search, tag=tag, limit=limit, offset=offset)


@router.get(
    "/my-servers",
    summary="Servers where a user can list or update a Server List entry",
    dependencies=[Depends(verify_api_key)],
)
async def my_servers(user_id: str = Query(...), bot=Depends(get_bot)):
    servers = []
    for guild in bot.guilds:
        if not await _can_manage_guild(bot, guild, user_id):
            continue
        entry = await get_server(guild.id)
        servers.append(
            {
                "id": str(guild.id),
                "name": guild.name,
                "icon_url": str(guild.icon.url) if guild.icon else None,
                "member_count": guild.member_count or 0,
                "listed": entry is not None,
                "description": entry["description"] if entry else "",
                "tags": entry["tags"] if entry else [],
                "invite_url": entry["invite_url"] if entry else None,
            }
        )
    servers.sort(key=lambda s: s["name"].lower())
    return {"servers": servers}


@router.post(
    "/servers",
    summary="List or update a server from the website",
    dependencies=[Depends(verify_api_key)],
)
async def list_or_update_server(body: ListServerBody, bot=Depends(get_bot)):
    description = (body.description or "").strip()
    if len(description) < 10:
        raise HTTPException(status_code=400, detail="Write at least 10 characters so members know your server.")
    if len(description) > 320:
        raise HTTPException(status_code=400, detail="Keep the description at 320 characters or less.")

    try:
        guild_id = int(str(body.guild_id).strip())
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Pick a server first.")

    guild = bot.get_guild(guild_id)
    if guild is None:
        try:
            guild = await run_on_bot_loop(bot, lambda: bot.fetch_guild(guild_id))
        except Exception:
            guild = None
    if guild is None:
        raise HTTPException(status_code=404, detail="The bot is not in this server.")

    if not await _can_manage_guild(bot, guild, body.user_id):
        raise HTTPException(
            status_code=403,
            detail="Only the server owner or a member with Manage Server can list this server.",
        )

    invite = await run_on_bot_loop(bot, lambda: create_unlimited_invite(bot, guild))
    if invite is None:
        raise HTTPException(
            status_code=400,
            detail="The bot cannot create an invite. Give it Create Invite permission in a text channel (for example #general).",
        )

    icon = str(guild.icon.url) if guild.icon else None
    data = await save_server(
        guild_id=guild.id,
        name=guild.name[:100],
        icon=icon,
        description=description,
        tags=clean_tags(body.tags),
        invite_url=invite["url"],
        invite_code=invite["code"],
        owner_id=guild.owner_id,
        member_count=guild.member_count or 0,
    )
    return {"status": "ok", "server": data, "invite_url": invite["url"]}


@router.get("/voters", summary="Top Server List voters")
async def get_voters(limit: int = Query(10, ge=1, le=25), bot=Depends(get_bot)):
    rows = await top_voters(limit)
    voters = []
    for row in rows:
        info = await _voter_info(bot, str(row["user_id"]))
        voters.append({**row, **info})
    return {"voters": voters}


@router.get("/servers/{guild_id}", summary="Get one Server List entry")
async def get_server_entry(guild_id: int):
    server = await get_server(guild_id)
    if not server:
        raise HTTPException(status_code=404, detail="Server is not on the list.")
    return server


@router.post(
    "/servers/{guild_id}/vote",
    summary="Vote for a Server List entry",
    dependencies=[Depends(verify_api_key)],
)
async def vote(guild_id: int, body: ActionBody):
    result = await vote_server(guild_id, body.user_id)
    if not result["ok"]:
        if result["error"] == "not_listed":
            raise HTTPException(status_code=404, detail="Server is not on the list.")
        if result["error"] == "owner":
            raise HTTPException(
                status_code=403,
                detail="You own this server. Owners cannot vote for their own server.",
            )
        raise HTTPException(
            status_code=429,
            detail={
                "error": "cooldown",
                "remaining": result["remaining"],
                "message": "You already voted for this server. Try again later.",
            },
        )
    return result


@router.post(
    "/servers/{guild_id}/bump",
    summary="Bump a Server List entry",
    dependencies=[Depends(verify_api_key)],
)
async def bump(guild_id: int, body: ActionBody):
    member = await _is_guild_member(guild_id, body.user_id)
    if member is False:
        raise HTTPException(
            status_code=403,
            detail="Only members of this server can bump it on the website. Join the server first, or use /bump inside the server.",
        )
    result = await bump_server(guild_id, body.user_id, source="web")
    if not result["ok"]:
        if result["error"] == "not_listed":
            raise HTTPException(status_code=404, detail="Server is not on the list.")
        raise HTTPException(
            status_code=429,
            detail={
                "error": "cooldown",
                "remaining": result["remaining"],
                "message": "This server was bumped recently. Try again later.",
            },
        )
    return result
