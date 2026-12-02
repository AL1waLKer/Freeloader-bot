from config import WELCOME_STARS
from database.db import get_connection, utc_now


async def get_user(chat_id: int) -> dict | None:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT * FROM users WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def create_user(
    chat_id: int,
    username: str | None,
    full_name: str | None,
    language: str = "uz",
    referred_by: int | None = None,
) -> dict:
    async with get_connection() as db:
        await db.execute(
            """
            INSERT INTO users (
                chat_id, username, full_name, language,
                balance, welcome_bonus_granted, referred_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (chat_id, username, full_name, language, WELCOME_STARS, referred_by, utc_now()),
        )
        await db.execute(
            """
            INSERT INTO balance_logs (chat_id, change_amount, reason, admin_id, created_at)
            VALUES (?, ?, 'welcome_bonus', NULL, ?)
            """,
            (chat_id, WELCOME_STARS, utc_now()),
        )
        await db.commit()
    return (await get_user(chat_id)) or {}


async def update_user_language(chat_id: int, language: str) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE users SET language = ? WHERE chat_id = ?",
            (language, chat_id),
        )
        await db.commit()


async def update_user_profile(
    chat_id: int,
    username: str | None,
    full_name: str | None,
) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE users SET username = ?, full_name = ? WHERE chat_id = ?",
            (username, full_name, chat_id),
        )
        await db.commit()


async def set_blocked(chat_id: int, blocked: bool = True) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE users SET is_blocked = ? WHERE chat_id = ?",
            (1 if blocked else 0, chat_id),
        )
        await db.commit()


async def update_balance(
    chat_id: int,
    change: int,
    reason: str,
    admin_id: int | None = None,
) -> int | None:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT balance FROM users WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None

        new_balance = row["balance"] + change
        await db.execute(
            "UPDATE users SET balance = ? WHERE chat_id = ?",
            (new_balance, chat_id),
        )
        await db.execute(
            """
            INSERT INTO balance_logs (chat_id, change_amount, reason, admin_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, change, reason, admin_id, utc_now()),
        )
        await db.commit()
        return new_balance


async def set_balance(
    chat_id: int,
    amount: int,
    reason: str,
    admin_id: int | None = None,
) -> int | None:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT balance FROM users WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None

        change = amount - row["balance"]
        await db.execute(
            "UPDATE users SET balance = ? WHERE chat_id = ?",
            (amount, chat_id),
        )
        await db.execute(
            """
            INSERT INTO balance_logs (chat_id, change_amount, reason, admin_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, change, reason, admin_id, utc_now()),
        )
        await db.commit()
        return amount


async def get_all_chat_ids(include_blocked: bool = False) -> list[int]:
    async with get_connection() as db:
        if include_blocked:
            cursor = await db.execute("SELECT chat_id FROM users")
        else:
            cursor = await db.execute(
                "SELECT chat_id FROM users WHERE is_blocked = 0"
            )
        rows = await cursor.fetchall()
        return [row["chat_id"] for row in rows]


async def get_all_users_lang(include_blocked: bool = False) -> list[tuple[int, str]]:
    async with get_connection() as db:
        query = "SELECT chat_id, language FROM users"
        if not include_blocked:
            query += " WHERE is_blocked = 0"
        cursor = await db.execute(query)
        rows = await cursor.fetchall()
        return [(row["chat_id"], row["language"] or "uz") for row in rows]


async def count_referrals(chat_id: int) -> int:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE referred_by = ?", (chat_id,)
        )
        row = await cursor.fetchone()
        return row["cnt"] if row else 0


async def sum_referral_earned(chat_id: int) -> int:
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT COALESCE(SUM(change_amount), 0) AS total FROM balance_logs
            WHERE chat_id = ? AND reason IN ('referral_join', 'referral_purchase')
            """,
            (chat_id,),
        )
        row = await cursor.fetchone()
        return row["total"] if row else 0


async def count_users() -> int:
    async with get_connection() as db:
        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM users")
        row = await cursor.fetchone()
        return row["cnt"] if row else 0


async def count_users_today() -> int:
    today = utc_now()[:10]
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE created_at LIKE ?",
            (f"{today}%",),
        )
        row = await cursor.fetchone()
        return row["cnt"] if row else 0


async def claim_free_download(chat_id: int, limit: int) -> bool:
    """Bir martalik bepul yuklab olishni band qiladi (atomar). Qolgan bo'lsa True."""
    async with get_connection() as db:
        cursor = await db.execute(
            "UPDATE users SET free_used = free_used + 1 WHERE chat_id = ? AND free_used < ?",
            (chat_id, limit),
        )
        await db.commit()
        return cursor.rowcount > 0


async def refund_free_download(chat_id: int) -> None:
    """Bepul yuklab olish amalga oshmasa — urinishni qaytaradi."""
    async with get_connection() as db:
        await db.execute(
            "UPDATE users SET free_used = MAX(free_used - 1, 0) WHERE chat_id = ?",
            (chat_id,),
        )
        await db.commit()
