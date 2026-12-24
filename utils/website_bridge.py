"""
Website bridge for the Astro Prime API.

Some website hosts cannot open a connection to the bot API on its non-standard
port. The bot can always reach the website over HTTPS, so this bridge keeps a
long-poll open from the bot to the website relay (/api/relay/pull). Each API
request from the website arrives through that poll, runs against the local
FastAPI app, and the answer goes back to /api/relay/push.

Env:
  WEBSITE_URL        website origin (default https://astroprime.xnetsite.xyz)
  DASHBOARD_API_KEY  shared key used by the website relay (already required)
  API_PORT           local API port (default 25724)
  WEBSITE_BRIDGE     "false" to turn the bridge off
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request

WEBSITE_URL = os.getenv("WEBSITE_URL", "https://astroprime.xnetsite.xyz").strip().rstrip("/")
API_KEY = os.getenv("DASHBOARD_API_KEY", "").strip()
API_PORT = int(os.getenv("API_PORT", "25724"))
BRIDGE_ENABLED = os.getenv("WEBSITE_BRIDGE", "true").strip().lower() != "false"

LOCAL_BASE = f"http://127.0.0.1:{API_PORT}/api/v1"
PULL_URL = f"{WEBSITE_URL}/api/relay/pull?wait=20"
PUSH_URL = f"{WEBSITE_URL}/api/relay/push"
PULL_TIMEOUT = 35
PUSH_TIMEOUT = 15


def _log(message: str) -> None:
    print(f"Bridge: {message}", flush=True)


def _local_call(job: dict) -> dict:
    """Run one website request against the local bot API."""
    job_id = job.get("id")
    path = str(job.get("path") or "").lstrip("/")
    search = str(job.get("search") or "")
    method = str(job.get("method") or "GET").upper()
    body = job.get("body")
    url = f"{LOCAL_BASE}/{path}{search}"
    data = body.encode("utf-8") if isinstance(body, str) and body else None
    headers = {"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"}
    if job.get("contentType"):
        headers["Content-Type"] = str(job["contentType"])
    try:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=20) as res:
            text = res.read().decode("utf-8", "replace")
            return {
                "id": job_id,
                "status": res.status,
                "contentType": res.headers.get("Content-Type", "application/json"),
                "body": text,
            }
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", "replace")
        ctype = "application/json"
        if exc.headers and exc.headers.get("Content-Type"):
            ctype = exc.headers.get("Content-Type")
        return {"id": job_id, "status": exc.code, "contentType": ctype, "body": text}
    except Exception as exc:
        return {"id": job_id, "error": f"Local API call failed: {exc}"}


def _push(result: dict) -> None:
    data = json.dumps(result).encode("utf-8")
    req = urllib.request.Request(
        PUSH_URL,
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=PUSH_TIMEOUT) as res:
        res.read()


def _loop() -> None:
    backoff = 2
    reported = False
    while True:
        try:
            req = urllib.request.Request(
                PULL_URL,
                headers={"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=PULL_TIMEOUT) as res:
                status = res.status
                raw = res.read().decode("utf-8", "replace")
            if not reported:
                reported = True
                _log(f"connected to {WEBSITE_URL} — the bot API is open to the website.")
            backoff = 2
            if status != 200 or not raw.strip():
                continue
            job = json.loads(raw)
            if not isinstance(job, dict) or not job.get("id"):
                continue
            result = _local_call(job)
            _push(result)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 404):
                reported = False
                _log(f"relay rejected the bridge (HTTP {exc.code}). Check DASHBOARD_API_KEY and the website relay.")
                time.sleep(30)
            else:
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
        except Exception as exc:
            reported = False
            low = str(exc).lower()
            if (
                "urlopen error" in low
                or "timed out" in low
                or "name or service" in low
                or "temporary failure" in low
                or "connection" in low
            ):
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
            else:
                _log(f"bridge error: {exc}")
                time.sleep(5)


def start_website_bridge() -> None:
    """Start the bridge in a background daemon thread."""
    if not BRIDGE_ENABLED:
        print("Bridge: disabled via WEBSITE_BRIDGE=false", flush=True)
        return
    if not API_KEY:
        print("Bridge: DASHBOARD_API_KEY is not set — bridge skipped.", flush=True)
        return
    print(f"Bridge: connecting to {WEBSITE_URL}/api/relay …", flush=True)
    thread = threading.Thread(target=_loop, daemon=True, name="website-bridge")
    thread.start()
