"""Read-only check of every dashboard API endpoint.

Usage (from the bot folder, with .env present):
    python3 api_test.py [base_url]

It only sends GET requests, so it does not change any server config.
"""
import json
import os
import sys
import urllib.error
import urllib.request

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv not installed: read .env by hand
    if os.path.exists(".env"):
        for line in open(".env", encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
KEY = os.getenv("DASHBOARD_API_KEY") or os.getenv("API_KEY") or ""


def get(path):
    req = urllib.request.Request(BASE + path, headers={"Authorization": f"Bearer {KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:  # noqa: BLE001
        return 0, str(e)[:300]


status, body = get("/api/v1/guilds")
print(f"{status} GET /api/v1/guilds")
guild_id = None
if status == 200:
    data = json.loads(body)
    if data:
        guild_id = data[0].get("id") or data[0].get("guild_id")

if not guild_id:
    print("No guild id found. Is the bot in a server?")
    sys.exit(1)

paths = [
    f"/api/v1/guilds/{guild_id}",
    f"/api/v1/guilds/{guild_id}/prefix",
    f"/api/v1/guilds/{guild_id}/automod",
    f"/api/v1/guilds/{guild_id}/tickets",
    f"/api/v1/guilds/{guild_id}/leveling",
    f"/api/v1/guilds/{guild_id}/leveling/leaderboard",
    f"/api/v1/guilds/{guild_id}/welcome",
    f"/api/v1/guilds/{guild_id}/antinuke",
    f"/api/v1/guilds/{guild_id}/verification",
    f"/api/v1/guilds/{guild_id}/vanityroles",
    f"/api/v1/guilds/{guild_id}/autorole",
    f"/api/v1/guilds/{guild_id}/tracking",
    f"/api/v1/guilds/{guild_id}/j2c",
    f"/api/v1/guilds/{guild_id}/joindm",
    f"/api/v1/guilds/{guild_id}/customroles",
    f"/api/v1/guilds/{guild_id}/logging",
    f"/api/v1/guilds/{guild_id}/channels",
    f"/api/v1/guilds/{guild_id}/roles",
    f"/api/v1/guilds/{guild_id}/autoreact",
    f"/api/v1/guilds/{guild_id}/invcrole",
    f"/api/v1/guilds/{guild_id}/invites",
    f"/api/v1/guilds/{guild_id}/reactionroles",
    "/api/v1/bot/info",
    "/api/v1/bot/status",
    "/api/v1/admin/stats",
    "/api/v1/admin/config",
]

bad = 0
for p in paths:
    code, text = get(p)
    mark = "OK " if code == 200 else "BAD"
    if code != 200:
        bad += 1
    print(f"{mark} {code} GET {p}")
    if code != 200:
        print(f"    {text}")

print(f"\n{bad} endpoint(s) failed out of {len(paths)}")
