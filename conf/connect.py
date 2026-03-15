# conf/connect.py

import logging
import httpx
from conf.configure import ads_token, api_url, debug_http

_http_logger = logging.getLogger("http_requests")

if debug_http:
    _http_logger.setLevel(logging.INFO)
    if not _http_logger.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
        _http_logger.addHandler(h)


# ── Набор чувствительных заголовков ─────────────────────────────────────────
_SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "connection"}


def _mask_headers(headers: dict) -> dict:
    """Возвращает копию словаря заголовков с замаскированными чувствительными полями."""
    return {
        k: "***" if k.lower() in _SENSITIVE_HEADERS else v
        for k, v in headers.items()
    }


# ── Event hooks ──────────────────────────────────────────────────────────────
async def _log_request(request: httpx.Request):
    if not debug_http:
        return
    try:
        body = request.content.decode("utf-8", errors="replace") if request.content else ""
    except Exception:
        body = "(binary or stream)"

    _http_logger.info(
        "[REQ] %s %s\nHeaders: %s\nBody: %s",
        request.method,
        request.url,
        _mask_headers(dict(request.headers)),   # ← маскируем здесь
        body[:2000] if body else "(empty)",
    )


async def _log_response(response: httpx.Response):
    if not debug_http:
        return
    try:
        body = response.text[:2000] if response.text else "(empty)"
    except Exception:
        body = "(unable to read)"

    _http_logger.info(
        "[RES] %s %s → %s\nHeaders: %s\nBody: %s",
        response.request.method,
        response.request.url,
        response.status_code,
        _mask_headers(dict(response.headers)),  # ← маскируем здесь
        body,
    )


_event_hooks = (
    {"request": [_log_request], "response": [_log_response]}
    if debug_http
    else None
)

# ── Клиенты ──────────────────────────────────────────────────────────────────
_ads_client: httpx.AsyncClient | None = None
_ext_client: httpx.AsyncClient | None = None


async def get_client() -> httpx.AsyncClient:
    global _ads_client
    if _ads_client is None or _ads_client.is_closed:
        _ads_client = httpx.AsyncClient(
            base_url=api_url or "",
            headers={"Authorization": f"Bearer {ads_token}"},
            timeout=15.0,
            event_hooks=_event_hooks,
        )
    return _ads_client


async def ext_client() -> httpx.AsyncClient:
    global _ext_client
    if _ext_client is None or _ext_client.is_closed:
        _ext_client = httpx.AsyncClient(
            timeout=60.0,
            event_hooks=_event_hooks,
        )
    return _ext_client


async def close_clients() -> None:
    global _ads_client, _ext_client
    for client in (_ads_client, _ext_client):
        if client and not client.is_closed:
            await client.aclose()
    _ads_client = None
    _ext_client = None