"""Downora API mijozi.

Rasmiy hujjat: https://downora.app/docs
Endpoint:  POST {DOWNORA_BASE_URL}/api/v1/download/{slug}
Auth:      Authorization: Bearer <DOWNORA_API_KEY>
           Idempotency-Key: <har bir mantiqiy so'rov uchun yagona qiymat>
Body:      {"url": "<platforma havolasi>"}

So'rov sinxron: bitta so'rov -> bitta yakuniy javob (status polling yo'q).
Muvaffaqiyatli: data.download_url (vaqtincha), data.file_size, data.charge.amount (IDR).
Xato: error.code bo'yicha ajrating (message o'zgarishi mumkin). Muvaffaqiyatsiz = Rp0.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import httpx

import runtime_config
from config import (
    DOWNORA_API_KEY,
    DOWNORA_BASE_URL,
    DOWNORA_SESSION_TOKEN,
    DOWNORA_TIMEOUT,
    DOWNORA_WEB_BASE_URL,
)


def _session_token() -> str:
    return runtime_config.get("downora_session_token", DOWNORA_SESSION_TOKEN)


def has_credentials() -> bool:
    return bool(DOWNORA_API_KEY or _session_token())

logger = logging.getLogger(__name__)

# error.code lar — retry qilish mumkin bo'lganlari (bir xil Idempotency-Key bilan)
RETRYABLE_CODES = {
    "REQUEST_IN_PROGRESS",
    "RATE_LIMIT_EXCEEDED",
    "INTERNAL_ERROR",
    "PROCESSING_TIMEOUT",
    "SERVICE_UNAVAILABLE",
    "PLATFORM_MAINTENANCE",
    "NETWORK",
}

# Sessiya tokeni eskirgan / bekor qilingan — adminга "token yangilansin" deyiladi
AUTH_CODES = {
    "AUTHENTICATION_REQUIRED",
    "TOKEN_REVOKED",
    "AUTH_EXPIRED",
    "INVALID_API_KEY",
    "REVOKED_API_KEY",
}


class DownoraError(Exception):
    def __init__(self, code: str, message: str = "", retryable: bool | None = None):
        super().__init__(f"{code}: {message}".rstrip(": "))
        self.code = code
        self.message = message or code
        self.retryable = RETRYABLE_CODES.__contains__(code) if retryable is None else retryable

    @property
    def is_auth(self) -> bool:
        return self.code in AUTH_CODES


@dataclass
class DownoraResult:
    download_url: str
    request_id: str | None
    file_size: int | None
    charge_amount: int  # IDR minor units (2500 = Rp2.500)


def _build_request(slug: str, idempotency_key: str) -> tuple[str, dict, dict]:
    """(endpoint, headers, params) — mavjud kalit/tokenga qarab rejimni tanlaydi."""
    if DOWNORA_API_KEY:
        return (
            f"{DOWNORA_BASE_URL}/api/v1/download/{slug}",
            {
                "Authorization": f"Bearer {DOWNORA_API_KEY}",
                "Idempotency-Key": idempotency_key[:128],
                "Content-Type": "application/json",
            },
            {},
        )
    token = _session_token()
    if token:
        # bepul web sayti bilan bir xil yo'l (api-v2.downora.app)
        return (
            f"{DOWNORA_WEB_BASE_URL}/api/download/{slug}",
            {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "rsource": "downora",
                "Idempotency-Key": idempotency_key[:128],
                "Origin": "https://downora.app",
                "Referer": "https://downora.app/",
            },
            {"_t": str(int(time.time() * 1000))},  # axios kabi cache-buster
        )
    raise DownoraError(
        "NO_CREDENTIALS", "DOWNORA_API_KEY yoki DOWNORA_SESSION_TOKEN .env da yo'q"
    )


async def request_download(slug: str, url: str, idempotency_key: str) -> DownoraResult:
    """downora'dan yuklab olish havolasini so'raydi (API kalit yoki sessiya token bilan)."""
    endpoint, headers, params = _build_request(slug, idempotency_key)
    try:
        async with httpx.AsyncClient(timeout=DOWNORA_TIMEOUT) as client:
            resp = await client.post(
                endpoint, json={"url": url}, headers=headers, params=params
            )
    except (httpx.TimeoutException, httpx.TransportError) as e:
        # noaniq natija -> bir xil kalit bilan qayta urinsa bo'ladi
        raise DownoraError("NETWORK", str(e), retryable=True) from e

    try:
        payload = resp.json()
    except ValueError:
        raise DownoraError(f"HTTP_{resp.status_code}", resp.text[:200])

    if resp.status_code == 200 and payload.get("success"):
        data = payload.get("data") or {}
        charge = data.get("charge") or {}
        return DownoraResult(
            download_url=data["download_url"],
            request_id=data.get("request_id"),
            file_size=data.get("file_size"),
            charge_amount=int(charge.get("amount") or 0),
        )

    # Xato: pullik API 'error' obyektida, web yo'li ba'zan yuqori darajada 'code'/'message'
    err = payload.get("error") or payload
    code = err.get("code") or f"HTTP_{resp.status_code}"
    if resp.status_code == 401 and code.startswith("HTTP_"):
        code = "AUTH_EXPIRED"
    raise DownoraError(code, err.get("message", ""), err.get("retryable"))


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
    import os

    async with httpx.AsyncClient(timeout=DOWNORA_TIMEOUT, follow_redirects=True) as client:
        async with client.stream("GET", download_url) as resp:
            resp.raise_for_status()

            declared = int(resp.headers.get("content-length") or 0)
            if declared and declared > max_bytes:
                raise DownoraError("TOO_LARGE", f"{declared} bayt > limit {max_bytes}")

            filename = _filename_from_headers(resp, download_url)
            path = os.path.join(str(dest_path_dir), filename)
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
