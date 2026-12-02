"""Downora mijozi — ikki manba.

1) Pullik API (rasmiy hujjat: https://downora.app/docs)
   POST {DOWNORA_BASE_URL}/v1/download
   Headers: X-API-Key: dn_live_..., Idempotency-Key: <uuid>
   Body:    {"platform": "freepik" | "envato-elements", "url": "<havola>"}
   Javob:   {"success": true, "downloadUrl": ..., "billing": {"type", "amount", "currency"}}
   Har doim USD balansdan yechiladi — bepul kunlik limit bu yo'lga tegishli emas.

2) Bepul akkauntlar puli — admin qo'shgan sayt sessiya tokenlari (api-v2.downora.app).
   Har bir akkauntda kunlik bepul limit bor. Limit tugasa Downora o'sha akkaunt
   balansidan yechmoqchi bo'ladi -> balans 0 bo'lgani uchun INSUFFICIENT_BALANCE.
   Shunday akkaunt bugunga "tugagan" deb belgilanadi va keyingisi sinab ko'riladi.

Muvaffaqiyatsiz so'rov uchun pul yechilmaydi. Xatolarni error.code bo'yicha ajrating.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Awaitable, Callable
from urllib.parse import unquote, urlparse

import httpx

from config import (
    DOWNORA_API_KEY,
    DOWNORA_BASE_URL,
    DOWNORA_PAID_PLATFORMS,
    DOWNORA_TIMEOUT,
    DOWNORA_WEB_BASE_URL,
)
from database import free_tokens

logger = logging.getLogger(__name__)

# Qayta urinsa bo'ladigan xatolar (bir xil Idempotency-Key bilan)
RETRYABLE_CODES = {
    "REQUEST_IN_PROGRESS",
    "RATE_LIMIT_EXCEEDED",
    "RATE_LIMITED",
    "INTERNAL_ERROR",
    "PROCESSING_TIMEOUT",
    "PROVIDER_TIMEOUT",
    "SERVICE_UNAVAILABLE",
    "PLATFORM_MAINTENANCE",
    "NETWORK",
}

# Token/kalit yaroqsiz — akkaunt ishlamaydi, admin yangilashi kerak
AUTH_CODES = {
    "UNAUTHORIZED",
    "AUTHENTICATION_REQUIRED",
    "TOKEN_REVOKED",
    "AUTH_EXPIRED",
    "INVALID_API_KEY",
    "REVOKED_API_KEY",
    "API_KEY_REVOKED",
    "USER_SUSPENDED",
    "HTTP_401",
    "HTTP_403",
}

# Bepul akkauntning bugungi limiti tugagan.
# Hujjatda alohida kod yo'q: limit tugasa so'rov balansdan yechishga o'tadi va
# bo'sh balansda INSUFFICIENT_BALANCE qaytadi. Qolganlari ehtiyot uchun.
QUOTA_CODES = {
    "INSUFFICIENT_BALANCE",
    "INSUFFICIENT_CREDITS",
    "QUOTA_EXCEEDED",
    "DAILY_LIMIT_REACHED",
    "DAILY_LIMIT_EXCEEDED",
    "DAILY_QUOTA_EXCEEDED",
    "FREE_LIMIT_REACHED",
    "LIMIT_REACHED",
    "HTTP_402",
}

RATE_CODES = {"RATE_LIMITED", "RATE_LIMIT_EXCEEDED", "HTTP_429"}

# Bepul pulda limiti qolgan akkaunt yo'q
POOL_EXHAUSTED = "FREE_POOL_EXHAUSTED"


class DownoraError(Exception):
    def __init__(self, code: str, message: str = "", retryable: bool | None = None):
        super().__init__(f"{code}: {message}".rstrip(": "))
        self.code = code
        self.message = message or code
        self.retryable = (code in RETRYABLE_CODES) if retryable is None else bool(retryable)

    @property
    def is_auth(self) -> bool:
        return self.code in AUTH_CODES

    @property
    def is_quota(self) -> bool:
        if self.code in QUOTA_CODES:
            return True
        if self.code in RETRYABLE_CODES or self.code in AUTH_CODES or self.code in RATE_CODES:
            return False
        msg = self.message.lower()
        return any(w in msg for w in ("quota", "daily limit", "free limit", "balance"))


@dataclass
class DownoraResult:
    download_url: str
    request_id: str | None
    file_size: int | None
    billing_type: str  # "free" | "paid" | "none" | ""
    source: str = ""  # "api" yoki "free#<token_id>"


# Bepul token yaroqsiz bo'lib qolganda chaqiriladi: (token_id, label, code)
DeadTokenHook = Callable[[int, str, str], Awaitable[None]]


def has_paid_api() -> bool:
    return bool(DOWNORA_API_KEY)


async def has_credentials() -> bool:
    if DOWNORA_API_KEY:
        return True
    return bool(await free_tokens.list_all())


def _parse_response(resp: httpx.Response) -> DownoraResult:
    try:
        payload = resp.json()
    except ValueError:
        code = "AUTH_EXPIRED" if resp.status_code == 401 else f"HTTP_{resp.status_code}"
        raise DownoraError(code, resp.text[:200])

    if not isinstance(payload, dict):
        raise DownoraError(f"HTTP_{resp.status_code}", str(payload)[:200])

    if resp.status_code == 200 and payload.get("success"):
        # Yangi API — tekis javob (downloadUrl); web yo'li — data.download_url
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        url = data.get("downloadUrl") or data.get("download_url")
        if not url:
            raise DownoraError("NO_DOWNLOAD_URL", str(payload)[:200])
        billing = data.get("billing") or payload.get("billing") or {}
        size = data.get("fileSize") or data.get("file_size")
        return DownoraResult(
            download_url=url,
            request_id=payload.get("requestId") or data.get("request_id"),
            file_size=int(size) if size else None,
            billing_type=str(billing.get("type") or "") if isinstance(billing, dict) else "",
        )

    err = payload.get("error") if isinstance(payload.get("error"), dict) else payload
    code = err.get("code") or f"HTTP_{resp.status_code}"
    if resp.status_code == 401 and str(code).startswith("HTTP_"):
        code = "AUTH_EXPIRED"
    raise DownoraError(str(code), str(err.get("message", "")), err.get("retryable"))


async def _post(
    endpoint: str, headers: dict, body: dict, params: dict | None = None
) -> DownoraResult:
    try:
        async with httpx.AsyncClient(timeout=DOWNORA_TIMEOUT) as client:
            resp = await client.post(endpoint, json=body, headers=headers, params=params or {})
    except (httpx.TimeoutException, httpx.TransportError) as e:
        # noaniq natija -> bir xil kalit bilan qayta urinsa bo'ladi
        raise DownoraError("NETWORK", str(e), retryable=True) from e
    return _parse_response(resp)


async def _call_paid_api(slug: str, url: str, idempotency_key: str) -> DownoraResult:
    platform = DOWNORA_PAID_PLATFORMS.get(slug, slug)
    result = await _post(
        f"{DOWNORA_BASE_URL}/v1/download",
        {
            "X-API-Key": DOWNORA_API_KEY,
            "Idempotency-Key": idempotency_key[:128],
            "Content-Type": "application/json",
        },
        {"platform": platform, "url": url},
    )
    result.source = "api"
    return result


async def _call_session(token: str, slug: str, url: str, idempotency_key: str) -> DownoraResult:
    """Bepul web sayti bilan bir xil yo'l (api-v2.downora.app)."""
    return await _post(
        f"{DOWNORA_WEB_BASE_URL}/api/download/{slug}",
        {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "rsource": "downora",
            "Idempotency-Key": idempotency_key[:128],
            "Origin": "https://downora.app",
            "Referer": "https://downora.app/",
        },
        {"url": url},
        {"_t": str(int(time.time() * 1000))},  # axios kabi cache-buster
    )


async def request_free(
    slug: str,
    url: str,
    idempotency_key: str,
    on_dead_token: DeadTokenHook | None = None,
) -> DownoraResult:
    """Bepul akkauntlar pulidan limiti qolgan akkaunt orqali yuklab oladi.

    Hech bir akkauntda limit qolmagan bo'lsa DownoraError(POOL_EXHAUSTED).
    Havola/platforma xatolari (akkauntga bog'liq bo'lmagan) darhol ko'tariladi.
    """
    for tok in await free_tokens.available():
        tid = tok["id"]
        try:
            result = await _call_session(tok["token"], slug, url, f"{idempotency_key}-f{tid}")
        except DownoraError as e:
            if e.is_auth:
                logger.warning("Free token #%s rejected: %s", tid, e)
                await free_tokens.mark_dead(tid, e.code)
                if on_dead_token:
                    try:
                        await on_dead_token(tid, tok.get("label") or "", e.code)
                    except Exception:
                        logger.exception("on_dead_token hook failed")
                continue
            if e.is_quota:
                logger.info("Free token #%s daily limit reached: %s", tid, e)
                await free_tokens.mark_exhausted(tid, e.code)
                continue
            if e.code in RATE_CODES:
                logger.info("Free token #%s rate limited, trying next", tid)
                continue
            raise
        await free_tokens.record_use(tid)
        if result.billing_type == "paid":
            # bepul limit tugab, akkaunt balansidan yechildi — bugun boshqa ishlatmaymiz
            await free_tokens.mark_exhausted(tid, "billing=paid")
        result.source = f"free#{tid}"
        return result
    raise DownoraError(POOL_EXHAUSTED, "Bepul akkauntlarda bugungi limit qolmagan")


async def request_paid(
    slug: str,
    url: str,
    idempotency_key: str,
    on_dead_token: DeadTokenHook | None = None,
) -> DownoraResult:
    """Pul to'lagan foydalanuvchi uchun pullik API.

    DOWNORA_API_KEY hali qo'yilmagan bo'lsa — eski xatti-harakat: bepul pul ishlatiladi.
    """
    if DOWNORA_API_KEY:
        return await _call_paid_api(slug, url, idempotency_key)
    return await request_free(slug, url, idempotency_key, on_dead_token)


def _filename_from_headers(resp: httpx.Response, fallback_url: str) -> str:
    cd = resp.headers.get("content-disposition", "")
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd)
    if m:
        return unquote(m.group(1)).strip() or "download.bin"
    name = urlparse(fallback_url).path.rsplit("/", 1)[-1]
    return name or "download.bin"


async def fetch_file(download_url: str, dest_path_dir, max_bytes: int) -> tuple[str, int, str]:
    """download_url ni oqim (stream) bilan yuklab, diskka yozadi.

    Qaytaradi: (fayl_yo'li, hajmi_bayt, fayl_nomi).
    max_bytes dan oshsa DownoraError("TOO_LARGE") ko'taradi.
    """
    async with httpx.AsyncClient(timeout=DOWNORA_TIMEOUT, follow_redirects=True) as client:
        async with client.stream("GET", download_url) as resp:
            resp.raise_for_status()

            declared = int(resp.headers.get("content-length") or 0)
            if declared and declared > max_bytes:
                raise DownoraError("TOO_LARGE", f"{declared} bayt > limit {max_bytes}")

            filename = os.path.basename(_filename_from_headers(resp, download_url))
            path = os.path.join(str(dest_path_dir), filename or "download.bin")
            size = 0
            with open(path, "wb") as fh:
                async for chunk in resp.aiter_bytes(64 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        fh.close()
                        try:
                            os.remove(path)
                        except OSError:
                            pass
                        raise DownoraError("TOO_LARGE", f">{max_bytes} bayt")
                    fh.write(chunk)
    return path, size, filename
