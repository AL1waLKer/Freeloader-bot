"""Bepul Downora akkauntlari puli (sessiya tokenlari) — free_tokens jadvali.

Admin bir nechta bepul akkauntga kirib, ularning tokenlarini /addtoken bilan qo'shadi.
Bepul yuklab olishda limiti qolgan (exhausted_until o'tib ketgan) faol token tanlanadi.

status:
  active — ishlatsa bo'ladi
  dead   — Downora tokenni rad etdi (eskirgan / bekor qilingan). Admin yangisini qo'shadi.
exhausted_until — shu vaqtgacha akkauntning bugungi bepul limiti tugagan (UTC).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import runtime_config
from database.db import get_connection, utc_now


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def next_reset() -> str:
    """Keyingi UTC yarim tun — bepul limit shu paytda tiklanadi deb hisoblaymiz."""
    tomorrow = datetime.now(timezone.utc).date() + timedelta(days=1)
    return f"{tomorrow.isoformat()} 00:00:00"


def token_exp(token: str) -> int | None:
    payload = runtime_config.jwt_payload(token)
    if payload and "exp" in payload:
        try:
            return int(payload["exp"])
        except (TypeError, ValueError):
            return None
    return None


def token_label(token: str) -> str:
    payload = runtime_config.jwt_payload(token) or {}
    return str(payload.get("email") or payload.get("sub") or "")[:64]


async def add(token: str, label: str | None = None) -> tuple[int, bool]:
    """Token qo'shadi. (id, yangi_qo'shildimi). Mavjud bo'lsa — qayta faollashtiradi."""
    label = label or token_label(token)
    async with get_connection() as db:
        cursor = await db.execute("SELECT id FROM free_tokens WHERE token = ?", (token,))
        row = await cursor.fetchone()
        if row:
            await db.execute(
                """
                UPDATE free_tokens
                SET status = 'active', exhausted_until = NULL, last_error = NULL
                WHERE id = ?
                """,
                (row["id"],),
            )
            await db.commit()
            return row["id"], False
        cursor = await db.execute(
            "INSERT INTO free_tokens (token, label, created_at) VALUES (?, ?, ?)",
            (token, label, utc_now()),
        )
        await db.commit()
        return cursor.lastrowid, True


async def remove(token_id: int) -> bool:
    async with get_connection() as db:
        cursor = await db.execute("DELETE FROM free_tokens WHERE id = ?", (token_id,))
        await db.commit()
        return cursor.rowcount > 0


async def list_all() -> list[dict]:
    async with get_connection() as db:
        cursor = await db.execute("SELECT * FROM free_tokens ORDER BY id")
        return [dict(r) for r in await cursor.fetchall()]


async def available() -> list[dict]:
    """Hozir ishlatsa bo'ladigan tokenlar: faol, limiti tugamagan, JWT muddati o'tmagan.

    Bugun eng kam ishlatilgani birinchi — yuk akkauntlar orasida taqsimlanadi.
    """
    now = utc_now()
    today = _today()
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT * FROM free_tokens
            WHERE status = 'active'
              AND (exhausted_until IS NULL OR exhausted_until <= ?)
            """,
            (now,),
        )
        rows = [dict(r) for r in await cursor.fetchall()]
    now_ts = int(time.time())
    result = []
    for r in rows:
        exp = token_exp(r["token"])
        if exp is not None and exp <= now_ts:
            continue
        r["_used_today"] = r["uses_today"] if r["used_date"] == today else 0
        result.append(r)
    result.sort(key=lambda r: (r["_used_today"], r["id"]))
    return result


async def record_use(token_id: int) -> None:
    today = _today()
    async with get_connection() as db:
        await db.execute(
            """
            UPDATE free_tokens
            SET uses_total = uses_total + 1,
                uses_today = CASE WHEN used_date = ? THEN uses_today + 1 ELSE 1 END,
                used_date = ?
            WHERE id = ?
            """,
            (today, today, token_id),
        )
        await db.commit()


async def mark_exhausted(token_id: int, reason: str) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE free_tokens SET exhausted_until = ?, last_error = ? WHERE id = ?",
            (next_reset(), reason[:200], token_id),
        )
        await db.commit()


async def mark_dead(token_id: int, reason: str) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE free_tokens SET status = 'dead', last_error = ? WHERE id = ?",
            (reason[:200], token_id),
        )
        await db.commit()


async def reset_exhausted() -> int:
    """Admin uchun: barcha "limit tugagan" belgilarini olib tashlaydi."""
    async with get_connection() as db:
        cursor = await db.execute(
            "UPDATE free_tokens SET exhausted_until = NULL WHERE exhausted_until IS NOT NULL"
        )
        await db.commit()
        return cursor.rowcount


async def set_warn_stage(token_id: int, exp: str, stage: int) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE free_tokens SET warn_exp = ?, warn_stage = ? WHERE id = ?",
            (exp, stage, token_id),
        )
        await db.commit()


async def import_legacy(tokens: list[str]) -> int:
    """Eski yagona sessiya tokenini (kv_config / .env) pulga bir marta ko'chiradi."""
    from database import app_config

    if await app_config.get_value("free_tokens_imported") == "1":
        return 0
    added = 0
    for tok in tokens:
        tok = (tok or "").strip()
        if tok:
            _, new = await add(tok)
            added += int(new)
    await app_config.set_value("free_tokens_imported", "1")
    return added
