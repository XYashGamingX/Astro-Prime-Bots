"""
Website bridge for the Astro Prime API.

Some hosts block direct server-to-server connections. The bridge keeps an
HTTPS long-poll open from the bot to the website relay (/api/relay/pull). Each
API request from the website arrives through that poll, runs against the local
FastAPI app, and the answer goes back to /api/relay/push.

Env:
  WEBSITE_URL          website origin (default https://astroprime.xnetsite.xyz)
  WEBSITE_DIRECT_URL   optional direct fallback origin, for example the website
                       server IP and port (http://IP:PORT)
  WEBSITE_BRIDGE_URLS  optional comma-separated list that replaces both above
  DASHBOARD_API_KEY    shared key used by the website relay (already required)
  API_PORT             local API port (default 25724)
  WEBSITE_BRIDGE       "false" to turn the bridge off
"""

import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

WEBSITE_URL = os.getenv("WEBSITE_URL", "https://astroprime.xnetsite.xyz").strip().rstrip("/")
WEBSITE_DIRECT_URL = os.getenv("WEBSITE_DIRECT_URL", "").strip().rstrip("/")
WEBSITE_BRIDGE_URLS = os.getenv("WEBSITE_BRIDGE_URLS", "").strip()
API_KEY = os.getenv("DASHBOARD_API_KEY", "").strip()
API_PORT = int(os.getenv("API_PORT", "25724"))
BRIDGE_ENABLED = os.getenv("WEBSITE_BRIDGE", "true").strip().lower() != "false"

LOCAL_BASE = f"http://127.0.0.1:{API_PORT}/api/v1"
PULL_TIMEOUT = 35
PUSH_TIMEOUT = 15
PROBE_TIMEOUT = 6


def _log(message: str) -> None:
    print(f"Bridge: {message}", flush=True)


def _bases() -> list:
    if WEBSITE_BRIDGE_URLS:
        items = [u.strip().rstrip("/") for u in WEBSITE_BRIDGE_URLS.split(",") if u.strip()]
    else:
        items = [WEBSITE_URL] if WEBSITE_URL else []
        if WEBSITE_DIRECT_URL:
            items.append(WEBSITE_DIRECT_URL)
    # Keep order, drop duplicates and empty values.
    seen = set()
    out = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _probe(base: str) -> str:
    """Fast TCP check so a blocked base does not wait for the long-poll timeout.
    Returns an empty string when the connection opens, else the error text."""
    parts = urllib.parse.urlparse(base)
    host = parts.hostname
    if not host:
        return "bad URL"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=PROBE_TIMEOUT):
            return ""
    except OSError as exc:
        return str(exc) or exc.__class__.__name__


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


def _push(push_url: str, result: dict) -> None:
    data = json.dumps(result).encode("utf-8")
    req = urllib.request.Request(
        push_url,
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
    bases = _bases()
    if not bases:
        _log("no website URL is configured — bridge skipped.")
        return
    backoff = 2
    reported = False
    last_error_log = 0.0
    index = 0

    def log_error(message: str) -> None:
        nonlocal last_error_log
        now = time.time()
        if now - last_error_log >= 60:
            last_error_log = now
            _log(message)

    _log("connecting to " + ", ".join(bases) + " …")

    while True:
        base = bases[index % len(bases)]
        pull_url = f"{base}/api/relay/pull?wait=20"
        push_url = f"{base}/api/relay/push"
        try:
            probe_error = _probe(base)
            if probe_error:
                reported = False
                _log(f"cannot open a connection to {base} ({probe_error}) — trying the next address.")
                index += 1
                time.sleep(2)
                continue
            req = urllib.request.Request(
                pull_url,
                headers={"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=PULL_TIMEOUT) as res:
                status = res.status
                raw = res.read().decode("utf-8", "replace")
            if not reported:
                reported = True
                _log(f"connected to {base} — the bot API is open to the website.")
            backoff = 2
            if status != 200 or not raw.strip():
                continue
            job = json.loads(raw)
            if not isinstance(job, dict) or not job.get("id"):
                continue
            result = _local_call(job)
            _push(push_url, result)
        except urllib.error.HTTPError as exc:
            reported = False
            if exc.code in (401, 403, 404):
                log_error(f"{base} rejected the bridge (HTTP {exc.code}). Check DASHBOARD_API_KEY and the website relay.")
                time.sleep(30)
            else:
                log_error(f"{base} answered HTTP {exc.code} — trying the next address.")
                index += 1
                time.sleep(backoff)
                backoff = min(backoff * 2, 30)
        except Exception as exc:
            reported = False
            log_error(f"bridge error on {base}: {exc}")
            index += 1
            time.sleep(backoff)
            backoff = min(backoff * 2, 30)


def start_website_bridge() -> None:
    """Start the bridge in a background daemon thread."""
    if not BRIDGE_ENABLED:
        print("Bridge: disabled via WEBSITE_BRIDGE=false", flush=True)
        return
    if not API_KEY:
        print("Bridge: DASHBOARD_API_KEY is not set — bridge skipped.", flush=True)
        return
    thread = threading.Thread(target=_loop, daemon=True, name="website-bridge")
    thread.start()
