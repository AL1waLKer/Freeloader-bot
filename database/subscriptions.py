"""Obuna (tarif plan) — foydalanuvchi kunlik limit ichida bepul yuklaydi."""

from datetime import datetime, timedelta, timezone

from database.db import get_connection, utc_now


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


async def get_active_sub(chat_id: int) -> dict | None:
    """Muddati o'tmagan obunani qaytaradi, aks holda None."""
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT * FROM subscriptions WHERE chat_id = ?", (chat_id,)
        )
        row = await cursor.fetchone()
    if not row:
        return None
    sub = dict(row)
    if sub["expires_at"] <= utc_now():
        return None
    return sub


async def activate_sub(chat_id: int, plan: str, days: int, daily_limit: int) -> str:
    """Obunani yoqadi yoki uzaytiradi. Yangi tugash sanasini qaytaradi."""
    existing = await get_active_sub(chat_id)
    base = (
        datetime.strptime(existing["expires_at"], "%Y-%m-%d %H:%M:%S")
        if existing
        else datetime.now(timezone.utc).replace(tzinfo=None)
    )
    expires_at = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    async with get_connection() as db:
        await db.execute(
            """
            INSERT INTO subscriptions (
                chat_id, plan, expires_at, daily_limit,
                used_today, used_date, expiry_warned, created_at
            )
            VALUES (?, ?, ?, ?, 0, ?, 0, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                plan = excluded.plan,
                expires_at = excluded.expires_at,
                daily_limit = MAX(subscriptions.daily_limit, excluded.daily_limit),
                expiry_warned = 0
            """,
            (chat_id, plan, expires_at, daily_limit, _today(), utc_now()),
        )
        await db.commit()
    return expires_at


async def consume_download(chat_id: int) -> tuple[bool, dict | None]:
    """Obuna orqali bitta yuklashni "sarflaydi".

    (True, sub)  — obuna bor va kunlik limit ichida (hisoblandi)
    (False, sub) — obuna bor, lekin bugungi limit tugagan
    (False, None) — faol obuna yo'q
    """
    sub = await get_active_sub(chat_id)
    if not sub:
        return False, None

    today = _today()
    used = sub["used_today"] if sub["used_date"] == today else 0
    if used >= sub["daily_limit"]:
        return False, sub

    async with get_connection() as db:
        await db.execute(
            "UPDATE subscriptions SET used_today = ?, used_date = ? WHERE chat_id = ?",
            (used + 1, today, chat_id),
        )
        await db.commit()
    sub["used_today"] = used + 1
    sub["used_date"] = today
    return True, sub


async def refund_slot(chat_id: int) -> None:
    """Yuklab olish muvaffaqiyatsiz bo'lsa — bugungi sarflangan slotni qaytaradi."""
    today = _today()
    async with get_connection() as db:
        await db.execute(
            """
            UPDATE subscriptions
            SET used_today = MAX(used_today - 1, 0)
            WHERE chat_id = ? AND used_date = ?
            """,
            (chat_id, today),
        )
        await db.commit()


async def list_active_subs() -> list[dict]:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT * FROM subscriptions WHERE expires_at > ? ORDER BY expires_at",
            (utc_now(),),
        )
        return [dict(r) for r in await cursor.fetchall()]


async def count_active_subs() -> int:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS c FROM subscriptions WHERE expires_at > ?", (utc_now(),)
        )
        row = await cursor.fetchone()
        return row["c"] if row else 0


async def subs_expiring_within(hours: int) -> list[dict]:
    """Yaqin {hours} soatda tugaydigan, hali ogohlantirilmagan obunalar."""
    limit = (
        datetime.now(timezone.utc) + timedelta(hours=hours)
    ).strftime("%Y-%m-%d %H:%M:%S")
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT * FROM subscriptions
            WHERE expiry_warned = 0 AND expires_at > ? AND expires_at <= ?
            """,
            (utc_now(), limit),
        )
        return [dict(r) for r in await cursor.fetchall()]


async def mark_expiry_warned(chat_id: int) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE subscriptions SET expiry_warned = 1 WHERE chat_id = ?", (chat_id,)
        )
        await db.commit()
