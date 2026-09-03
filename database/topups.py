"""Telegram Stars xaridlari jurnali (audit + statistika)."""

from database.db import get_connection, utc_now


async def record_purchase(
    chat_id: int,
    stars_paid: int,
    stars_credited: int,
    telegram_charge_id: str | None,
    kind: str = "pack",
) -> int:
    """kind: 'pack' (balansga ⭐) yoki 'sub' (obuna). Har doim 'approved'."""
    async with get_connection() as db:
        cursor = await db.execute(
            """
            INSERT INTO topups (
                chat_id, amount, credits_granted, currency,
                telegram_charge_id, status, created_at, reviewed_at
            )
            VALUES (?, ?, ?, ?, ?, 'approved', ?, ?)
            """,
            (
                chat_id,
                stars_paid,
                stars_credited,
                "XTR_SUB" if kind == "sub" else "XTR",
                telegram_charge_id,
                utc_now(),
                utc_now(),
            ),
        )
        await db.commit()
        return cursor.lastrowid


async def get_total_stars_income() -> int:
    """Sotib olingan jami ⭐ (faqat Stars xaridlari)."""
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT COALESCE(SUM(amount), 0) AS t FROM topups
            WHERE status = 'approved' AND currency IN ('XTR', 'XTR_SUB')
            """
        )
        row = await cursor.fetchone()
        return int(row["t"]) if row else 0
