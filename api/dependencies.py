import os
import asyncio
from typing import Optional, TYPE_CHECKING
from fastapi import HTTPException, Depends, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from slowapi import Limiter
from slowapi.util import get_remote_address

if TYPE_CHECKING:
    from core.astroprime import astroprime

# Initialize rate limiter
limiter = Limiter(key_func=get_remote_address, default_limits=["1000 per minute"])

# Global reference to the bot instance
_bot_instance: Optional["astroprime"] = None

# Security scheme
security = HTTPBearer()

def verify_api_key(credentials: HTTPAuthorizationCredentials = Security(security)):
    """
    Dependency to verify the API key from the Authorization header.
    Expected: Authorization: Bearer <API_KEY>
    """
    api_key = os.getenv("DASHBOARD_API_KEY")
    
    # If no key is set in env, we might want to allow for local testing or force it.
    # The requirement says "Read API key from environment variable", implying it's required.
    if not api_key:
        raise HTTPException(
            status_code=500,
            detail="DASHBOARD_API_KEY environment variable is not set."
        )

    if credentials.credentials != api_key:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key."
        )
    return credentials.credentials

def set_bot(bot_instance: "astroprime"):
    """
    Sets the global bot instance. 
    This should be called in astroprime.py during startup.
    """
    global _bot_instance
    _bot_instance = bot_instance

def get_bot() -> "astroprime":
    """
    FastAPI dependency to retrieve the Discord bot instance.
    Usage: bot: astroprime = Depends(get_bot)
    """
    if _bot_instance is None:
        raise HTTPException(
            status_code=503, 
            detail="Discord bot instance is not initialized yet."
        )
    return _bot_instance


async def run_on_bot_loop(bot, coro_fn):
    """Run a Discord call on the bot's event loop.

    The API server runs in its own thread with its own event loop. Discord's
    HTTP session and rate limits belong to the bot loop, so calls made from the
    API loop must be sent back to the bot loop.
    """
    loop = getattr(bot, "loop", None)
    if loop is not None and loop.is_running():
        try:
            current = asyncio.get_running_loop()
        except RuntimeError:
            current = None
        if current is not loop:
            future = asyncio.run_coroutine_threadsafe(coro_fn(), loop)
            return await asyncio.wrap_future(future)
    return await coro_fn()
